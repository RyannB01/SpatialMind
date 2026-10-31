"""End-to-end API checks with a known fixture; no neural model is mocked as learned."""
import hashlib
import json
import time
import zipfile
import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import numpy as np
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient

from backend.app.workflow import create_workflow
from backend.app.access import install_access,password_digest
from tests.test_architecture import fixture_model


def test_explicit_solid_import_simulation_and_export(installation):
    from tests.test_solid_fem import cube
    client,store,folder=installation
    assert client.post('/workflow/models/test-room/simulations',json={'solver':'solid-fem','hazard':'flood'}).status_code==409
    nodes,tets,labels=cube();buffer=io.BytesIO()
    np.savez_compressed(buffer,nodes_m=nodes,tets=tets,labels=labels)
    response=client.post('/workflow/models/test-room/solid-domain/import',files={'file':('domain.npz',buffer.getvalue(),'application/octet-stream')})
    assert response.status_code==201,response.text
    assert client.get('/workflow/models/test-room').json()['solid_ready']
    for hazard in ('fire','earthquake','flood'):
        parameters={'solver':'solid-fem','hazard':hazard,'duration_s':1,'steps':4,'thermal_expansion_1_k':0}
        response=client.post('/workflow/models/test-room/simulations',json=parameters)
        assert response.status_code==200,response.text
        for _ in range(200):
            task=client.get('/workflow/tasks/'+response.json()['task_id']).json()
            if task['status'] in {'complete','failed'}:break
            time.sleep(.02)
        assert task['status']=='complete',task
        result=task['payload']['result'];assert result['solver_version']=='solid-tetra-fem-v2'
        assert client.post('/workflow/models/test-room/simulations',json=parameters).json()['cached']
        fields=client.get('/workflow/models/test-room/simulations/'+result['id']+'/fields.npz')
        with np.load(io.BytesIO(fields.content)) as data:
            assert np.isfinite(data['stress_history_pa']).all()
            assert data['displacement_history_m'].shape[0]==5
    with zipfile.ZipFile(io.BytesIO(client.get('/workflow/models/test-room/export').content)) as bundle:
        assert 'solid/manifest.json' in bundle.namelist()
        assert any(name.endswith('/domain.npz') for name in bundle.namelist())
    calibration=json.loads((folder/'calibration.json').read_text());calibration['meters_per_unit']*=2
    (folder/'calibration.json').write_text(json.dumps(calibration))
    assert not client.get('/workflow/models/test-room').json()['solid_ready']
    assert client.post('/workflow/models/test-room/simulations',json=parameters).status_code==409
    calibration['meters_per_unit']/=2;(folder/'calibration.json').write_text(json.dumps(calibration))
    import trimesh
    mesh=trimesh.load(folder/'mesh.ply',force='mesh',process=False);mesh.apply_translation([.1,0,0]);mesh.export(folder/'mesh.ply')
    assert not client.get('/workflow/models/test-room').json()['solid_ready']
    assert client.post('/workflow/models/test-room/simulations',json=parameters).status_code==409


@pytest.fixture
def installation(tmp_path):
    root=tmp_path
    folder=root / "backend/models/test-room"
    folder.mkdir(parents=True)
    fixture_model(folder)
    executor=ThreadPoolExecutor(max_workers=1)
    def model_directory(model_id):
        base=root / "backend/models"
        child=(base / model_id).resolve()
        if child.parent!=base.resolve():
            raise HTTPException(404,"Not found")
        return child
    app=FastAPI()
    router,store=create_workflow(root,executor,model_directory)
    app.include_router(router)
    install_access(app,store)
    yield TestClient(app),store,folder
    executor.shutdown(wait=True)


def test_structured_export_has_portable_materials_for_gazebo_missions(installation,tmp_path):
    from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
    from backend.app.gazebo_aftermath import mission_source
    from backend.app.fire_materials import object_material_assignments
    import shutil
    client,store,folder=installation
    structured=folder.parent/'portable';structured.mkdir()
    build_room_proxy(structured,'fixture',dict(DEFAULT_DIMENSIONS),lambda *_:None)
    # The original artifacts may be in a versioned job subfolder.
    nested=structured/'materials/jobs/v1';shutil.copytree(structured/'materials',nested,ignore=shutil.ignore_patterns('jobs'))
    mf=json.loads((structured/'materials/manifest.json').read_text());mf['artifact_dir']='materials/jobs/v1'
    (structured/'materials/manifest.json').write_text(json.dumps(mf))
    response=client.get('/workflow/models/portable/export')
    assert response.status_code==200,response.text
    bundle=tmp_path/'room.zip';bundle.write_bytes(response.content)
    source=mission_source(bundle,tmp_path/'mission')
    assert json.loads((source/'materials/manifest.json').read_text())['artifact_dir']=='materials'
    assert (source/'materials/faces.npz').is_file()
    assert object_material_assignments(source)==object_material_assignments(structured)
    with zipfile.ZipFile(bundle) as archive:
        assert 'gazebo_missions' in json.loads(archive.read('manifest.json'))


def test_flood_wetting_parameters_are_validated_at_the_api(installation):
    client,_,_=installation
    schema=client.get('/openapi.json').json()['components']['schemas']['SimulationRequest']['properties']
    assert schema['flood_wetting_time_s']['default']==600
    assert schema['flood_wet_strength']['default'] is True
    assert schema['record_playback']['default'] is False
    response=client.post('/workflow/models/test-room/simulations',json={
        'hazard':'flood','solver':'rigid-objects','flood_wetting_time_s':0})
    assert response.status_code==422


def test_reviewed_room_proxy_is_versioned_exportable_and_preserves_source(installation):
    client,store,folder=installation
    before=(folder/'mesh.ply').read_bytes()
    assert client.post('/workflow/models/test-room/room-proxy',json={}).status_code==409
    (folder/'room-review.json').write_text('{"source":"explicit reviewed test fixture"}')
    response=client.post('/workflow/models/test-room/room-proxy',json={})
    assert response.status_code==200
    value=response.json()
    for _ in range(200):
        task=client.get('/workflow/tasks/'+value['task_id']).json()
        if task['status'] in {'complete','failed'}:break
        time.sleep(.02)
    assert task['status']=='complete',task
    child=value['model_id'];status=client.get('/workflow/models/'+child).json()
    assert status['simulation_ready'] and status['room_layout']['source_model']=='test-room'
    assert status['calibration']['measurement_status']=='assumed'
    assert (folder/'mesh.ply').read_bytes()==before
    with zipfile.ZipFile(io.BytesIO(client.get('/workflow/models/'+child+'/export').content)) as bundle:
        assert {'room-layout.json','room-entities.npz','materials/faces.npz'}.issubset(bundle.namelist())
    response=client.post('/workflow/models/'+child+'/simulations',json={'solver':'rigid-objects','hazard':'earthquake','duration_s':.5,'steps':4,'record_playback':True})
    assert response.status_code==200,response.text
    for _ in range(300):
        task=client.get('/workflow/tasks/'+response.json()['task_id']).json()
        if task['status'] in {'complete','failed'}:break
        time.sleep(.02)
    assert task['status']=='complete',task
    from backend.app.object_dynamics import VERSION as OBJECT_VERSION
    result=task['payload']['result'];assert result['solver_version']==OBJECT_VERSION
    preview=client.get('/workflow/models/'+child+'/simulations/'+result['id']+'/preview.json').json()
    assert len(preview['frames'])==5 and len(preview['frames'][0]['objects'])==15
    assert len(preview['objects'])>16
    assert preview['playback_frames'][0]['time_s']==0
    assert preview['playback_frames'][-1]['time_s']==pytest.approx(.5)


def test_queued_simulation_results_cache_and_export(installation):
    client,store,folder=installation
    value=client.post("/workflow/models/test-room/simulations",json={"hazard":"flood","duration_s":2,"steps":4})
    assert value.status_code==200
    task=value.json()["task_id"]
    for _ in range(100):
        response=client.get("/workflow/tasks/"+task).json()
        if response["status"] in {"complete","failed"}:
            break
        time.sleep(.02)
    assert response["status"]=="complete",response
    result=response["payload"]["result"]
    assert client.get(f"/workflow/models/test-room/simulations/{result['id']}/preview.json").status_code==200
    cached=client.post("/workflow/models/test-room/simulations",json={"hazard":"flood","duration_s":2,"steps":4})
    assert cached.json()["cached"] is True
    bundle=client.get("/workflow/models/test-room/export")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        assert {"manifest.json","mesh.ply","materials/faces.npz"}.issubset(archive.namelist())


def test_requires_scale_and_finite_inputs(installation):
    client,_,folder=installation
    (folder / "calibration.json").unlink()
    assert client.post("/workflow/models/test-room/simulations",json={"hazard":"fire"}).status_code==409
    assert client.post("/workflow/models/test-room/calibration",json={"first":[0,0,0],"second":[0,0,0],"distance_m":1}).status_code==422
    assert client.post("/workflow/models/test-room/simulations",json={"hazard":"unknown"}).status_code==422


def test_texture_job_and_export_preserve_recorded_artifacts(installation):
    client,store,folder=installation
    from PIL import Image
    import numpy as np
    pose=np.diag([1.,-1.,-1.,1.]); pose[:3,3]=[0,1,4]
    capture={"schema":"spatialmind-rgbd/v1","intrinsics":{"fx":10,"fy":10,"cx":8,"cy":6},
             "frames":[{"camera_to_world":pose.tolist()}]}
    (folder / "capture.json").write_text(json.dumps(capture))
    (folder / "reconstruction.json").write_text(json.dumps({"spatial_frame":{"applied":False},"geometry_source":"synthetic test fixture"}))
    images=folder / "capture-frames"; images.mkdir()
    Image.new("RGB",(16,12),(80,160,210)).save(images / "rgb-0000.png")
    response=client.post("/workflow/models/test-room/texture",json={"max_views":1})
    assert response.status_code==200
    task=response.json()["task_id"]
    # The first ray query can compile the process-local accelerator. Allow the
    # actual worker to finish rather than treating a short observation as failure.
    # Cold compilation on the target PC can exceed 20 seconds; retain all
    # completion and exported-content assertions after this bounded wait.
    deadline=time.monotonic()+120
    while time.monotonic()<deadline:
        value=client.get("/workflow/tasks/"+task).json()
        if value["status"] in {"complete","failed"}: break
        time.sleep(.05)
    assert value["status"]=="complete",value.get("payload",value)
    assert client.get("/workflow/models/test-room/texture/mesh").content[:4]==b"glTF"
    assert client.get("/workflow/models/test-room").json()["texture"]["observed_texture_fraction"]>0
    bundle=client.get("/workflow/models/test-room/export")
    with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
        assert {"texture/textured.glb","texture/atlas.png","texture/manifest.json","texture/faces.npz"}.issubset(archive.namelist())


def test_accounts_project_roles_and_logout(tmp_path,monkeypatch):
    monkeypatch.setenv("SPATIALMIND_AUTH_REQUIRED","1")
    root=tmp_path
    executor=ThreadPoolExecutor(max_workers=1)
    app=FastAPI()
    router,store=create_workflow(root,executor,lambda model_id:root / "backend/models" / model_id)
    app.include_router(router)
    install_access(app,store)
    salt="01"*16
    with store.connect() as db:
        db.execute("INSERT INTO users VALUES (?,?,?,?)",("alice","alice",salt,password_digest("test-password",salt)))
        db.execute("INSERT INTO memberships VALUES ('local','alice','viewer')")
    client=TestClient(app)
    assert client.get("/projects").status_code==401
    assert client.post("/auth/login",json={"username":"alice","password":"bad"}).status_code==401
    assert client.post("/auth/login",json={"username":"alice","password":"test-password"}).status_code==200
    assert client.get("/projects").json()["projects"][0]["role"]=="viewer"
    assert client.post("/workflow/models/room/materials",json={}).status_code==403
    assert client.post("/auth/logout").status_code==200
    assert client.get("/projects").status_code==401
    executor.shutdown(wait=True)


def test_automatic_structure_route_publishes_a_child_and_keeps_raw_scan(installation,monkeypatch):
    # Stub only the expensive inference stage; exercise real versioning, API,
    # permissions, separate geometry and scenario-readiness behavior.
    from backend.app.auto_structure import save_structure
    import backend.app.auto_structure as automatic
    client,store,folder=installation
    metadata={"capture_evidence":{"analysis_recommended":True}}
    (folder/"reconstruction.json").write_text(json.dumps(metadata))
    raw=(folder/"model.glb").read_bytes()
    baselines=[];repair_flags=[]
    def generate(source,run,output,progress,**kwargs):
        assert source==folder and not (source/"room-review.json").exists()
        baselines.append(kwargs.get('previous'))
        repair_flags.append(kwargs.get('repair_geometry'))
        frame={"dimensions":{"width_m":4.,"length_m":6.,"height_m":2.8},"scale_source":"assumed 1.55 m camera height"}
        result=save_structure(output,source.name,frame,[],progress)
        (output/'automatic-structure.json').write_text('{}')
        return result
    monkeypatch.setattr(automatic,"generate_structure",generate)
    reply=client.post('/workflow/models/test-room/auto-structure',json={})
    assert reply.status_code==200,reply.text
    for _ in range(200):
        task=client.get('/workflow/tasks/'+reply.json()['task_id']).json()
        if task['status'] in {'complete','failed'}:break
        time.sleep(.02)
    assert task['status']=='complete',task
    child=task['payload']['result']['model_id']
    assert child!='test-room' and (folder/'model.glb').read_bytes()==raw
    assert client.get('/workflow/models/test-room').json()['structural_model_id']==child
    status=client.get('/workflow/models/'+child).json()
    assert status['object_simulation_ready'] and status['room_layout']['generator']==automatic.VERSION
    with store.connect() as db:
        child_project=db.execute('SELECT project_id FROM models WHERE id=?',(child,)).fetchone()[0]
    assert child_project=='local'
    # Rebuilding from the original scan must inherit the latest published
    # baseline; a refresh must not discard protection established in a child.
    reply=client.post('/workflow/models/test-room/auto-structure',json={'repair_geometry':True})
    for _ in range(200):
        task=client.get('/workflow/tasks/'+reply.json()['task_id']).json()
        if task['status'] in {'complete','failed'}:break
        time.sleep(.02)
    assert task['status']=='complete',task
    assert baselines[0] is None and baselines[1].name==child
    assert repair_flags==[False,True]


def test_legacy_estimate_presentation_preserves_original_detection_and_files(installation):
    from backend.app.auto_structure import save_structure
    client,store,folder=installation
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},'scale_source':'assumed 1.55 m camera height'}
    spec={'label':'bed','bounds':[[-.5,0,-1],[.5,1,1]],'material':'unknown','views':['a','b','c'],
          'confidence':.78,'estimation_origin':'strong-views','display_label':'Likely seating / daybed',
          'recognition':{'status':'tentative','category':'seating','display_label':'Likely seating / daybed','alternatives':[],'basis':'Ambiguous seating'}}
    save_structure(folder,'different-capture',frame,[spec],lambda *a:None)
    path=folder/'room-layout.json';layout=json.loads(path.read_text())
    entity=next(e for e in layout['entities'] if e['key']=='bed_1')
    for key in ('identity','detection','estimation'):entity.pop(key,None)
    entity['label']='Likely seating / daybed 1'
    path.write_text(json.dumps(layout))
    files=[path,folder/'model.glb',folder/'materials/faces.npz']
    before={str(p):p.read_bytes() for p in files}
    state=client.get('/workflow/models/test-room').json()
    entity=next(e for e in state['room_layout']['entities'] if e['key']=='bed_1')
    assert entity['label']=='Bed 1' and entity['detection']['label']=='bed'
    assert entity['estimation'] is None and entity['identity']['group']=='detected'
    assert entity['recognition']['category']=='bed' and entity['recognition']['alternatives']==[]
    material=next(e for e in state['object_materials']['objects'] if e['key']=='bed_1')
    assert material['label']=='Bed 1' and material['identity_group']=='detected'
    assert all(p.read_bytes()==before[str(p)] for p in files)


def test_bed_fragment_cannot_run_object_scenarios(installation):
    from backend.app.auto_structure import save_structure
    client,store,folder=installation
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},'scale_source':'assumed camera height'}
    spec={'label':'bed','bounds':[[0,0,0],[.45,.5,.1]],'material':'unknown','estimation_origin':'strong-views',
          'confidence':.7,'views':['a','b','c']}
    save_structure(folder,'source',frame,[spec],lambda *a:None)
    state=client.get('/workflow/models/test-room').json()
    assert not state['object_simulation_ready'] and not state['room_layout']['geometry_validation']['passed']
    r=client.post('/workflow/models/test-room/simulations',json={'solver':'rigid-objects','hazard':'earthquake'})
    assert r.status_code==409 and 'geometry' in r.json()['detail'].lower()

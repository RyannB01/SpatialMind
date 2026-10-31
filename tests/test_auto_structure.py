"""Automatic room fitting must depend on capture evidence, never the hostel layout."""
import json
import numpy as np
import pytest
import trimesh

from backend.app.auto_structure import fit_frame, floor_detections, save_structure, transform_points, cloud_objects, merge_specs, object_specs, subtract_box
from backend.app.materials import Camera, mesh_fingerprint
from backend.app.object_dynamics import prepare_scene
from backend.app.workflow import SimulationRequest


def room_cloud(width=4.,length=6.,height=2.8):
    rng=np.random.default_rng(15)
    x=rng.uniform(-width/2,width/2,1600);z=rng.uniform(-length/2,length/2,1600)
    floor=np.column_stack([x,np.zeros(len(x)),z])
    wall=np.column_stack([np.full(800,width/2),rng.uniform(0,height,800),rng.uniform(-length/2,length/2,800)])
    return np.concatenate([floor,wall])


def test_room_fit_tracks_changed_capture_size_rotation_and_scale():
    cameras=np.array([[0,1.55,0],[.2,1.55,.4],[-.3,1.55,-.2]])
    first=fit_frame(room_cloud(),cameras)
    angle=.3;rotation=np.array([[np.cos(angle),0,-np.sin(angle)],[0,1,0],[np.sin(angle),0,np.cos(angle)]])
    points=room_cloud(5.,8.)@rotation.T*3+[10,4,-8]
    moved=cameras@rotation.T*3+[10,4,-8]
    second=fit_frame(points,moved)
    assert first['dimensions']['width_m']==pytest.approx(4.,abs=.3)
    assert first['dimensions']['length_m']==pytest.approx(6.,abs=.4)
    assert second['meters_per_source_unit']==pytest.approx(1/3,rel=.04)
    assert second['dimensions']['width_m']==pytest.approx(5.,abs=.4)
    assert second['dimensions']['length_m']==pytest.approx(8.,abs=.5)
    transformed=transform_points(moved,second['transform'])
    assert np.median(transformed[:,1])==pytest.approx(1.55,abs=.04)
    assert abs(second['yaw_radians']-angle)<.05


def test_table_plane_cannot_lift_floor_above_observed_geometry():
    points=room_cloud();cameras=np.array([[0,1.55,0],[.3,1.55,0],[0,1.55,.3]])
    fake_table={'normal':[0,1,0],'center':[0,.7,0],'support':5000,'outline':[[0,.7,0]]}
    result=fit_frame(points,cameras,planes=[fake_table],metric_scale=1)
    assert result['floor_source_y']==pytest.approx(0,abs=.01)
    assert result['scale_source']=='existing calibration'
    with pytest.raises(ValueError):fit_frame(points,cameras*[1,0,1])


def test_floor_contact_requires_two_views_and_actual_camera_baseline():
    k=np.array([[500,0,320],[0,500,240],[0,0,1.]])
    cams=[];detections=[]
    for i,x in enumerate([-.2,.2]):
        # Camera forward points +Z, image-down points -Y in the Y-up room.
        r=np.diag([1.,-1.,-1.]);center=np.array([x,1.55,2.])
        c=Camera(str(i),640,480,k,r,-r@center);cams.append(c)
        foot=np.array([0,0,0]);head=np.array([0,.85,0])
        def project(p):
            q=k@(r@p+c.t);return q[:2]/q[2]
        f=project(foot);t=project(head)
        detections.append({'view':str(i),'label':'chair','box':[f[0]-40,t[1],f[0]+40,f[1]],'confidence':.9})
    frame={'transform':np.eye(4).tolist(),'dimensions':{'width_m':4.,'length_m':6.}}
    tracks=floor_detections(detections,cams,np.eye(4),frame)
    assert len(tracks)==1
    assert tracks[0]['foot']==pytest.approx([0,0,0],abs=.001)
    assert tracks[0]['height']==pytest.approx(.85,abs=.001)
    assert not floor_detections(detections[:1],cams,np.eye(4),frame)
    detections[1]['label']='tv'
    assert not floor_detections(detections,cams,np.eye(4),frame)


def test_generated_geometry_has_separate_simulatable_objects_and_source_evidence(tmp_path):
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},'scale_source':'assumed 1.55 m camera height'}
    specs=[{'label':'chair','bounds':[[-.5,0,-.5],[0,.9,0]],'material':'unknown','views':['a','b'],'confidence':.8,
            'evidence':'multi-view calibrated floor-contact rays; reference furniture dimensions'}]
    result=save_structure(tmp_path,'a-new-capture',frame,specs,lambda *a:None)
    mesh=trimesh.load(tmp_path/'mesh.ply',force='mesh',process=False)
    assert mesh.is_watertight
    assert result['room_layout']['source_model']=='a-new-capture'
    assert {e['key'] for e in result['room_layout']['entities']}=={'floor','front_wall','back_wall','left_wall','right_wall','chair_1'}
    assert not any('cupboard' in e['key'] or 'bed' in e['key'] for e in result['room_layout']['entities'])
    assert np.all(np.load(tmp_path/'materials/faces.npz')['labels']==0)
    assert json.loads((tmp_path/'calibration.json').read_text())['mesh_sha256']==mesh_fingerprint(mesh)
    snapshot=prepare_scene(tmp_path,SimulationRequest(hazard='earthquake',solver='rigid-objects').model_dump())
    chair=next(b for b in snapshot['bodies'] if b['key']=='chair_1')
    assert chair['dynamic'] and chair['mass_kg']==6
    assert len(chair['colliders'])==6
    assert all(p['surface_material']=='unknown' and p['material']=='plaster' for p in snapshot['wall_panels'])
    fire=prepare_scene(tmp_path,SimulationRequest(hazard='fire',solver='rigid-objects',fire_mode='material-fire').model_dump())
    assert all(p['fuel_fraction']==0 for p in fire['fire']['parts'])


def test_dense_point_fusion_requires_repeat_views_and_rejects_occluded_background(tmp_path):
    k=np.array([[300.,0,160],[0,300.,160],[0,0,1.]])
    center=np.array([0.,.9,2.]);r=np.diag([1.,-1.,-1.])
    cameras=[Camera(name,320,320,k,r,-r@center) for name in ('a.jpg','b.jpg')]
    x,y=np.meshgrid(np.linspace(-.2,.2,20),np.linspace(.4,.8,20))
    front=np.column_stack([x.ravel(),y.ravel(),np.zeros(x.size)])
    back=center+(front-center)*1.5
    for camera in cameras:np.savez_compressed(tmp_path/(camera.name[:-4]+'.npz'),instances=np.ones((320,320),np.uint16))
    detections=[{'view':c.name,'label':'chair'} for c in cameras]
    frame={'transform':np.eye(4).tolist(),'meters_per_source_unit':1.}
    objects=cloud_objects(np.concatenate([front,back]),cameras,np.eye(4),frame,tmp_path,detections)
    assert len(objects)==1
    assert objects[0]['support_points']==len(front)
    assert objects[0]['bounds'][0][2]==pytest.approx(0,abs=.001)
    assert cloud_objects(front,cameras[:1],np.eye(4),frame,tmp_path,detections)==[]


def test_cross_class_seating_duplicates_are_suppressed():
    sofa={'label':'couch','bounds':[[0,0,0],[2,1,1]],'support_points':500}
    bed={'label':'bed','bounds':[[.1,0,.1],[1.9,.9,.9]],'support_points':100}
    chair={'label':'chair','bounds':[[2.5,0,0],[3,.9,.5]],'support_points':100}
    assert merge_specs([sofa],[bed,chair])==[sofa,chair]


def test_partial_fabric_evidence_removes_unrelated_geometry_from_sofa_bounds():
    seat=trimesh.creation.box([1,.8,.8]);seat.apply_translation([0,.5,0])
    unrelated=seat.copy();unrelated.apply_translation([3,0,0])
    mesh=trimesh.util.concatenate([seat,unrelated])
    labels=np.array([8]*len(seat.faces)+[0]*len(unrelated.faces))
    manifest={'objects':[{'id':1,'label':'couch','views':['a','b'],'confidence':.8}]}
    specs=object_specs(mesh,np.ones(len(mesh.faces)),manifest,{'transform':np.eye(4).tolist()},material_labels=labels)
    assert len(specs)==1 and specs[0]['material']=='fabric'
    assert specs[0]['bounds'][1][0]<.6


def test_obstacle_completion_leaves_cavities_for_known_objects():
    cut=(np.ones(3),np.ones(3)*2)
    pieces=subtract_box((np.zeros(3),np.ones(3)*3),cut)
    assert sum(np.prod(b-a) for a,b in pieces)==pytest.approx(26)
    for a,b in pieces:
        assert np.prod(np.maximum(0,np.minimum(b,cut[1])-np.maximum(a,cut[0])))==0


@pytest.mark.parametrize("enabled,eligible,expected",[(True,True,True),(False,True,False),(True,False,False)])
def test_new_capture_worker_starts_structure_stage_without_manual_review(tmp_path,monkeypatch,enabled,eligible,expected):
    # Test worker orchestration separately from the real CV run verified through
    # the local API. Expensive reconstruction is a fixture, not claimed as ML.
    from backend.app import main as app_main
    from backend.app.storage import Store
    uploads=tmp_path/'backend/uploads';uploads.mkdir(parents=True)
    (uploads/'capture.webm').write_bytes(b'test fixture')
    folder=tmp_path/'backend/models/capture';folder.mkdir(parents=True)
    (folder/'reconstruction.json').write_text(json.dumps({'capture_evidence':{'analysis_recommended':eligible}}))
    monkeypatch.setattr(app_main,'PROJECT_DIR',tmp_path)
    monkeypatch.setattr(app_main,'MODEL_DIR',folder.parent)
    monkeypatch.setattr(app_main,'UPLOAD_DIR',uploads)
    monkeypatch.setattr(app_main,'store',Store(tmp_path/'state.db'))
    monkeypatch.setattr(app_main,'jobs',{'capture':{}})
    monkeypatch.setenv('SPATIALMIND_AUTO_STRUCTURE','1' if enabled else '0')
    monkeypatch.setattr(app_main,'reconstruct_scan',lambda *a:{'geometry_quality':'surface-mesh','capture_evidence':{'analysis_recommended':eligible}})
    monkeypatch.setattr(app_main,'create_scene_analysis',lambda *a:None)
    calls=[]
    def build(root,store,directory,scan,progress):
        calls.append(scan);return {'model_id':'automatic-child'}
    monkeypatch.setattr(app_main,'build_automatic_version',build)
    app_main._run_reconstruction('capture','full')
    assert bool(calls)==expected
    assert app_main.jobs['capture']['status']=='complete'
    assert app_main.jobs['capture'].get('structural_model_id')==('automatic-child' if expected else None)

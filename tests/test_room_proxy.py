import json

import numpy as np
import pytest
import trimesh

from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
from backend.app.materials import mesh_fingerprint
from backend.app.physics import run_simulation
from backend.app.workflow import SimulationRequest


def test_proxy_is_regular_geometry_with_explicit_assumptions_and_semantics(tmp_path):
    result=build_room_proxy(tmp_path,'source-video',DEFAULT_DIMENSIONS,lambda *a:None)
    mesh=trimesh.load(tmp_path/'mesh.ply',force='mesh',process=False)
    assert mesh.is_watertight and len(mesh.faces)>5000
    layout=result['room_layout'];assert layout['measurement_status']=='assumed reference dimensions'
    assert layout['dimensions']==DEFAULT_DIMENSIONS
    labels=np.load(tmp_path/'materials/faces.npz')['labels']
    entities=np.load(tmp_path/'room-entities.npz')['entities']
    assert len(labels)==len(entities)==len(mesh.faces)
    manifest=json.loads((tmp_path/'materials/manifest.json').read_text())
    assert manifest['mesh_sha256']==mesh_fingerprint(mesh)
    assert manifest['reference_scene'] and manifest['counts']['drywall']==0
    names={entity['label'] for entity in layout['entities']}
    assert {'Bed','Cupboard','Chair','Mirror','Desk','Door'}.issubset(names)
    scene=trimesh.load(tmp_path/'model.glb')
    assert any(name.startswith('wall.front') for name in scene.graph.nodes)
    colored=trimesh.load(tmp_path/'materials/labeled.glb')
    exported_indices=np.concatenate([geometry.metadata['source_face_indices'] for geometry in colored.geometry.values()])
    np.testing.assert_array_equal(np.sort(exported_indices),np.arange(len(mesh.faces)))
    assert all('material_label' in geometry.metadata for geometry in colored.geometry.values())
    assert np.isfinite(mesh.vertices).all() and (mesh.area_faces>0).all()


def test_proxy_rejects_invalid_dimensions_before_creating_model(tmp_path):
    with pytest.raises(ValueError):
        build_room_proxy(tmp_path/'bad','source-video',{**DEFAULT_DIMENSIONS,'width_m':float('nan')},lambda *a:None)
    assert not (tmp_path/'bad').exists()


def test_proxy_drives_finite_scenarios_without_claiming_measured_scale(tmp_path):
    build_room_proxy(tmp_path,'source-video',DEFAULT_DIMENSIONS,lambda *a:None)
    params=SimulationRequest(hazard='flood',duration_s=2,steps=4,support_band_m=.16,water_reference_y_m=0).model_dump()
    result=run_simulation(tmp_path,tmp_path/'simulations/test',params,lambda *a:None)
    assert result['calibration']['measurement_status']=='assumed'
    assert result['history'][-1]['max_water_pressure_pa']>0
    fields=np.load(tmp_path/'simulations/test/fields.npz')
    mesh=trimesh.load(tmp_path/'mesh.ply',force='mesh',process=False)
    expected=1000*9.80665*np.maximum(1-mesh.triangles_center[:,1],0)
    np.testing.assert_allclose(fields['water_pressure_pa'],expected,atol=1e-6)
    assert np.isfinite(np.load(tmp_path/'simulations/test/fields.npz')['damage']).all()


def test_moving_bed_keeps_pillow_and_laptop_attached_and_rejects_off_room(tmp_path):
    first=build_room_proxy(tmp_path/'first','source',DEFAULT_DIMENSIONS,lambda *a:None)
    moved=build_room_proxy(tmp_path/'moved','source',DEFAULT_DIMENSIONS,lambda *a:None,entity_offsets={'bed':[.2,0,.1]})
    for name in ['bed','pillow','laptop']:
        a=next(e for e in first['room_layout']['entities'] if e['key']==name)
        b=next(e for e in moved['room_layout']['entities'] if e['key']==name)
        np.testing.assert_allclose(np.array(b['observed_bounds'])-a['observed_bounds'],np.tile([.2,0,.1],(2,1)),atol=1e-6)
    with pytest.raises(ValueError,match='outside'):
        build_room_proxy(tmp_path/'bad','source',DEFAULT_DIMENSIONS,lambda *a:None,entity_offsets={'bed':[-3,0,0]})

import json
from pathlib import Path
from xml.etree import ElementTree as E
import numpy as np
import pytest
import trimesh
from backend.app.gazebo_replay_math import interpolate_frame,slerp
from backend.app.gazebo_playback import write_playback


def test_shortest_arc_rotation_and_discrete_fracture_boundary():
    assert slerp([0,0,0,1],[0,0,0,-1],.5)==pytest.approx([0,0,0,1])
    a={'time_s':0,'poses':{'shared':[0,0,0,0,0,0,1],'parent':[0,0,0,0,0,0,1]}}
    b={'time_s':1,'poses':{'shared':[2,0,0,0,0,1,0],'child':[1,0,0,0,0,0,1]}}
    mid=interpolate_frame(a,b,.5)
    assert mid['shared'][0]==1 and np.linalg.norm(mid['shared'][3:])==pytest.approx(1)
    assert 'parent' in mid and 'child' not in mid
    assert interpolate_frame(a,b,1)==b['poses']


def test_export_replay_preserves_axes_and_does_not_add_hazard_collisions(tmp_path):
    floor=trimesh.creation.box([4,.1,4]);floor.apply_translation([0,-.05,0])
    item=trimesh.creation.box([.4,.6,.2]);item.apply_translation([0,.3,0])
    body={'key':'chair','parts':['chair.seat'],'center':[0,.3,0],'size':[.4,.6,.2]}
    frames=[{'time_s':t,'objects':[{'key':'chair','position':[t,2,3],'rotation':[0,0,0,1],'deformation_y':.5}], 'failed_wall_parts':[]} for t in [0,1,2]]
    before={'objects':[body],'frames':frames,'playback_frames':frames,'meters_per_unit':1}
    summary=write_playback(tmp_path,{'floor.slab':floor,'chair.seat':item},before,{'hazard':'earthquake','duration_s':2},[],{},10)
    manifest=json.loads((tmp_path/'playback.json').read_text())
    assert summary['samples']==3 and manifest['frames'][-1]['display_s']==pytest.approx(10)
    names=[n for n,d in manifest['definitions'].items() if d['part']=='chair.seat'];assert len(names)==1
    assert manifest['frames'][1]['poses'][names[0]][:3]==[1,-3,2]
    for definition in manifest['definitions'].values():
        root=E.parse(tmp_path/definition['sdf']);assert not root.findall('.//collision')
        uri=root.find('.//mesh/uri').text
        mesh=trimesh.load((tmp_path/definition['sdf']).parent/uri,force='mesh')
        if definition['part']=='chair.seat':assert mesh.extents[2]==pytest.approx(.3)
    assert len(E.parse(tmp_path/manifest['floor_sdf']).findall('.//collision'))==1


def test_fire_effects_use_recorded_fuel_release_not_noncombustible_labels(tmp_path):
    floor=trimesh.creation.box([4,.1,4]);floor.apply_translation([0,-.05,0])
    flame={'part':'wood.panel','material':'wood','burning':True,'heat_release_w':10000,'flame_position':[0,.1,0]}
    metal={**flame,'part':'metal.leg','material':'metal','burning':False,'heat_release_w':0}
    frames=[{'time_s':t,'objects':[],'fire':{'parts':[flame,metal],'source_patches':[]}} for t in [0,1]]
    write_playback(tmp_path,{'floor.slab':floor},{'frames':frames,'objects':[],'meters_per_unit':1},
                   {'hazard':'fire','duration_s':1},[],{},5)
    definitions=json.loads((tmp_path/'playback.json').read_text())['definitions']
    parts={d['part'] for d in definitions.values()}
    assert 'flame-wood.panel' in parts and 'flame-metal.leg' not in parts
    flame=next(d for d in definitions.values() if d['part']=='flame-wood.panel')
    assert len(E.parse(tmp_path/flame['sdf']).findall('.//emissive'))==2


def test_adaptive_motion_samples_include_real_assembly_releases(tmp_path):
    from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
    from backend.app.workflow import SimulationRequest
    from backend.app.object_dynamics import prepare_scene,run_objects
    build_room_proxy(tmp_path,'fixture',DEFAULT_DIMENSIONS,lambda *_:None)
    p=SimulationRequest(hazard='earthquake',solver='rigid-objects',duration_s=3,steps=6,
                         acceleration_g=1,wall_failure=False,record_playback=True).model_dump()
    summary=run_objects(tmp_path,tmp_path/'run',p,lambda *_:None,snapshot=prepare_scene(tmp_path,p))
    preview=json.loads((tmp_path/'run/preview.json').read_text());samples=preview['playback_frames']
    assert len(samples)>len(preview['frames'])
    assert samples[0]['time_s']==0 and samples[-1]['time_s']==pytest.approx(3)
    assert summary['failure_sequence']
    assert any('::' in p['key'] for f in samples for p in f['objects'])


def test_flood_replay_fills_from_the_floor_at_each_recorded_level(tmp_path):
    floor=trimesh.creation.box([4,.1,4]);floor.apply_translation([0,-.05,0])
    frames=[{'time_s':t,'objects':[],'water_level_m':inside,'outside_water_level_m':outside}
            for t,inside,outside in [(0,0,0),(1,.3,.8),(2,.9,2)]]
    write_playback(tmp_path,{'floor.slab':floor},{'frames':frames,'objects':[],'meters_per_unit':1},
                   {'hazard':'flood','duration_s':2},[],{},5)
    manifest=json.loads((tmp_path/'playback.json').read_text())
    for frame,height in zip(manifest['frames'],[0,.3,.9]):
        names=[name for name in frame['poses'] if manifest['definitions'][name]['part']=='water-inside']
        if height==0:assert not names;continue
        assert len(names)==1
        name=names[0];sdf=tmp_path/manifest['definitions'][name]['sdf'];uri=E.parse(sdf).find('.//mesh/uri').text
        root=E.parse(sdf)
        assert float(root.find('.//material/diffuse').text.split()[-1])==1
        assert float(root.find('.//visual/transparency').text)==pytest.approx(.78)
        mesh=trimesh.load(sdf.parent/uri,force='mesh');mesh.apply_translation(frame['poses'][name][:3])
        assert mesh.bounds[0,2]==pytest.approx(0,abs=1e-7)
        assert mesh.bounds[1,2]==pytest.approx(height,abs=1e-7)

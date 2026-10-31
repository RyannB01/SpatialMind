import json
import subprocess
from pathlib import Path
import numpy as np
import pytest
from backend.app.wall_failure import assign_wall_supports, debris, failure_plan, release_scene
from backend.app.workflow import SimulationRequest
from tests.test_object_dynamics import box

ROOT=Path(__file__).resolve().parents[1]
PANEL={'part':'wall.left.panel','material':'plaster','center':[0,1.375,0],'size':[.08,2.75,2.]}
EMPTY={'paths':[],'stress_pa':np.zeros((3,0)),'growth':np.zeros((3,0))}

def params(**kwargs):
    return SimulationRequest(solver='rigid-objects',hazard='earthquake',duration_s=3,steps=30,**kwargs).model_dump()

def test_release_requires_sufficient_demand_and_known_brittle_material():
    assert not failure_plan([PANEL],params(acceleration_g=0),[0,1,3],EMPTY)
    assert not failure_plan([PANEL],params(acceleration_g=.3),[0,1,3],EMPTY)
    assert not failure_plan([PANEL],params(acceleration_g=1.5,wall_failure=False),[0,1,3],EMPTY)
    for material in ['unknown','metal','wood']:
        assert not failure_plan([{**PANEL,'material':material}],params(acceleration_g=1.5),[0,1,3],EMPTY)
    plan=failure_plan([PANEL],params(acceleration_g=1.5),[0,1,3],EMPTY)
    assert 0<plan[PANEL['part']]['time_s']<.2
    assert plan[PANEL['part']]['stress_pa']>plan[PANEL['part']]['threshold_pa']

def test_prisms_partition_panel_and_preserve_material_mass():
    parent={'key':'left_wall','label':'Left Wall','friction':.4}
    pieces=debris(PANEL,parent)
    assert len(pieces)>10
    assert sum(p['mass_kg'] for p in pieces)==pytest.approx(np.prod(PANEL['size'])*1100)
    assert sum(p['colliders'][0]['volume_m3'] for p in pieces)==pytest.approx(np.prod(PANEL['size']))
    for piece in pieces:
        world=np.asarray(piece['render_vertices'])+piece['center']
        assert np.all(world>=np.asarray(PANEL['center'])-np.asarray(PANEL['size'])/2-1e-7)
        assert np.all(world<=np.asarray(PANEL['center'])+np.asarray(PANEL['size'])/2+1e-7)


def test_coarse_wall_slabs_preserve_volume_and_mass():
    parent={'key':'left_wall','label':'Left Wall','friction':.4}
    fine=debris(PANEL,parent);coarse=debris(PANEL,parent,2.8)
    assert len(coarse)==2 and len(coarse)<len(fine)
    assert sum(p['mass_kg'] for p in coarse)==pytest.approx(sum(p['mass_kg'] for p in fine))
    assert sum(p['displaced_volume_m3'] for p in coarse)==pytest.approx(np.prod(PANEL['size']))

def test_window_releases_only_with_supporting_wall():
    request=params(acceleration_g=1.5)
    window=box('left_window',[0,1,0],[.02,1,1],0,0,False);window['label']='Left Window'
    scene=release_scene({'bodies':[window],'wall_panels':[PANEL],'part_materials':{'left_window':'glass'}},request,[0,1,3],EMPTY)
    released=scene['bodies'][0]['wall_fragments'][0]
    assert released['dynamic'] and released['mass_kg']==pytest.approx(.02*2500)
    assert released['parts']==window['parts']
    assert scene['bodies'][0]['wall_release']['time_s']>0
    scene=release_scene({'bodies':[window],'wall_panels':[PANEL]},params(acceleration_g=0),[0,1,3],EMPTY)
    assert 'wall_fragments' not in scene['bodies'][0]

def test_mounted_objects_follow_specific_support_and_keep_mass():
    cupboard=box('cupboard',[.2,1,0],[.3,2,.6],35,.04,False);cupboard['label']='Cupboard'
    other={**PANEL,'part':'wall.right.panel','center':[3,1.375,0],'material':'metal'}
    assign_wall_supports([cupboard],[PANEL,other])
    assert cupboard['wall_support']['part']==PANEL['part']
    assert cupboard['wall_support']['floor_supported']
    snapshot={'bodies':[cupboard],'wall_panels':[PANEL,other]}
    for request in [params(acceleration_g=0),params(acceleration_g=1.5,wall_failure=False)]:
        assert 'wall_fragments' not in release_scene(snapshot,request,[0,1,3],EMPTY)['bodies'][0]
    # Failure of an unrelated wall does not release an attachment on the intact metal wall.
    cupboard['wall_support']['part']=other['part']
    assert 'wall_fragments' not in release_scene(snapshot,params(acceleration_g=1.5),[0,1,3],EMPTY)['bodies'][0]
    cupboard['wall_support']['part']=PANEL['part']
    released=release_scene(snapshot,params(acceleration_g=1.5),[0,1,3],EMPTY)['bodies'][0]
    assert released['wall_release']['support_part']==PANEL['part']
    child=released['wall_fragments'][0]
    assert child['released_from']=='cupboard' and child['dynamic'] and child['mass_kg']==35
    assert child['colliders']==cupboard['colliders'] and child['parts']==cupboard['parts']

def test_support_loss_frees_cupboard_and_hanging_objects_in_engine():
    request=params(acceleration_g=1.5,enable_breakage=False)
    cupboard=box('cupboard',[.2,1,-.5],[.3,2,.5],35,.04,False)
    shelf=box('shelf',[.2,1.5,.5],[.3,.05,.5],4,.003,False)
    mirror=box('mirror',[.07,1.8,0],[.02,.4,.3],5,.002,False)
    towel=box('towel',[.1,1.1,.75],[.03,.5,.3],1.5,.001,False)
    mounted=[cupboard,shelf,mirror,towel]
    for b in mounted:b['label']=b['key'].title()
    assign_wall_supports(mounted,[PANEL])
    scene=release_scene({'bodies':[box('floor',[0,-.1,0],[10,.2,10],0,0,False)]+mounted,
                         'wall_panels':[PANEL],'params':request,'meters_per_unit':1},request,[0,1,3],EMPTY)
    result=subprocess.run(['node',str(ROOT/'frontend/scripts/object-simulation.mjs')],input=json.dumps(scene),capture_output=True,text=True,timeout=60,check=True)
    result=json.loads(result.stdout)
    assert result['frames'][0]['objects']==[]
    events=[e for e in result['failures'] if e['cause']=='wall support loss']
    assert {e['object'] for e in events}=={b['key'] for b in mounted}
    for b in mounted:
        poses=[o for f in result['frames'] for o in f['objects'] if o['key']==b['key']+'::released-support']
        assert poses and max(p['displacement_m'] for p in poses)>.05
        assert all(p['effective_mass_kg']==pytest.approx(b['mass_kg']) for p in poses)
        assert all(np.isfinite(p['position']).all() and p['position'][1]>-.1 for p in poses)
    for key in ['shelf','mirror','towel']:
        pose=next(o for o in result['frames'][-1]['objects'] if o['key']==key+'::released-support')
        original=next(b for b in mounted if b['key']==key)
        assert pose['position'][1]<original['center'][1]-.3

def test_released_wall_changes_colliders_and_falls_under_real_contacts():
    request=params(acceleration_g=1.5,enable_breakage=False)
    wall=box('left_wall',PANEL['center'],PANEL['size'],0,0,False)
    wall['parts']=[PANEL['part']];wall['label']='Left Wall';wall['colliders'][0]['part']=PANEL['part']
    scene=release_scene({'bodies':[box('floor',[0,-.1,0],[10,.2,10],0,0,False),wall],
                         'wall_panels':[PANEL],'params':request,'meters_per_unit':1},request,[0,1,3],EMPTY)
    result=subprocess.run(['node',str(ROOT/'frontend/scripts/object-simulation.mjs')],input=json.dumps(scene),capture_output=True,text=True,timeout=60,check=True)
    result=json.loads(result.stdout)
    assert not result['frames'][0]['failed_wall_parts']
    assert result['frames'][-1]['failed_wall_parts']==[PANEL['part']]
    assert result['failures'][0]['cause']=='wall tensile failure'
    initial={b['key']:b for b in scene['bodies'][1]['wall_fragments']}
    final=result['frames'][-1]['objects']
    assert len(final)==len(initial)
    assert sum(o['effective_mass_kg'] for o in final)==pytest.approx(sum(b['mass_kg'] for b in initial.values()))
    assert any(o['position'][1]<initial[o['key']]['center'][1]-.3 for o in final)
    assert all(np.isfinite(o['position']).all() and o['position'][1]>-.1 for o in final)

def test_cupboard_can_lose_component_joints_after_support_release(tmp_path):
    from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
    from backend.app.object_dynamics import prepare_scene,run_objects
    build_room_proxy(tmp_path,'reviewed',DEFAULT_DIMENSIONS,lambda *a:None)
    request=params(acceleration_g=1.5,object_overrides={'cupboard':{'break_impulse_ns':1}})
    snapshot=prepare_scene(tmp_path,request)
    cupboard=next(b for b in snapshot['bodies'] if b['key']=='cupboard')
    assert not cupboard['dynamic'] and len(cupboard['fragments'])==9
    assert all(b['dynamic'] for b in cupboard['fragments'])
    target=tmp_path/'simulation';result=run_objects(tmp_path,target,request,lambda *a:None,snapshot=snapshot)
    support=next(e for e in result['failure_sequence'] if e['object']=='cupboard' and e['cause']=='wall support loss')
    broken=next(e for e in result['failure_sequence'] if e['object']=='cupboard::released-support')
    assert broken['time_s']>=support['time_s']
    assert broken['released_mass_kg']==pytest.approx(35)
    assert broken['linear_momentum_error_kg_m_s']<1e-3
    objects={o['key']:o for o in result['objects']}
    assert len(objects)==len(result['objects'])
    for key in broken['parts']:
        assert objects[key]['dynamic'] and objects[key]['released_from']=='cupboard'
    preview=json.loads((target/'preview.json').read_text())
    assert not any('cupboard' in o['key'] for o in preview['frames'][0]['objects'])
    assert sum(o['effective_mass_kg'] for o in preview['frames'][-1]['objects'] if o['key'] in broken['parts'])==pytest.approx(35)

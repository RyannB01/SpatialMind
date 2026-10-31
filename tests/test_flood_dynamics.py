import json
import shutil
import subprocess
from pathlib import Path
import numpy as np
import pytest
from backend.app.flood_dynamics import failure_plan,profile,wet_capacity
from backend.app.object_dynamics import prepare_scene
from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
from backend.app.workflow import SimulationRequest
from backend.app.wall_failure import release_scene
from tests.test_object_dynamics import box

ROOT=Path(__file__).resolve().parents[1]
PANEL={'part':'wall.left.panel','material':'plaster','center':[-2,1.375,0],'size':[.08,2.75,2.]}


def test_wet_strength_depends_on_material_duration_and_actual_immersion():
    p=SimulationRequest(hazard='flood',duration_s=600,water_level_m=2.75).model_dump()
    times=np.array([0,60,300,600.])
    plaster=wet_capacity(PANEL,p,times)
    # A linearly rising level wets half this wall on average over 600 s.
    assert plaster['wet_exposure_s'][-1]==pytest.approx(300)
    assert plaster['residual_strength_ratio'][0]==1
    assert np.all(np.diff(plaster['residual_strength_ratio'])<=0)
    drywall=wet_capacity({**PANEL,'material':'drywall'},p,times)
    assert drywall['residual_strength_ratio'][-1]<plaster['residual_strength_ratio'][-1]
    for material in ['metal','concrete','unknown']:
        assert np.all(wet_capacity({**PANEL,'material':material},p,times)['residual_strength_ratio']==1)
    dry=wet_capacity(PANEL,{**p,'water_level_m':0},times)
    assert np.all(dry['wet_exposure_s']==0) and np.all(dry['residual_strength_ratio']==1)
    assert np.all(wet_capacity(PANEL,{**p,'flood_wet_strength':False},times)['residual_strength_ratio']==1)


def test_wood_water_uptake_is_material_scoped_and_does_not_replace_labels(tmp_path):
    from backend.app.fire_materials import object_material_assignments
    build_room_proxy(tmp_path,'reviewed',DEFAULT_DIMENSIONS,lambda *_:None)
    before=object_material_assignments(tmp_path)
    p=SimulationRequest(solver='rigid-objects',hazard='flood').model_dump()
    bodies={b['key']:b for b in prepare_scene(tmp_path,p)['bodies']}
    wood=bodies['cupboard']['flood_profile']
    assert wood['water_absorption_kg']>0 and wood['wetting_time_s']==1800
    assert not bodies['fan'].get('flood_profile')
    assert object_material_assignments(tmp_path)==before


def test_differential_water_and_current_overload_brittle_wall_only():
    p=SimulationRequest(solver='rigid-objects',hazard='flood',duration_s=20,water_level_m=3).model_dump()
    plan=failure_plan([PANEL],p);event=plan[PANEL['part']]
    assert 0<event['time_s']<20 and event['stress_pa']>event['threshold_pa']
    assert not failure_plan([PANEL],{**p,'flood_outside_level_m':3})
    assert not failure_plan([PANEL],{**p,'water_level_m':0})
    assert not failure_plan([PANEL],{**p,'wall_failure':False})
    assert not failure_plan([{**PANEL,'material':'unknown'}],p)
    assert failure_plan([PANEL],{**p,'flood_outside_level_m':3,'flood_flow_speed_m_s':3})
    assert not failure_plan([PANEL],{**p,'flood_outside_level_m':3,'flood_flow_speed_m_s':3,'flood_flow_direction_deg':90})


def test_flood_profiles_use_hulls_and_keep_rail_separate(tmp_path):
    build_room_proxy(tmp_path,'reviewed',DEFAULT_DIMENSIONS,lambda *a:None)
    p=SimulationRequest(solver='rigid-objects',hazard='flood').model_dump()
    bodies={b['key']:b for b in prepare_scene(tmp_path,p)['bodies']}
    bottle=bodies['toiletries.bottle0'];assert bottle['displaced_volume_m3']*1000>bottle['mass_kg']
    assert bottle['displaced_volume_m3']==pytest.approx(bottle['colliders'][0]['volume_m3'])
    bag=bodies['backpack'];assert bag['displaced_volume_m3']*1000>bag['mass_kg']
    assert bag['flood_profile']['trapped_air_m3']==pytest.approx(.006)
    assert not bodies['towel.rail']['dynamic']
    cloth=bodies['towel.cloth'];assert cloth['mass_kg']==.3 and cloth['flood_fragments'][0]['dynamic']
    assert cloth['flood_fragments'][0]['parts']==['towel.cloth']
    p['object_overrides']={'backpack':{'displaced_volume_m3':.001}}
    body=next(b for b in prepare_scene(tmp_path,p)['bodies'] if b['key']=='backpack')
    assert body['flood_profile']['trapped_air_m3']==0 and body['displaced_volume_m3']==pytest.approx(.001)


def test_lintel_falls_after_both_lower_side_supports_fail():
    left={'part':'wall.back.left','material':'plaster','center':[-1,1.375,-2],'size':[1,2.75,.08]}
    right={**left,'part':'wall.back.right','center':[1,1.375,-2]}
    lintel={**left,'part':'wall.back.above','center':[0,2.5,-2],'size':[1,.5,.08]}
    p=SimulationRequest(solver='rigid-objects',hazard='flood',duration_s=20,water_level_m=3).model_dump()
    plan=failure_plan([left,right,lintel],p)
    assert plan[lintel['part']]['mode']=='flood loss of adjoining lower wall supports'
    assert plan[lintel['part']]['time_s']==max(plan[left['part']]['time_s'],plan[right['part']]['time_s'])
    assert lintel['part'] not in failure_plan([left,{**right,'material':'metal'},lintel],p)


def test_reference_floaters_rise_and_loose_cloth_releases_but_heavy_object_sinks():
    floor=box('floor',[0,-.1,0],[20,.2,20],0,0,False)
    bottle=box('bottle',[-2,.1,0],[.08,.2,.08],.3,.001)
    bag=box('backpack',[0,.2,0],[.3,.4,.3],3,.0063)
    _,bag['flood_profile']=profile('backpack','backpack.body',0,.036,.036)
    cloth=box('towel.cloth',[2,.35,0],[.04,.3,.4],.3,.0022,False)
    _,cloth['flood_profile']=profile('towel','towel.cloth',0,.0048,.0048)
    cloth['flood_attachment_force_n']=1
    cloth['flood_fragments']=[{**cloth,'key':'towel.cloth::washed-off','dynamic':True,'released_from':'towel.cloth'}]
    heavy=box('heavy',[4,.2,0],[.3,.4,.3],20,.002)
    p=SimulationRequest(solver='rigid-objects',hazard='flood',duration_s=20,steps=40,water_level_m=1,wall_failure=False).model_dump()
    data={'bodies':[floor,bottle,bag,cloth,heavy],'params':p,'meters_per_unit':1}
    r=subprocess.run([shutil.which('node'),str(ROOT/'frontend/scripts/object-simulation.mjs')],input=json.dumps(data),capture_output=True,text=True,timeout=40)
    assert r.returncode==0,r.stderr
    result=json.loads(r.stdout);last={p['key']:p for p in result['frames'][-1]['objects']}
    assert last['bottle']['position'][1]>.7 and last['backpack']['position'][1]>.5
    assert last['towel.cloth::washed-off']['position'][1]>.4
    assert last['heavy']['position'][1]==pytest.approx(.2,abs=.01)
    assert any(e['cause']=='cloth washed off rail' for e in result['failures'])
    assert last['backpack']['effective_mass_kg']>3 and last['backpack']['trapped_air_m3']<.006
    assert np.isfinite([x for f in result['frames'] for o in f['objects'] for x in o['position']+o['rotation']]).all()


def test_waterlogging_can_end_floatation_and_drag_moves_with_current():
    code="""import {waterState,dragForce} from './frontend/scripts/flood-water.mjs';
const body={size:[.3,.4,.3],mass_kg:3,displaced_volume_m3:.0063,flood_profile:{solid_volume_m3:.0003,trapped_air_m3:.006,air_leak_time_s:90,water_absorption_kg:1.5,wetting_time_s:45}};
const fresh=waterState(body,0),wet=waterState(body,600),drag=dragForce(body,[0,0,0],[2,0,0],1,.01);console.log(JSON.stringify({fresh,wet,drag}));"""
    r=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,text=True,capture_output=True,timeout=20)
    assert r.returncode==0,r.stderr
    d=json.loads(r.stdout)
    assert d['fresh']['volume']*1000>d['fresh']['mass']
    assert d['wet']['volume']*1000<d['wet']['mass'] and d['wet']['mass']>4.4
    assert d['drag'][0]>0 and d['drag'][1:]==[0,0] and d['drag'][0]*.01<=3*2


def test_pressure_releases_wall_prisms_and_pushes_them_outward():
    panel={**PANEL,'part':'wall.right.panel','center':[1,1.375,0]}
    wall=box('right_wall',panel['center'],panel['size'],0,0,False);wall['parts']=[panel['part']];wall['label']='Right wall';wall['colliders'][0]['part']=panel['part']
    floor=box('floor',[0,-.1,0],[4,.2,4],0,0,False);floor['label']='Floor'
    p=SimulationRequest(solver='rigid-objects',hazard='flood',duration_s=3,steps=30,water_level_m=3).model_dump()
    cracks={'paths':[],'stress_pa':np.zeros((31,0)),'growth':np.zeros((31,0))}
    data=release_scene({'bodies':[floor,wall],'wall_panels':[panel],'params':p,'meters_per_unit':1},p,np.linspace(0,3,31),cracks)
    r=subprocess.run([shutil.which('node'),str(ROOT/'frontend/scripts/object-simulation.mjs')],input=json.dumps(data),text=True,capture_output=True,timeout=40)
    assert r.returncode==0,r.stderr
    d=json.loads(r.stdout);last=d['frames'][-1]
    assert last['failed_wall_parts']==[panel['part']]
    assert d['failures'][0]['cause']=='flood wall failure'
    assert len(last['objects'])>10
    assert np.mean([o['position'][0] for o in last['objects']])>1.05
    assert sum(o['effective_mass_kg'] for o in last['objects'])==pytest.approx(np.prod(panel['size'])*1100)


@pytest.mark.parametrize('inside,outside',[(1,0),(0,1)])
def test_outside_objects_use_outside_depth_while_inside_uses_room_depth(inside,outside):
    floor=box('floor',[0,-.1,0],[2,.2,2],0,0,False);floor['label']='Floor'
    bodies=[floor,box('inside',[0,.1,0],[.1,.2,.1],.3,.001),box('outside',[3,.1,0],[.1,.2,.1],.3,.001)]
    p=SimulationRequest(solver='rigid-objects',hazard='flood',duration_s=3,steps=12,water_level_m=inside,flood_outside_level_m=outside,wall_failure=False).model_dump()
    data=release_scene({'bodies':bodies,'wall_panels':[],'params':p,'meters_per_unit':1},p,np.linspace(0,3,13),{})
    r=subprocess.run([shutil.which('node'),str(ROOT/'frontend/scripts/object-simulation.mjs')],input=json.dumps(data),text=True,capture_output=True,timeout=30)
    assert r.returncode==0,r.stderr
    last=json.loads(r.stdout)['frames'][-1];poses={o['key']:o for o in last['objects']}
    for key,depth in [('inside',inside),('outside',outside)]:
        if depth:assert poses[key]['position'][1]>.7
        else:assert poses[key]['position'][1]==pytest.approx(.1,abs=.005) and poses[key]['submerged_fraction']==0
    assert last['outside_water_level_m']==outside


def test_fast_current_carries_bodies_beyond_50m_without_ground_cliff():
    floor=box('floor',[0,-.1,0],[2,.2,6],0,0,False,friction=.05);floor['label']='Floor'
    bodies=[floor,box('floater',[0,.15,-1],[.3,.3,.3],1,.01,friction=.05),box('sinker',[0,.1,1],[.2,.2,.2],10,.0005,friction=.05)]
    p=SimulationRequest(solver='rigid-objects',hazard='flood',duration_s=20,steps=40,water_level_m=2,flood_outside_level_m=2,flood_flow_speed_m_s=5,wall_failure=False).model_dump()
    data=release_scene({'bodies':bodies,'wall_panels':[],'params':p,'meters_per_unit':1},p,np.linspace(0,20,41),{})
    assert data['environment']['ground_extent_m']>=120
    r=subprocess.run([shutil.which('node'),str(ROOT/'frontend/scripts/object-simulation.mjs')],input=json.dumps(data),text=True,capture_output=True,timeout=40)
    assert r.returncode==0,r.stderr
    frames=json.loads(r.stdout)['frames'];last={o['key']:o for o in frames[-1]['objects']}
    assert last['floater']['position'][0]>50 and last['sinker']['position'][0]>50
    assert last['floater']['position'][1]>1.7
    assert last['sinker']['position'][1]==pytest.approx(.1,abs=.01)
    assert all(o['position'][1]>-.01 for f in frames for o in f['objects'])

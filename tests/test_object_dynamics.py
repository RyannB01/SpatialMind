"""Actual Rapier engine checks; no trajectory is mocked as a physics result."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from backend.app.object_dynamics import prepare_scene,run_objects
from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
from backend.app.workflow import SimulationRequest

ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('enabled',[True,False])
def test_impact_breakage_preserves_mass_and_fixed_cupboard(tmp_path,enabled):
    build_room_proxy(tmp_path,'reviewed',DEFAULT_DIMENSIONS,lambda *a:None)
    # Isolate furniture joints from the independently controlled wall release model.
    params=SimulationRequest(solver='rigid-objects',hazard='earthquake',duration_s=6,steps=40,acceleration_g=.8,wall_failure=False,enable_breakage=enabled,object_overrides={'chair':{'break_impulse_ns':3}}).model_dump()
    snapshot=prepare_scene(tmp_path,params);output=tmp_path/'simulation'
    result=run_objects(tmp_path,output,params,lambda *a:None,snapshot=snapshot)
    assert not next(b for b in result['objects'] if b['key']=='cupboard')['dynamic']
    preview=json.loads((output/'preview.json').read_text())
    assert all('cupboard' not in [o['key'] for o in f['objects']] for f in preview['frames'])
    if enabled:
        assert {e['object'] for e in result['failure_sequence']} >= {'fan','chair'}
        for event in result['failure_sequence']:
            parent=next(b for b in snapshot['bodies'] if b['key']==event['object'])
            assert event['released_mass_kg']==pytest.approx(parent['mass_kg'])
            assert event['impulse_ns']>event['threshold_ns']
            assert event['linear_momentum_error_kg_m_s']<1e-3
        with np.load(output/'fields.npz') as data:
            assert np.isfinite(data['positions_m']).all()
            assert len(data['active'][0].nonzero()[0])==15
            assert data['active'][-1].sum()>data['active'][0].sum()
    else:
        assert result['failure_sequence']==[]
        assert all(len(frame['objects'])==15 for frame in preview['frames'])


def test_refined_room_chair_bed_and_desk_lift_in_one_meter_flood(tmp_path):
    build_room_proxy(tmp_path,'reviewed',DEFAULT_DIMENSIONS,lambda *a:None)
    params=SimulationRequest(solver='rigid-objects',hazard='flood',duration_s=20,steps=40,water_level_m=1,water_reference_y_m=0,wall_failure=False).model_dump()
    output=tmp_path/'simulation'
    run_objects(tmp_path,output,params,lambda *a:None,snapshot=prepare_scene(tmp_path,params))
    preview=json.loads((output/'preview.json').read_text())
    poses={o['key']:o for o in preview['frames'][-1]['objects']}
    assert poses['chair']['displacement_m']>.2
    assert poses['bed']['displacement_m']>.25
    assert poses['desk']['displacement_m']>.1
    assert 'cupboard' not in poses
    assert not next(b for b in preview['objects'] if b['key']=='cupboard')['dynamic']


def box(key,center,size,mass,volume,dynamic=True,friction=.4):
    vertices=np.array([[x,y,z] for x in [-.5,.5] for y in [-.5,.5] for z in [-.5,.5]])*size
    return {'key':key,'parts':[key],'dynamic':dynamic,'center':center,'size':size,
            'mass_kg':mass,'friction':friction,'displaced_volume_m3':volume,'heat_capacity_j_kg_k':1000,
            'colliders':[{'part':key,'vertices':vertices.ravel().tolist(),'volume_m3':float(np.prod(size))}]}


def engine(hazard,**changes):
    params=SimulationRequest(solver='rigid-objects',hazard=hazard,duration_s=2,steps=8,**changes).model_dump()
    bodies=[box('floor',[0,-.1,0],[20,.2,20],0,0,False),box('light',[-1,.2,0],[.4,.4,.4],2,.02),box('heavy',[1,.2,0],[.4,.4,.4],50,.02)]
    result=subprocess.run([shutil.which('node'),str(ROOT/'frontend/scripts/object-simulation.mjs')],input=json.dumps({'bodies':bodies,'params':params,'meters_per_unit':1}),capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stderr
    return json.loads(result.stdout),bodies,params


def test_gravity_contact_and_zero_excitation_rest():
    result,_,_=engine('earthquake',acceleration_g=0)
    for frame in result['frames']:
        for pose in frame['objects']:
            assert pose['position'][1]==pytest.approx(.2,abs=.004)
            assert pose['displacement_m']<.003


def test_ground_motion_drives_rotation_or_translation():
    result,_,_=engine('earthquake',acceleration_g=1,object_friction=.4)
    assert max(p['displacement_m'] for f in result['frames'] for p in f['objects'])>.03
    assert all(np.isfinite(p['position']+p['rotation']).all() for f in result['frames'] for p in f['objects'])


def test_short_ground_motion_pulse_allows_frictional_settling():
    pulsed,_,_=engine('earthquake',acceleration_g=1,frequency_hz=.5,earthquake_motion_duration_s=.5)
    continuous,_,_=engine('earthquake',acceleration_g=1,frequency_hz=.5)
    def final_travel(result):
        a={p['key']:p for p in result['frames'][-2]['objects']}
        return max(np.linalg.norm(np.asarray(p['position'])-a[p['key']]['position']) for p in result['frames'][-1]['objects'])
    assert final_travel(pulsed)<.003
    assert final_travel(continuous)>.03


def test_buoyancy_lifts_light_object_and_heavy_object_stays_on_floor():
    result,_,_=engine('flood',water_level_m=1)
    objects={o['key']:o for o in result['frames'][-1]['objects']}
    assert objects['light']['position'][1]>.5
    assert objects['heavy']['position'][1]==pytest.approx(.2,abs=.005)


def test_bottom_up_immersion_samples_three_layers_and_integrates_volume():
    result,_,_=engine('flood',water_level_m=.2)
    assert all(o['submerged_fraction']==0 for o in result['frames'][0]['objects'])
    for frame in result['frames']:
        heavy=next(o for o in frame['objects'] if o['key']=='heavy')
        lower,middle,upper=heavy['wet_layers']
        assert lower>=middle>=upper
        expected=np.clip((frame['water_level_m']-(heavy['position'][1]-.2))/.4,0,1)
        assert heavy['submerged_fraction']==pytest.approx(expected,abs=.005)
        assert heavy['submerged_volume_m3']==pytest.approx(.02*expected,abs=.0001)
        assert heavy['buoyancy_n']==pytest.approx(1000*9.80665*heavy['submerged_volume_m3'])
    heavy=next(o for o in result['frames'][-1]['objects'] if o['key']=='heavy')
    assert heavy['wet_layers'][0]>.99 and .45<heavy['wet_layers'][1]<.55 and heavy['wet_layers'][2]<.01


def test_heat_is_conserved_without_artificial_motion():
    result,bodies,params=engine('fire',heat_power_w=1000,heat_loss_rate_s=0)
    frame=result['frames'][-1]
    energy=sum((p['temperature_c']-20)*b['mass_kg']*1000 for p,b in zip(frame['objects'],bodies[1:]))
    assert energy==pytest.approx(params['heat_power_w']*params['duration_s'],rel=1e-9)
    assert max(p['displacement_m'] for p in frame['objects'])<.003


def test_room_uses_compound_parts_and_explicit_mounting(tmp_path):
    build_room_proxy(tmp_path,'reviewed',DEFAULT_DIMENSIONS,lambda *a:None)
    params=SimulationRequest(solver='rigid-objects',hazard='earthquake').model_dump()
    scene=prepare_scene(tmp_path,params);bodies={b['key']:b for b in scene['bodies']}
    assert len(bodies['chair']['colliders'])>4
    assert not bodies['mirror']['dynamic'] and not bodies['shelf']['dynamic'] and not bodies['cupboard']['dynamic']
    assert bodies['pillow']['dynamic'] and len([k for k in bodies if k.startswith('toiletries.')])==5
    cupboard_front=max(max(np.asarray(c['vertices']).reshape(-1,3)[:,2])+bodies['cupboard']['center'][2] for c in bodies['cupboard']['colliders'])
    chair_back=min(min(np.asarray(c['vertices']).reshape(-1,3)[:,2])+bodies['chair']['center'][2] for c in bodies['chair']['colliders'])
    assert chair_back-cupboard_front>.04
    mattress=next(c for c in bodies['bed']['buoyancy_components'] if c['size'][1]<.13 and c['size'][0]>.8)
    assert mattress['displaced_volume_m3']>.1
    assert sum(c['displaced_volume_m3'] for c in bodies['bed']['buoyancy_components'])==pytest.approx(bodies['bed']['displaced_volume_m3'])
    params['object_overrides']={'chair':{'mass_kg':-1}}
    with pytest.raises(ValueError,match='physical bounds'):prepare_scene(tmp_path,params)


def test_default_plastic_chair_remains_one_piece_in_strong_shaking(tmp_path):
    build_room_proxy(tmp_path,'reviewed',DEFAULT_DIMENSIONS,lambda *a:None)
    params=SimulationRequest(solver='rigid-objects',hazard='earthquake',duration_s=5,steps=30,acceleration_g=.8).model_dump()
    snapshot=prepare_scene(tmp_path,params)
    chair=next(b for b in snapshot['bodies'] if b['key']=='chair')
    assert not chair.get('fragments')
    output=tmp_path/'simulation'
    result=run_objects(tmp_path,output,params,lambda *a:None,snapshot=snapshot)
    preview=json.loads((output/'preview.json').read_text())
    assert all(any(o['key']=='chair' for o in f['objects']) for f in preview['frames'])
    assert not any(e['object']=='chair' for e in result['failure_sequence'])

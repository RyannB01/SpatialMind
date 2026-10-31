import json
import shutil
import subprocess
from pathlib import Path
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]


def test_capacity_is_material_dependent_and_irreversible():
    code="""import {residualStrength,thermalCapacity,failureDemand} from './frontend/scripts/thermal-structure.mjs';
const history=new Map();
const hot={part:'wall',material:'plaster',temperature_c:600,core_temperature_c:150,burned_fraction:0};
const a=thermalCapacity([hot],300,history)[0];const cooled=thermalCapacity([{...hot,temperature_c:20,core_temperature_c:20}],1,history)[0];
const wall={kind:'wall',height_m:2.75,thickness_m:.08,young_pa:2e9,strength_pa:5e5,restraint_ratio:.1,expansion_1_k:12e-6,density_kg_m3:1100};
console.log(JSON.stringify({cold:failureDemand(wall,[{...hot,temperature_c:20,core_temperature_c:20,capacity:1}]),hot:failureDemand(wall,[a]),cooled,
steel:residualStrength('metal',800,800),concrete:residualStrength('concrete',800,800),unknown:residualStrength('unknown',800,800),
charred:residualStrength('wood',20,20,.7),unburned:residualStrength('wood',20,20,0)}));"""
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,capture_output=True,text=True,check=True)
    data=json.loads(result.stdout)
    assert not data['cold']['failed'] and data['hot']['failed']
    assert data['cooled']['capacity']==data['hot']['capacity_ratio']
    assert 0<data['steel']<data['concrete']<1
    assert data['charred']<data['unburned'] and data['unknown']==1
    assert data['hot']['stress_pa']>data['hot']['threshold_pa'] and data['hot']['bow_radians']>0


def test_fire_prepares_mass_preserving_wall_and_mount_dependencies(tmp_path):
    from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
    from backend.app.object_dynamics import prepare_scene
    from backend.app.fire_structure import thermal_release_scene
    from backend.app.workflow import SimulationRequest
    build_room_proxy(tmp_path,'fixture',DEFAULT_DIMENSIONS,lambda *_:None)
    params=SimulationRequest(hazard='fire',solver='rigid-objects',fire_mode='material-fire').model_dump()
    original=prepare_scene(tmp_path,params);scene=thermal_release_scene(original,params)
    assert not any('fire_release' in b for b in original['bodies'])
    wall=next(b for b in scene['bodies'] if b['key']=='wall.right.panel')
    volume=sum(c['volume_m3'] for c in wall['colliders'])
    assert sum(p['mass_kg'] for p in wall['fire_fragments'])==pytest.approx(volume*1100)
    assert wall['fire_release']['material']=='plaster'
    cupboard=next(b for b in scene['bodies'] if b['key']=='cupboard')
    assert cupboard['fire_release']['support_part'].startswith('wall.')
    assert cupboard['fire_fragments'][0]['dynamic']
    lintel=next(b for b in scene['bodies'] if b['key']=='wall.front.above')
    assert lintel['fire_release']['support_mode']=='all'
    assert set(lintel['fire_release']['support_parts'])=={'wall.front.left','wall.front.right'}
    floor=next(b for b in scene['bodies'] if b['key']=='floor');assert 'fire_release' not in floor


def test_hot_wall_and_attached_object_release_but_cold_wall_remains():
    from backend.app.workflow import SimulationRequest
    def body(key,center,size,dynamic=False):
        vertices=np.array([[x,y,z] for x in [-.5,.5] for y in [-.5,.5] for z in [-.5,.5]])*size
        return dict(key=key,label=key,parts=[key],center=center,size=size,dynamic=dynamic,mass_kg=1,
                    friction=.4,displaced_volume_m3=.001,heat_capacity_j_kg_k=1000,
                    colliders=[dict(part=key,vertices=vertices.ravel().tolist(),volume_m3=float(np.prod(size)))])
    floor=body('floor',[0,-.1,0],[4,.2,4]);wall=body('wall.test',[0,.5,0],[.08,1,.5])
    piece=body('wall.test.debris.0',[0,.5,0],[.08,1,.5],True)
    wall['fire_fragments']=[piece];wall['fire_release']=dict(kind='wall',height_m=1,thickness_m=.08,young_pa=2e9,strength_pa=5e5,
                    restraint_ratio=.1,expansion_1_k=12e-6,density_kg_m3=1100,normal_axis=0,bow_sign=1,material='plaster')
    mounted=body('fixture',[.5,.8,0],[.1,.1,.1]);released={**mounted,'key':'fixture::released','dynamic':True}
    mounted['fire_release']=dict(kind='assembly',cold_utilization=.25,support_part='wall.test');mounted['fire_fragments']=[released]
    part=dict(part='wall.test',body_key='wall.test',material='plaster',center=wall['center'],size=wall['size'],area_m2=.5,
              mass_kg=.1,skin_mass_kg=.09,cp=1000,conductivity=.001,degradation_c=150,ignition_c=None,heat_of_combustion=0,hrr_w_m2=0,fuel_fraction=0)
    def run(power):
        params=SimulationRequest(hazard='fire',solver='rigid-objects',fire_mode='material-fire',duration_s=3,steps=6,
                                 heat_power_w=power,source_position=[0,.5,0]).model_dump()
        payload=dict(params=params,bodies=[floor,wall,mounted],meters_per_unit=1,fire=dict(parts=[part],version='test',limitation='test'))
        result=subprocess.run([shutil.which('node'),str(ROOT/'frontend/scripts/object-simulation.mjs')],cwd=ROOT,
                              input=json.dumps(payload),text=True,capture_output=True,timeout=30)
        assert result.returncode==0,result.stderr
        return json.loads(result.stdout)
    cold=run(0);hot=run(30000)
    assert not cold['failures'] and not cold['frames'][-1]['failed_wall_parts']
    assert hot['failures'][0]['cause']=='fire wall capacity failure'
    assert hot['failures'][1]['cause']=='fire support loss'
    assert 'wall.test' in hot['frames'][-1]['failed_wall_parts']
    assert hot['frames'][-1]['objects'] and all(np.isfinite(p['position']).all() for p in hot['frames'][-1]['objects'])

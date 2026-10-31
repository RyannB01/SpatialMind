"""Conservation and semantic checks for the reduced material fire model."""
import json
import shutil
import subprocess
from pathlib import Path
import numpy as np
import pytest
from backend.app.room_proxy import build_room_proxy,DEFAULT_DIMENSIONS
from backend.app.object_dynamics import prepare_scene
from backend.app.workflow import SimulationRequest
from backend.app.fire_materials import object_material_assignments
ROOT=Path(__file__).resolve().parents[1]

def run_fire(material='fabric',power=30000,vent=300000):
    fuel=material in ('fabric','plastic')
    part={'part':'test','body_key':'test','material':material,'center':[0,.2,0],'size':[.4,.4,.4],
          'area_m2':.96,'mass_kg':.5,'skin_mass_kg':.1,'cp':1500,'conductivity':.05,'degradation_c':100,
          'ignition_c':260 if fuel else None,'heat_of_combustion':18e6 if fuel else 0,
          'hrr_w_m2':160000 if fuel else 0,'fuel_fraction':.9 if fuel else 0}
    code="""import {ComponentFire,blocked} from './frontend/scripts/component-fire.mjs';
import fs from 'node:fs';const input=JSON.parse(fs.readFileSync(0,'utf8'));
const fire=new ComponentFire({parts:[input.part]},input.params,[0,.2,0]);
for(let i=1;i<=1000;i++)fire.step(.1,i*.1,p=>p.center);
console.log(JSON.stringify({frame:fire.frame(),events:fire.events,blocked:blocked([-1,0,0],[1,0,0],[{part:'wall',center:[0,0,0],size:[.1,2,2]}],null)}));"""
    params={'heat_power_w':power,'heat_loss_rate_s':0,'fire_ventilation_limit_w':vent}
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,input=json.dumps({'part':part,'params':params}),text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    return json.loads(result.stdout)

def test_fire_conserves_absorbed_heat_and_finite_fuel():
    result=run_fire();f=result['frame'];energy=f['energy']
    assert result['events'][0]['type']=='ignition'
    assert energy['stored_j']+energy['cooling_j']==pytest.approx(energy['absorbed_j'],rel=1e-9)
    assert energy['absorbed_j']<=energy['ignition_j']+energy['fuel_j']
    assert 0<energy['fuel_j']<=.5*.9*18e6+1e-6
    assert 0<f['parts'][0]['burned_fraction']<=1+1e-9
    assert f['smoke_mass_kg']>0 and result['blocked']

def test_no_heat_no_ignition_and_noncombustible_or_unknown_do_not_burn():
    result=run_fire(power=0);assert result['events']==[]
    assert result['frame']['parts'][0]['temperature_c']==20
    for material in ('metal','unknown'):
        result=run_fire(material,power=100000)
        assert result['events']==[] and result['frame']['energy']['fuel_j']==0
        assert result['frame']['parts'][0]['temperature_c']>20
    result=run_fire(vent=0)
    assert result['events']==[] and result['frame']['energy']['fuel_j']==0

def test_fire_snapshot_uses_labels_and_changes_with_label_content(tmp_path):
    build_room_proxy(tmp_path,'reviewed',DEFAULT_DIMENSIONS,lambda *a:None)
    params=SimulationRequest(solver='rigid-objects',hazard='fire',fire_mode='material-fire').model_dump()
    first=prepare_scene(tmp_path,params)
    parts={p['part']:p for p in first['fire']['parts']}
    inspected=object_material_assignments(tmp_path)
    bed=next(o for o in inspected['objects'] if o['key']=='bed')
    rail=next(p for p in bed['parts'] if p['part']=='bed.rail-1')
    assert rail['material']=='metal' and not rail['combustible']
    assert next(p for p in bed['parts'] if p['part']=='bed.mattress')['combustible']
    assert parts['bed.mattress']['material']=='fabric'
    assert parts['bed.rail-1']['material']=='metal'
    assert parts['wall.back.above']['fuel_fraction']==0
    assert parts['wall.back.above']['ambient_boundary']
    assert parts['floor.slab']['ambient_boundary'] and parts['door.panel']['ambient_boundary']
    assert not parts['cupboard.door-1']['ambient_boundary']
    assert not parts['bed.mattress']['ambient_boundary']
    file=tmp_path/'materials/faces.npz'
    with np.load(file) as data:arrays={k:data[k] for k in data.files}
    arrays['labels']=np.zeros_like(arrays['labels']);np.savez_compressed(file,**arrays)
    second=prepare_scene(tmp_path,params)
    assert first['fire']['labels_sha256']!=second['fire']['labels_sha256']
    assert all(p['material']=='unknown' and p['fuel_fraction']==0 for p in second['fire']['parts'])


def test_rapier_plastic_softening_matches_recorded_deformation_and_mass():
    def box(key,center,size,mass,volume,dynamic=True):
        vertices=np.array([[x,y,z] for x in [-.5,.5] for y in [-.5,.5] for z in [-.5,.5]])*size
        return {'key':key,'parts':[key],'dynamic':dynamic,'center':center,'size':size,'mass_kg':mass,'friction':.4,'displaced_volume_m3':volume,'heat_capacity_j_kg_k':1500,'colliders':[{'part':key,'vertices':vertices.ravel().tolist(),'volume_m3':float(np.prod(size))}]}
    params=SimulationRequest(solver='rigid-objects',hazard='fire',fire_mode='material-fire',duration_s=8,steps=16,heat_power_w=100000,source_position=[0,.3,0]).model_dump()
    bodies=[box('floor',[0,-.1,0],[4,.2,4],0,0,False),box('chair',[0,.2,0],[.4,.4,.4],.5,.02)]
    part={'part':'chair','body_key':'chair','material':'plastic','center':[0,.2,0],'size':[.4,.4,.4],'area_m2':.96,'mass_kg':.5,'skin_mass_kg':.02,'cp':1500,'conductivity':.05,'degradation_c':100,'ignition_c':350,'heat_of_combustion':25e6,'hrr_w_m2':200000,'fuel_fraction':.9}
    result=subprocess.run([shutil.which('node'),str(ROOT/'frontend/scripts/object-simulation.mjs')],cwd=ROOT,input=json.dumps({'bodies':bodies,'params':params,'meters_per_unit':1,'fire':{'parts':[part],'version':'test','limitation':'reference'}}),text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    result=json.loads(result.stdout);chair=result['frames'][-1]['objects'][0]
    assert chair['deformation_y']<.7
    assert 0<chair['effective_mass_kg']<=.5
    assert np.isfinite(chair['position']+chair['rotation']).all()
    assert not result['failures']


def test_floor_fire_ignites_lower_fuel_then_spreads_upward_with_char():
    code="""import {ComponentFire} from './frontend/scripts/component-fire.mjs';
const base={body_key:'test',mass_kg:.5,skin_mass_kg:.02,cp:1500,conductivity:.05,degradation_c:200,heat_of_combustion:18e6,hrr_w_m2:160000,fuel_fraction:.9,area_m2:.5,size:[.4,.08,.4]};
const parts=[{...base,part:'lower',material:'fabric',center:[0,.25,0],ignition_c:260},{...base,part:'upper',material:'wood',center:[0,.8,0],ignition_c:320},{...base,part:'metal',material:'metal',center:[.7,.25,0],ignition_c:null,heat_of_combustion:0,fuel_fraction:0}];
const fire=new ComponentFire({parts},{heat_power_w:30000,heat_loss_rate_s:0,fire_ventilation_limit_w:300000},[0,.02,0]);
const samples=[];for(let i=1;i<=1000;i++){fire.step(.1,i/10,p=>p.center);if(i%100===0)samples.push(fire.frame());}
console.log(JSON.stringify({events:fire.events,samples}));"""
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    data=json.loads(result.stdout);ignitions={e['part']:e['time_s'] for e in data['events'] if e['type']=='ignition'}
    assert ignitions['lower']<ignitions['upper'] and 'metal' not in ignitions
    assert all(f['source_position'][1]==.02 for f in data['samples'])
    chars=[f['parts'][0]['char_fraction'] for f in data['samples']]
    assert chars[-1]>.5 and np.all(np.diff(chars)>=0)
    assert all(f['parts'][0]['flame_position'][1]<f['parts'][1]['flame_position'][1] for f in data['samples'])
    for f in data['samples']:
        energy=f['energy'];assert energy['stored_j']+energy['cooling_j']==pytest.approx(energy['absorbed_j'],rel=1e-9)


def test_entire_floor_source_covers_bounds_and_shares_total_power():
    code="""import {ComponentFire} from './frontend/scripts/component-fire.mjs';
const base={body_key:'floor',material:'tile',center:[2,.9,-3],size:[3.2,.2,3.6],part:'floor.slab',area_m2:24,mass_kg:200,skin_mass_kg:10,cp:800,conductivity:1,degradation_c:650,ignition_c:null,heat_of_combustion:0,hrr_w_m2:0,fuel_fraction:0};
const fire=new ComponentFire({parts:[base]},{heat_power_w:600000,fire_source:'floor',fire_ventilation_limit_w:300000,heat_loss_rate_s:0},[99,99,99]);
for(let i=1;i<=10;i++)fire.step(.1,i/10,p=>p.center);console.log(JSON.stringify(fire.frame()));"""
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    frame=json.loads(result.stdout);patches=frame['source_patches']
    assert frame['source_kind']=='floor' and len(patches)>4
    assert sum(p['power'] for p in patches)==pytest.approx(600000)
    assert all(p['position'][1]==pytest.approx(1.02) for p in patches)
    assert sum(p['footprint'][0]*p['footprint'][1] for p in patches)==pytest.approx(3.2*3.6)
    assert min(p['position'][0]-p['footprint'][0]/2 for p in patches)==pytest.approx(.4)
    assert max(p['position'][0]+p['footprint'][0]/2 for p in patches)==pytest.approx(3.6)
    assert min(p['position'][2]-p['footprint'][1]/2 for p in patches)==pytest.approx(-4.8)
    assert max(p['position'][2]+p['footprint'][1]/2 for p in patches)==pytest.approx(-1.2)
    assert not frame['parts'][0]['burning'] and frame['energy']['fuel_j']==0
    assert frame['energy']['ignition_j']==pytest.approx(600000)
    energy=frame['energy'];assert energy['stored_j']+energy['cooling_j']==pytest.approx(energy['absorbed_j'],rel=1e-9)


def test_room_air_heats_shielded_parts_and_preserves_energy():
    code="""import {ComponentFire,blocked} from './frontend/scripts/component-fire.mjs';
const base={mass_kg:.5,skin_mass_kg:.1,cp:1500,conductivity:.05,degradation_c:100,ignition_c:null,heat_of_combustion:0,hrr_w_m2:0,fuel_fraction:0,area_m2:1,size:[.2,.4,.4],material:'unknown'};
const parts=[{...base,part:'shield',body_key:'shield',center:[0,.3,0],size:[.1,2,2]}, {...base,part:'hidden',body_key:'hidden',center:[.5,.3,0]}];
function run(power,volume){const f=new ComponentFire({parts,room_volume_m3:volume},{heat_power_w:power,fire_ventilation_limit_w:300000,heat_loss_rate_s:0},[-.5,.3,0]);for(let i=1;i<=300;i++)f.step(.1,i/10,p=>p.center);return f.frame();}
const obstacle={part:'moving',center:[0,0,0],position:[0,3,0],size:[.1,1,1]};
console.log(JSON.stringify({hot:run(30000,4),cold:run(0,4),direct:run(30000,0),moved:blocked([-1,0,0],[1,0,0],[obstacle],null)}));"""
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    data=json.loads(result.stdout)
    assert not data['moved']
    assert data['direct']['parts'][1]['temperature_c']==20
    assert data['hot']['parts'][1]['temperature_c']>40
    assert data['cold']['gas_temperature_c']==20
    for frame in data.values():
        if not isinstance(frame,dict):continue
        assert all(not p['burning'] for p in frame['parts'])
        e=frame['energy']
        assert e['stored_j']+e['cooling_j']==pytest.approx(e['absorbed_j'],rel=1e-9)
        assert e['absorbed_j']<=e['ignition_j']+e['fuel_j']+1e-6
    assert data['hot']['energy']['gas_stored_j']>0


def test_plastic_softens_before_ignition_without_inventing_burned_fuel():
    code="""import {ComponentFire} from './frontend/scripts/component-fire.mjs';
const part={part:'chair',body_key:'chair',material:'plastic',center:[0,0,0],size:[.4,.4,.4],mass_kg:.5,skin_mass_kg:.02,cp:1500,conductivity:.05,area_m2:.96,degradation_c:100,ignition_c:350,heat_of_combustion:25e6,hrr_w_m2:200000,fuel_fraction:.9};
const f=new ComponentFire({parts:[part]},{heat_power_w:30000,heat_loss_rate_s:0,fire_ventilation_limit_w:300000},[0,0,0]);
for(let i=1;i<=100;i++){f.step(.01,i/100,p=>p.center);if(f.parts[0].temperature>160)break;}
console.log(JSON.stringify({frame:f.frame(),state:f.bodyState('chair')}));"""
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    data=json.loads(result.stdout);p=data['frame']['parts'][0]
    assert 100<p['temperature_c']<350 and p['softening_fraction']>.4
    assert not p['burning'] and p['burned_fraction']==0
    assert data['state']['soften']==p['softening_fraction']


def test_hot_room_furniture_has_no_fictitious_outdoor_cooling_sink():
    code="""import {ComponentFire} from './frontend/scripts/component-fire.mjs';
const part={part:'panel',body_key:'cupboard',material:'wood',center:[0,.5,0],size:[.1,1,1],area_m2:2.4,mass_kg:2,skin_mass_kg:.5,cp:1600,conductivity:.12,degradation_c:250,ignition_c:320,heat_of_combustion:16e6,hrr_w_m2:120000,fuel_fraction:.85};
function run(boundary){const f=new ComponentFire({room_volume_m3:20,parts:[{...part,ambient_boundary:boundary}]},{heat_power_w:0,heat_loss_rate_s:.5,fire_ventilation_limit_w:300000},[0,0,0]);f.parts[0].temperature=200;f.parts[0].core=200;f.gasTemperature=200;f.step(1,1,p=>p.center);return {temperature:f.parts[0].temperature,core:f.parts[0].core,energy:f.frame().energy,events:f.events};}
console.log(JSON.stringify({interior:run(false),boundary:run(true)}));"""
    result=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,text=True,capture_output=True,timeout=30)
    assert result.returncode==0,result.stderr
    data=json.loads(result.stdout)
    assert data['interior']['temperature']>195
    # The inner face cannot radiate straight through a wall. Exterior heat loss
    # first affects the bulk, while the inner face follows conduction and room air.
    assert data['boundary']['temperature']>190
    assert data['boundary']['core']<data['interior']['core']
    initial_heat=(2*1600+20*1.2*1005)*180
    for state in data.values():
        assert state['energy']['stored_j']+state['energy']['cooling_j']==pytest.approx(initial_heat,rel=1e-9)
    assert data['interior']['events']==data['boundary']['events']==[]

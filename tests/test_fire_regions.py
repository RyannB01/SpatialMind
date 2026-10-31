"""Spatial wood heating and actual Three.js appearance, without invented ignition."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT=Path(__file__).resolve().parents[1]


def node(code):
    r=subprocess.run([shutil.which('node'),'--input-type=module','-e',code],cwd=ROOT,text=True,capture_output=True,timeout=40)
    assert r.returncode==0,r.stderr
    return json.loads(r.stdout)


def test_tall_wood_heats_and_ignites_locally_without_duplicating_mass_area_or_energy():
    d=node("""import {ComponentFire} from './frontend/scripts/component-fire.mjs';
const p={part:'panel',body_key:'cabinet',material:'wood',center:[0,.9,0],size:[.1,1.8,.8],vertical_zones:6,area_m2:3.4,mass_kg:6,skin_mass_kg:1,cp:1600,conductivity:.12,degradation_c:250,ignition_c:320,heat_of_combustion:16e6,hrr_w_m2:120000,fuel_fraction:.85};
const fire=new ComponentFire({parts:[p]},{heat_power_w:30000,heat_loss_rate_s:0,fire_ventilation_limit_w:300000},[0,.02,0]);
const totals={mass:fire.parts.reduce((s,p)=>s+p.mass_kg,0),area:fire.parts.reduce((s,p)=>s+p.area_m2,0),fuel:fire.parts.reduce((s,p)=>s+p.fuel,0)};
let first;
for(let i=1;i<=500;i++){fire.step(.1,i/10,p=>p.center);if(!first && fire.events.length)first=fire.frame();}
console.log(JSON.stringify({totals,first,last:fire.frame(),events:fire.events}));""")
    assert d['totals']==pytest.approx({'mass':6,'area':3.4,'fuel':5.1})
    zones=d['first']['parts'][0]['zones']
    assert zones[0]['burning'] and not zones[-1]['burning']
    assert zones[0]['temperature_c']>zones[-1]['temperature_c']
    assert d['events'][0]['zone']==0
    e=d['last']['energy']
    assert e['stored_j']+e['cooling_j']==pytest.approx(e['absorbed_j'],rel=1e-9)
    assert e['absorbed_j']<=e['ignition_j']+e['fuel_j']+1e-6
    assert e['fuel_j']<=5.1*16e6+1e-6


def test_unheated_regions_do_not_ignite_or_scorch():
    d=node("""import {ComponentFire} from './frontend/scripts/component-fire.mjs';
const p={part:'panel',body_key:'cabinet',material:'wood',center:[0,.9,0],size:[.1,1.8,.8],vertical_zones:6,area_m2:3.4,mass_kg:6,skin_mass_kg:1,cp:1600,conductivity:.12,degradation_c:250,ignition_c:320,heat_of_combustion:16e6,hrr_w_m2:120000,fuel_fraction:.85};
const f=new ComponentFire({parts:[p]},{heat_power_w:0,heat_loss_rate_s:0,fire_ventilation_limit_w:300000},[0,0,0]);
for(let i=1;i<=100;i++)f.step(.1,i/10,p=>p.center);
console.log(JSON.stringify({frame:f.frame(),events:f.events}));""")
    assert d['events']==[]
    assert all(z['temperature_c']==pytest.approx(20,abs=1e-9) and not z['burning'] and z['char_fraction']==z['scorch_fraction']==0 for z in d['frame']['parts'][0]['zones'])


def test_three_mesh_shows_dark_lower_region_and_restores_neutral_display():
    d=node("""import * as THREE from './frontend/node_modules/three/build/three.module.js';
import {paintFireSurface,restoreFireSurface} from './frontend/lib/fire-appearance.ts';
const geometry=new THREE.BoxGeometry(.1,1.8,.8,1,8,1);geometry.translate(0,.9,0);
const mesh=new THREE.Mesh(geometry,new THREE.MeshStandardMaterial({color:'#777777'}));
const gray=mesh.material.color.r;
paintFireSurface(mesh,{material:'wood',temperature_c:600,burned_fraction:.1,zones:[{rest_center:[0,.15,0],rest_size:[.1,.3,.8],temperature_c:600,char_fraction:.95},{rest_center:[0,1.65,0],rest_size:[.1,.3,.8],temperature_c:80,char_fraction:0}]},1,false);
const position=geometry.getAttribute('position'),color=geometry.getAttribute('color');
let bottom=[],top=[];for(let i=0;i<position.count;i++){if(position.getY(i)<.3)bottom.push(color.getX(i));if(position.getY(i)>1.5)top.push(color.getX(i));}
const avg=a=>a.reduce((s,x)=>s+x,0)/a.length;
const result={bottom:avg(bottom),top:avg(top),gray,painted:mesh.material.vertexColors};restoreFireSurface(mesh);
console.log(JSON.stringify({...result,restoredVertexColors:mesh.material.vertexColors,restoredColor:mesh.material.color.r,hasColor:!!geometry.getAttribute('color')}));""")
    assert d['painted'] and d['bottom']<d['top']*.35
    assert not d['restoredVertexColors'] and not d['hasColor']
    assert d['restoredColor']==pytest.approx(d['gray'])

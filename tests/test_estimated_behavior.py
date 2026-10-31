"""Estimated identity drives actual scenarios without replacing observations."""
import copy
import hashlib
import json

import numpy as np
import pytest

from backend.app.auto_structure import save_structure
from backend.app.estimated_behavior import estimated_behavior
from backend.app.fire_materials import object_material_assignments
from backend.app.object_dynamics import prepare_scene,run_objects
from backend.app.object_identity import present_layout
from backend.app.workflow import SimulationRequest


def spec(label,x,material='unknown',detected=False):
    size=[.4,.5,.3] if label=='suitcase' else [.2,.08,.3]
    result={'label':label,'key':label+'_'+str(x),'bounds':[[x,0,0],[x+size[0],size[1],size[2]]],
            'material':material,'dynamic':False,
            'recognition':{'status':'tentative','category':label,'display_label':'Likely '+label,
                           'score':.6,'basis':'Multi-view estimate','alternatives':[]}}
    if detected:result['detected_identity']={'label':label,'views':['a','b','c']}
    return result


def scene(tmp_path):
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},'scale_source':'assumed 1.55 m camera height'}
    save_structure(tmp_path,'capture',frame,[spec('book',-1),spec('suitcase',0),
                                           spec('book',1,'metal'),spec('laptop',-.5,'metal',True)],lambda *a:None)


def test_estimate_only_selected_category_and_never_known_identity():
    e={'key':'anything','label':'Likely book','observed_bounds':[[0,0,0],[.2,.08,.3]],
       'recognition':{'status':'tentative','category':'book','score':.6,'alternatives':[{'label':'tv','score':.99}]}}
    original=copy.deepcopy(e)
    assert estimated_behavior(e)['category']=='book'
    assert estimated_behavior(e)['material_prior']=='paper'
    assert e==original
    for status in ('detected','supported','confirmed','unclassified'):
        e['recognition']['status']=status
        assert estimated_behavior(e) is None
    e['recognition']['status']='tentative';e['detected_identity']={'label':'bed'}
    e['evidence']={'detected_identity':e.pop('detected_identity'),'label':'bed'}
    assert estimated_behavior(e) is None
    e['evidence']={};e['recognition']['category']='unsupported category'
    assert estimated_behavior(e) is None
    e['recognition'].update(category='book',score=.1)
    assert estimated_behavior(e) is None


def test_runtime_profiles_preserve_saved_identity_geometry_and_observed_materials(tmp_path):
    scene(tmp_path)
    files=['room-layout.json','mesh.ply','model.glb','materials/faces.npz']
    before={p:hashlib.sha256((tmp_path/p).read_bytes()).hexdigest() for p in files}
    params=SimulationRequest(solver='rigid-objects',hazard='fire',fire_mode='material-fire').model_dump()
    snapshot=prepare_scene(tmp_path,params);bodies={b['key']:b for b in snapshot['bodies']}
    assert bodies['book_-1']['dynamic'] and bodies['suitcase_0']['dynamic']
    assert bodies['book_-1']['mass_kg']==.5
    assert bodies['book_1']['displaced_volume_m3']<bodies['book_-1']['displaced_volume_m3']
    # Deliberately misleading tentative record on an established detection is ignored.
    assert not bodies['laptop_-0.5']['dynamic'] and not bodies['laptop_-0.5'].get('estimated_behavior')
    assignments={o['key']:o for o in object_material_assignments(tmp_path)['objects']}
    assert assignments['book_-1']['parts'][0]['material']=='unknown'
    assert assignments['book_-1']['parts'][0]['simulation_material']=='paper'
    assert assignments['book_1']['parts'][0]['simulation_material']=='metal'
    fire={p['part']:p for p in snapshot['fire']['parts']}
    assert fire['book_-1.body']['fuel_fraction']>0
    assert fire['suitcase_0.body']['material']=='plastic'
    assert fire['book_1.body']['ignition_c'] is None and fire['book_1.body']['fuel_fraction']==0
    layout=json.loads((tmp_path/'room-layout.json').read_text())
    shown=present_layout(layout)
    assert next(e for e in shown['entities'] if e['key']=='book_-1')['identity']['group']=='estimated'
    assert before=={p:hashlib.sha256((tmp_path/p).read_bytes()).hexdigest() for p in files}
    params['object_overrides']={'book_-1':{'mass_kg':.8}}
    assert next(b for b in prepare_scene(tmp_path,params)['bodies'] if b['key']=='book_-1')['mass_kg']==.8


@pytest.mark.parametrize('scenario',['earthquake','flood','paper-fire','plastic-fire'])
def test_estimated_objects_participate_in_actual_disaster_engine(tmp_path,scenario):
    hazard='fire' if scenario.endswith('-fire') else scenario
    scene(tmp_path)
    source=[-.9,.04,.15] if scenario=='paper-fire' else [.2,.25,.15]
    params=SimulationRequest(solver='rigid-objects',hazard=hazard,duration_s=30 if hazard=='fire' else 12,steps=24,
        acceleration_g=1,wall_failure=False,wall_cracking=False,enable_breakage=False,
        water_level_m=1,fire_mode='material-fire',fire_source='point',source_position=source,heat_power_w=30000).model_dump()
    out=tmp_path/'simulation';snapshot=prepare_scene(tmp_path,params)
    run_objects(tmp_path,out,params,lambda *a:None,snapshot=snapshot)
    preview=json.loads((out/'preview.json').read_text())
    poses=[next(p for p in f['objects'] if p['key']=='suitcase_0') for f in preview['frames']]
    assert all(np.isfinite(p['position']).all() for p in poses)
    if hazard=='earthquake':assert max(p['displacement_m'] for p in poses)>.01
    elif hazard=='flood':assert max(p['position'][1] for p in poses)>.55
    else:
        parts={p['part']:p for p in preview['frames'][-1]['fire']['parts']}
        if scenario=='paper-fire':assert parts['book_-1.body']['burned_fraction']>0
        else:assert parts['suitcase_0.body']['softening_fraction']>0
        assert parts['book_1.body']['burned_fraction']==0

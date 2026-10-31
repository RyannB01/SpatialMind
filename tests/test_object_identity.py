import copy
import json

from backend.app.object_identity import identity_fields, present_layout
from backend.app.auto_structure import save_structure


def detected_bed():
    return {'id':6,'key':'bed_1','label':'Likely seating / daybed 1','physics':{'mass_kg':55},
            'recognition':{'status':'tentative','category':'seating','display_label':'Likely seating / daybed',
                           'alternatives':[],'basis':'Bed and couch remain possible'},
            'evidence':{'label':'bed','estimation_origin':'strong-views','confidence':.78,
                        'views':['a','b','c'],'bounds':[[0,0,0],[1,1,2]]}}


def test_original_detection_is_excluded_from_estimation():
    entity=detected_bed();original=copy.deepcopy(entity)
    result=present_layout({'entities':[entity]})['entities'][0]
    assert result['label']=='Bed 1' and result['identity']['group']=='detected'
    assert not result['identity']['classification_supported'] and not result['identity']['human_confirmed']
    assert result['detection']['label']=='bed' and result['estimation'] is None
    assert result['recognition']['category']=='bed' and result['recognition']['alternatives']==[]
    result['detection']['label']='chair'
    assert entity['evidence']['label']=='bed'
    assert entity==original


def test_weak_or_geometry_name_is_never_promoted_to_detected():
    for origin in ('weak-views','geometry','cloud-support'):
        entity=detected_bed();entity['evidence']['estimation_origin']=origin
        result=identity_fields(entity)
        assert result['identity']['group']=='estimated' and result['detection'] is None
        assert result['estimation']['category']=='seating'


def test_supported_and_human_confirmation_remain_distinct():
    entity=detected_bed();entity['label']='Television 1';entity['recognition']['status']='confirmed'
    result=identity_fields(entity)
    assert result['identity']['group']=='confirmed' and result['identity']['primary_label']=='Television 1'
    entity['recognition']['status']='supported'
    result=identity_fields(entity)
    assert result['identity']['group']=='detected' and not result['identity']['human_confirmed']


def test_future_generated_layout_persists_separate_fields(tmp_path):
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},'scale_source':'assumed 1.55 m camera height'}
    spec=detected_bed()['evidence'];spec.update(material='fabric',display_label='Likely seating / daybed',
                                             recognition=detected_bed()['recognition'],dynamic=False,
                                             detected_identity={'label':'bed','views':['a','b','c'],'confidence':.78})
    save_structure(tmp_path,'a-new-capture',frame,[spec],lambda *a:None)
    layout=json.loads((tmp_path/'room-layout.json').read_text())
    body=next(e for e in layout['entities'] if e['key']=='bed_1')
    assert body['label']=='Bed 1' and body['detection']['label']=='bed'
    assert body['estimation'] is None and body['materials']==['fabric','unknown']
    assert body['physics']['mass_kg']==0 and body['identity']['group']=='detected'

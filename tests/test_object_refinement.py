import copy
import json
import numpy as np
import pytest
import trimesh

from backend.app.object_refinement import refine_box, recognition, weak_specs, geometry_proposals, complete_panels, refine_objects
from backend.app.auto_structure import save_structure, protected_baseline
from backend.app.object_dynamics import prepare_scene
from backend.app.workflow import SimulationRequest


def evidence(points,names,counts=None,weights=None,views=None):
    shape=(len(points),len(names))
    return {'points':np.asarray(points),'names':names,'counts':np.zeros(shape,np.uint8) if counts is None else counts,
            'weights':np.zeros(shape,np.float32) if weights is None else weights,
            'views':np.zeros(shape,np.uint32) if views is None else views,'camera_names':['a','b','c']}


def test_rotation_refinement_recovers_a_diagonal_footprint_without_losing_points():
    rng=np.random.default_rng(8);x=rng.uniform(-1,1,1600);z=rng.uniform(-.4,.4,1600)
    yaw=np.radians(30);rotation=np.array([[np.cos(yaw),-np.sin(yaw)],[np.sin(yaw),np.cos(yaw)]])
    horizontal=np.column_stack([x,z])@rotation.T
    p=np.column_stack([horizontal[:,0],rng.uniform(.3,.7,1600),horizontal[:,1]])
    bounds=[p.min(0).tolist(),p.max(0).tolist()]
    fitted,report=refine_box(p,bounds)
    assert 'oriented_fit' in fitted
    assert abs(report['yaw_deg'])==pytest.approx(30,abs=3)
    assert report['footprint_after_m2']<report['footprint_before_m2']*.65
    assert np.prod(np.asarray(fitted['oriented_fit']['size'])[[0,2]])==pytest.approx(1.6,abs=.25)


def test_ambiguous_seating_keeps_alternatives_and_tentative_status():
    p=np.random.default_rng(1).uniform([-.4,0,-1],[.4,.9,1],(100,3))
    counts=np.full((100,2),3,np.uint8);weights=np.column_stack([np.full(100,2.1),np.full(100,1.8)])
    views=np.full((100,2),7,np.uint32)
    ev=evidence(p,['bed','couch'],counts,weights,views)
    spec={'label':'bed','bounds':[[-.4,0,-1],[.4,.9,1]],'material':'fabric','confidence':.7,
          'views':['a','b','c'],'template':{'back_axis':0}}
    result=recognition(spec,ev,np.arange(100),{'width_m':4,'length_m':6})
    assert result['status']=='tentative' and result['category']=='seating'
    assert {'bed','couch'}.issubset({c['label'] for c in result['alternatives']})
    assert 'not probability' in result['score_kind']


def test_single_view_weak_detection_cannot_create_an_object():
    p=np.random.default_rng(2).uniform([0,0,0],[.4,.8,.4],(200,3))
    ev=evidence(p,['chair'],np.ones((200,1),np.uint8),np.full((200,1),.35),np.ones((200,1),np.uint32))
    frame={'dimensions':{'width_m':4,'length_m':6,'height_m':3}}
    assert weak_specs(ev,frame,[])==[]
    ev['counts'][:]=2;ev['views'][:]=3;ev['weights'][:]=.7
    result=weak_specs(ev,frame,[])
    assert len(result)==1 and not result[0]['dynamic'] and result[0]['material']=='unknown'


def test_geometry_estimate_never_becomes_supported_identity_or_fuel(tmp_path):
    bounds=[[1.2,0,-.7],[1.5,1.8,.7]]
    spec={'label':'storage unit','bounds':bounds,'material':'unknown','views':[], 'confidence':None,'dynamic':False}
    ev=evidence(np.array([[1.3,.5,0]]),[])
    rec=recognition(spec,ev,np.array([0]),{'width_m':4,'length_m':6})
    assert rec['status']=='tentative'
    assert {'storage unit','upright panel'}.issubset({c['label'] for c in rec['alternatives']})
    spec['recognition']=rec;spec['display_label']=rec['display_label']
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},'scale_source':'assumed 1.55 m camera height'}
    saved=save_structure(tmp_path,'capture',frame,[spec],lambda *a:None)
    obj=next(e for e in saved['room_layout']['entities'] if e['key'].startswith('storage_unit'))
    assert obj['recognition']==rec and not obj['movable']
    scene=prepare_scene(tmp_path,SimulationRequest(solver='rigid-objects',hazard='fire',fire_mode='material-fire').model_dump())
    assert all(p['fuel_fraction']==0 for p in scene['fire']['parts'])


def test_oriented_geometry_uses_the_fit_rotation_convention(tmp_path):
    yaw=-.4;c=np.array([0.,.5,0.]);size=np.array([1.8,1.,.6])
    ref=trimesh.creation.box(size);ref.apply_transform(trimesh.transformations.rotation_matrix(yaw,[0,1,0]));ref.apply_translation(c)
    spec={'label':'tv','material':'unknown','bounds':ref.bounds.tolist(),
          'oriented_fit':{'center':c.tolist(),'size':size.tolist(),'yaw_radians':yaw},'dynamic':False}
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},'scale_source':'assumed 1.55 m camera height'}
    saved=save_structure(tmp_path,'capture',frame,[spec],lambda *a:None)
    obj=next(e for e in saved['room_layout']['entities'] if e['key'].startswith('tv'))
    np.testing.assert_allclose(obj['observed_bounds'],ref.bounds,atol=1e-6)


def test_geometry_proposal_uses_nearby_display_as_context_not_as_its_identity():
    points=np.array([[1.5,.8,0.] for _ in range(50)])
    ev=evidence(points,['tv'],np.full((50,1),3,np.uint8),np.full((50,1),2.9),np.full((50,1),7,np.uint32))
    spec={'label':'storage unit','bounds':[[1.4,0,-.8],[1.7,1.8,.8]],'material':'unknown',
          'confidence':None,'views':[],'estimation_origin':'geometry','context_labels':['tv']}
    result=recognition(spec,ev,np.arange(50),{'width_m':4,'length_m':6})
    assert result['status']=='tentative' and result['category']=='media/storage unit'
    assert 'tv' not in [candidate['label'] for candidate in result['alternatives']]


def test_disconnected_horizontal_surfaces_are_not_bridged_into_one_shelf():
    x,z=np.meshgrid(np.linspace(-.3,.3,30),np.linspace(-.3,.3,30))
    a=np.column_stack([x.ravel()-1.5,np.full(x.size,.6),z.ravel()])
    b=a.copy();b[:,0]+=3
    frame={'dimensions':{'width_m':6.,'length_m':6.,'height_m':2.8}}
    result=geometry_proposals(evidence(np.concatenate([a,b]),[]),frame,[])
    assert len(result)==2
    assert all(np.diff(np.asarray(r['bounds']),axis=0)[0,0]<.7 for r in result)


def test_tiny_bed_mask_fragment_never_creates_a_complete_bed():
    p=np.random.default_rng(5).uniform([0,.4,0],[.18,.46,.24],(100,3))
    ev=evidence(p,['bed'],np.full((100,1),2,np.uint8),np.full((100,1),.7),np.full((100,1),3,np.uint32))
    assert weak_specs(ev,{'dimensions':{'width_m':4,'length_m':6,'height_m':3}},[])==[]


def test_existing_bed_detection_is_skipped_even_when_seating_shapes_are_ambiguous():
    p=np.random.default_rng(6).uniform([-.4,0,-1],[.4,.9,1],(100,3))
    ev=evidence(p,['bed'],np.full((100,1),3,np.uint8),np.full((100,1),2.25),np.full((100,1),7,np.uint32))
    spec={'label':'bed','bounds':[[-.4,0,-1],[.4,.9,1]],'material':'fabric','confidence':.78,
          'views':['a','b','c'],'template':{'back_axis':2},'estimation_origin':'strong-views'}
    result=recognition(spec,ev,np.arange(100),{'width_m':4,'length_m':6})
    assert result['status']=='detected' and result['category']=='bed' and result['alternatives']==[]


def test_estimation_and_geometry_refinement_never_run_for_existing_labels(monkeypatch,tmp_path):
    import backend.app.object_refinement as refinement
    spec={'label':'bed','bounds':[[-.4,0,-1],[.4,.9,1]],'material':'fabric','confidence':.78,
          'views':['a','b','c'],'estimation_origin':'strong-views','dynamic':True,
          'detected_identity':{'label':'bed','confidence':.78,'views':['a','b','c']}}
    original=copy.deepcopy(spec)
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8}}
    points=np.random.default_rng(17).uniform([-.4,.1,-.8],[.4,.8,.8],(100,3))
    monkeypatch.setattr(refinement,'point_evidence',lambda *a,**kw:evidence(points,[]))
    monkeypatch.setattr(refinement,'weak_specs',lambda *a:[])
    monkeypatch.setattr(refinement,'geometry_proposals',lambda *a:[])
    def forbidden(*a,**kw):raise AssertionError('Existing label was passed to an estimation or geometry-fitting algorithm')
    monkeypatch.setattr(refinement,'shape_hypotheses',forbidden)
    monkeypatch.setattr(refinement,'refine_box',forbidden)
    result,report=refine_objects([spec],points,[],np.eye(4),frame,tmp_path,[])
    assert result[0]['recognition']['category']=='bed' and result[0]['recognition']['alternatives']==[]
    assert report['detected']==1 and report['tentative']==0 and report['protected']==1
    assert all(result[0][k]==v for k,v in original.items()) and spec==original


def test_estimated_storage_does_not_cover_an_observed_display():
    cabinet={'label':'storage unit','axis':0,'bounds':[[0,0,0],[3,3,3]]}
    display={'label':'tv','bounds':[[1.4,1,1],[1.7,2,2]]}
    pieces=complete_panels(cabinet,[display])
    assert pieces
    # A sightline through the known display must pass through the whole depth,
    # rather than being blocked by an invented front panel.
    assert not any(a[1]<1.5<b[1] and a[2]<1.5<b[2] for a,b in pieces)


def protected_tv():
    return {'label':'tv','key':'tv_2','display_index':2,'source_instance_id':7,
            'bounds':[[-.6,.5,-.08],[.6,1.2,.08]],'material':'metal','dynamic':True,
            'confidence':.9,'views':['a','b','c'],'display_label':'Tv',
            'physics':{'dynamic':True,'mass_kg':10,'mounting':'confirmed floor stand'},
            'recognition':{'status':'supported','category':'tv','display_label':'Tv',
                           'alternatives':[],'basis':'Prior strong multi-view observation'}}


@pytest.mark.parametrize('confirmation',['supported','confirmed','explicit'])
def test_estimates_cannot_relabel_a_supported_or_confirmed_object(confirmation):
    spec=protected_tv()
    if confirmation=='explicit':spec['confirmed']=True;spec.pop('recognition')
    else:spec['recognition']['status']=confirmation
    points=np.random.default_rng(12).uniform([-.5,.6,-.06],[.5,1.1,.06],(100,3))
    ev=evidence(points,['laptop'],np.full((100,1),3,np.uint8),np.full((100,1),2.99),np.full((100,1),7,np.uint32))
    original=copy.deepcopy(spec)
    rec=recognition(spec,ev,np.arange(100),{'width_m':4,'length_m':6})
    assert rec['category']=='tv' and rec['display_label']=='Tv'
    assert spec==original


def test_tiny_weak_mask_inside_protected_body_is_rejected_but_contact_is_allowed():
    # The size ratio used to bypass the old duplicate test.
    points=np.random.default_rng(13).uniform([-.05,.6,-.04],[.05,.85,.04],(200,3))
    ev=evidence(points,['bottle'],np.full((200,1),3,np.uint8),np.full((200,1),1.2),np.full((200,1),7,np.uint32))
    frame={'dimensions':{'width_m':4,'length_m':6,'height_m':3}}
    assert weak_specs(ev,frame,[protected_tv()])==[]
    ev['points'][:,1]+=.6
    assert len(weak_specs(ev,frame,[protected_tv()]))==1


def test_rebuild_preserves_protected_fields_and_stable_geometry(monkeypatch,tmp_path):
    import backend.app.object_refinement as refinement
    spec=protected_tv();original=copy.deepcopy(spec)
    frame={'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},'scale_source':'assumed 1.55 m camera height'}
    p=np.random.default_rng(14).uniform([-.5,.6,-.06],[.5,1.1,.06],(100,3))
    ev=evidence(p,['laptop'],np.full((100,1),3,np.uint8),np.full((100,1),2.9),np.full((100,1),7,np.uint32))
    monkeypatch.setattr(refinement,'point_evidence',lambda *a,**kw:ev)
    monkeypatch.setattr(refinement,'geometry_proposals',lambda *a:[])
    competing={'label':'laptop','source_instance_id':7,'bounds':spec['bounds'],'material':'plastic','confidence':.99}
    result,report=refine_objects([competing],p,[],np.eye(4),frame,tmp_path,[],protected_specs=[spec])
    assert len(result)==1 and report['protected']==1
    assert all(result[0][k]==v for k,v in original.items())
    assert competing['material']=='plastic' and spec==original
    saved=save_structure(tmp_path/'saved','capture',frame,result,lambda *a:None)
    entity=next(e for e in saved['room_layout']['entities'] if e['key']=='tv_2')
    assert entity['label']=='Tv 2' and entity['physics']==original['physics']
    assert entity['materials']==['metal'] and entity['protection']['locked']
    np.testing.assert_allclose(entity['observed_bounds'],spec['bounds'])


def test_protected_baseline_rejects_changed_source_or_scale(tmp_path):
    frame={'transform':np.eye(4).tolist(),'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},
           'meters_per_source_unit':1.,'scale_source':'assumed 1.55 m camera height'}
    spec=protected_tv()
    save_structure(tmp_path,'capture',frame,[spec],lambda *a:None)
    (tmp_path/'automatic-structure.json').write_text(json.dumps({'source_model':'capture','source_mesh_sha256':'original',
                                                               'fitting':frame,'object_evidence':[spec]}))
    _,protected=protected_baseline(tmp_path,tmp_path/'capture','original',{})
    assert len(protected)==1 and protected[0]['physics']==spec['physics']
    with pytest.raises(ValueError,match='different source geometry'):
        protected_baseline(tmp_path,tmp_path/'capture','changed',{})
    with pytest.raises(ValueError,match='Scale changed'):
        protected_baseline(tmp_path,tmp_path/'capture','original',{'meters_per_unit':2.})


def test_legacy_candidate_bounds_cannot_rebuild_or_enlarge_saved_protected_parts(tmp_path):
    frame={'transform':np.eye(4).tolist(),'dimensions':{'width_m':4.,'length_m':6.,'height_m':2.8},
           'meters_per_source_unit':1.,'scale_source':'assumed 1.55 m camera height'}
    spec=protected_tv();spec['bounds'][1][0]=2.1  # Old template clipped this at the wall.
    old=tmp_path/'old';new=tmp_path/'new'
    save_structure(old,'capture',frame,[spec],lambda *a:None)
    (old/'automatic-structure.json').write_text(json.dumps({'source_model':'capture','source_mesh_sha256':'original',
                                                          'fitting':frame,'object_evidence':[spec]}))
    _,protected=protected_baseline(old,tmp_path/'capture','original',{})
    # Even if the template generator changes, use immutable saved object parts.
    protected[0]['template']={'back_axis':0};protected[0]['protection']={'locked':True}
    save_structure(new,'capture',frame,protected,lambda *a:None)
    before=trimesh.load(old/'model.glb',force='scene',process=False)
    after=trimesh.load(new/'model.glb',force='scene',process=False)
    for name in ('tv_2.body',):
        a=before.geometry[before.graph[name][1]];b=after.geometry[after.graph[name][1]]
        np.testing.assert_array_equal(a.vertices,b.vertices)
        np.testing.assert_array_equal(a.faces,b.faces)


def test_weak_categories_abstain_when_evidence_is_low_or_conflicts():
    p=np.random.default_rng(15).uniform([0,0,0],[.1,.1,.1],(100,3))
    spec={'label':'unclassified assembly','bounds':[[0,0,0],[.1,.1,.1]],'estimation_origin':'weak-views'}
    ev=evidence(p,['bottle','cup'],np.full((100,2),3,np.uint8),np.full((100,2),1.5),np.full((100,2),7,np.uint32))
    assert recognition(spec,ev,np.arange(100),{'width_m':4,'length_m':6})['status']=='unclassified'
    ev['names']=['bottle'];ev.update(counts=ev['counts'][:,:1],views=ev['views'][:,:1],weights=np.full((100,1),.8))
    assert recognition(spec,ev,np.arange(100),{'width_m':4,'length_m':6})['status']=='unclassified'


def test_observed_context_path_does_not_invent_broad_storage_panels(monkeypatch,tmp_path):
    import backend.app.object_refinement as refinement
    p=np.random.default_rng(22).uniform([0,.3,0],[.2,1,.2],(100,3))
    monkeypatch.setattr(refinement,'point_evidence',lambda *a,**kw:evidence(p,[]))
    monkeypatch.setattr(refinement,'weak_specs',lambda *a:[])
    def forbidden(*a):raise AssertionError('Observed context must not be replaced by a completed rectangular panel')
    monkeypatch.setattr(refinement,'geometry_proposals',forbidden)
    _,report=refine_objects([],p,[],np.eye(4),{'dimensions':{'width_m':4,'length_m':6,'height_m':3}},tmp_path,[],retain_observations=True)
    assert report['added_from_geometry']==0

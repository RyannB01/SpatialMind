import copy

import numpy as np
import trimesh

from backend.app.instance_geometry import group_instances,fit_instance,reconcile_geometry,geometry_check,observed_residuals
from backend.app.auto_structure import save_structure


def bed_points(z=0):
    x,q=np.meshgrid(np.linspace(-.9,.9,55),np.linspace(-.45,.45,32))
    top=np.column_stack([x.ravel(),np.full(x.size,.5),q.ravel()+z])
    x,y=np.meshgrid(np.linspace(-.9,.9,50),np.linspace(.3,.5,12))
    side=np.column_stack([x.ravel(),y.ravel(),np.full(x.size,z+.45)])
    return np.vstack([top,side])


def test_same_view_instances_cannot_merge_through_a_broad_mask():
    nodes=[]
    for view in ('a','b','c'):
        for start in (0,200):nodes.append({'label':'bed','view':view,'ids':np.arange(start,start+200)})
    nodes.append({'label':'bed','view':'d','ids':np.arange(400)})
    groups=group_instances(nodes)
    assert len(groups)==2
    for g in groups:assert len({nodes[i]['view'] for i in g})==len(g)


def test_instance_surface_fit_preserves_full_bed_footprint():
    tr={'label':'bed','points':bed_points(),'views':['a','b','c']}
    fit=fit_instance(tr)
    assert fit['geometry_validation']['valid']
    assert max(fit['geometry_validation']['footprint_size_m'])>1.7
    assert min(fit['geometry_validation']['footprint_size_m'])>.8
    assert abs(fit['template']['surface_y']-.5)<.04


def test_thin_headboard_fragment_is_not_a_valid_bed_body():
    x,y=np.meshgrid(np.linspace(-.3,.3,30),np.linspace(.4,.8,30))
    p=np.column_stack([x.ravel(),y.ravel(),np.zeros(x.size)])
    assert not fit_instance({'label':'bed','points':p,'views':['a','b','c']})['geometry_validation']['valid']


def test_geometry_matching_keeps_two_beds_and_their_original_identities():
    specs=[{'label':'bed','source_instance_id':1,'bounds':[[-.2,.4,-1],[.2,.6,-.9]],'material':'fabric'},
           {'label':'bed','source_instance_id':2,'bounds':[[-.2,.4,.9],[.2,.6,1]],'material':'unknown'}]
    before=copy.deepcopy(specs)
    tracks=[{'label':'bed','points':bed_points(1),'views':['a','b','c'],'support_points':2360},
            {'label':'bed','points':bed_points(-1),'views':['a','b','c'],'support_points':2360}]
    result=reconcile_geometry(specs,tracks)
    assert specs==before
    for original,new in zip(specs,result):
        assert original['label']==new['label'] and original['source_instance_id']==new['source_instance_id'] and original['material']==new['material']
        assert new['geometry_validation']['valid']
    assert np.mean(result[0]['bounds'],axis=0)[2]<0<np.mean(result[1]['bounds'],axis=0)[2]


def test_unclassified_observed_mesh_is_not_replaced_with_its_bounding_box(tmp_path):
    mesh=trimesh.creation.icosphere(subdivisions=1,radius=.25);mesh.apply_translation([0,.7,0])
    frame={'dimensions':{'width_m':4.,'length_m':5.,'height_m':2.8},'transform':np.eye(4).tolist(),'scale_source':'assumed camera height'}
    specs=observed_residuals(mesh,frame,[])
    assert specs and 'observed_mesh' in specs[0] and not specs[0].get('components')
    result=save_structure(tmp_path,'synthetic',frame,specs,lambda *a:None)
    entity=next(e for e in result['room_layout']['entities'] if e['key'].startswith('unclassified'))
    assert not entity['movable'] and entity['parts'][0].endswith('.observed')
    scene=trimesh.load(tmp_path/'model.glb',force='scene',process=False)
    observed=scene.geometry[scene.graph[entity['parts'][0]][1]]
    assert len(observed.faces)>=len(mesh.faces)*2


def test_geometry_gate_rejects_a_labelled_bed_fragment():
    layout={'generator':'automatic-structure-v3','entities':[{'key':'bed_1','label':'Bed 1',
             'observed_bounds':[[0,0,0],[.5,.5,.1]],'detection':{'label':'bed'},'evidence':{}}]}
    assert not geometry_check(layout)['passed']
    layout['entities'][0]['observed_bounds']=[[0,0,0],[1,.5,1.9]]
    assert geometry_check(layout)['passed']


def test_observed_context_is_visual_only_and_does_not_create_simulation_bodies(tmp_path):
    from backend.app.object_dynamics import prepare_scene
    from backend.app.workflow import SimulationRequest
    frame={'dimensions':{'width_m':4.,'length_m':5.,'height_m':2.8},'scale_source':'assumed camera height'}
    points=np.random.default_rng(4).uniform([-1,.1,-1],[1,1.8,1],(300,3))
    result=save_structure(tmp_path,'synthetic',frame,[],lambda *a:None,observed_context=points)
    assert result['room_layout']['observation_layer'] and len(result['room_layout']['entities'])==5
    scene=prepare_scene(tmp_path,SimulationRequest(solver='rigid-objects',hazard='fire',fire_mode='material-fire').model_dump())
    assert len(scene['bodies'])==5 and len(scene['fire']['parts'])==5


def test_rendered_mattress_top_matches_the_observed_surface_height(tmp_path):
    fit=fit_instance({'label':'bed','points':bed_points(),'views':['a','b','c']})
    spec={'label':'bed','material':'fabric','estimation_origin':'strong-views',**fit}
    frame={'dimensions':{'width_m':4.,'length_m':5.,'height_m':2.8},'scale_source':'assumed camera height'}
    save_structure(tmp_path,'synthetic',frame,[spec],lambda *a:None)
    scene=trimesh.load(tmp_path/'model.glb',force='scene',process=False)
    top=scene.geometry[scene.graph['bed_1.surface'][1]].bounds[1,1]
    assert abs(top-fit['template']['surface_y'])<1e-6

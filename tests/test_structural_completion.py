import copy
import json

import numpy as np
import trimesh

from backend.app.structural_completion import fit_structure,residual_points,part_bounds
from backend.app.auto_structure import save_structure
from backend.app.object_refinement import recognition


FRAME={'dimensions':{'width_m':6.,'length_m':6.,'height_m':3.},'scale_source':'assumed camera height'}


def surface(axis,value,a,b,step=.025):
    other=[i for i in range(3) if i!=axis]
    u,v=np.meshgrid(np.arange(a[0],b[0]+step/2,step),np.arange(a[1],b[1]+step/2,step))
    p=np.zeros((u.size,3));p[:,axis]=value;p[:,other[0]]=u.ravel();p[:,other[1]]=v.ravel()
    return p


def cabinet():
    return np.vstack([surface(2,.4,[-.75,.08],[.75,2.]),surface(0,-.75,[.08,.0],[2.,.4]),
                      surface(1,.8,[-.75,0],[.75,.4]),surface(1,1.5,[-.75,0],[.75,.4])])


def test_structure_is_fitted_before_a_tentative_label_is_supplied():
    specs,report=fit_structure(cabinet(),FRAME,[])
    storage=next(s for s in specs if s['shape_family']=='storage frame')
    assert storage['label']=='unclassified assembly' and 'recognition' not in storage
    assert any('hollow envelope' in p['kind'] for p in storage['structured_parts'])
    size=np.diff(storage['bounds'],axis=0)[0]
    assert size[0]>1.3 and size[1]>1.8 and size[2]>.3
    ev={'names':[]}
    rec=recognition(storage,ev,np.array([],int),FRAME['dimensions'])
    assert rec['status']=='tentative' and rec['category']=='storage unit'
    assert report['order']=='geometry, then semantic estimation'


def test_single_upright_outline_does_not_invent_a_cabinet_depth():
    p=surface(2,.4,[-.75,.3],[.75,2.])
    specs,_=fit_structure(p,FRAME,[])
    assert specs
    assert all(not any('hollow envelope' in p['kind'] for p in s['structured_parts']) for s in specs)
    assert max(np.diff(s['bounds'],axis=0)[0,2] for s in specs)<.08


def test_small_elevated_boundary_solid_is_estimated_as_fixture_not_container():
    spec={'label':'unclassified assembly','bounds':[[-.1,1.2,-2.95],[.1,1.5,-2.85]],
          'material':'unknown','shape_family':'compact solid','estimation_origin':'geometry'}
    rec=recognition(spec,{'names':[]},np.array([],int),FRAME['dimensions'])
    assert rec['status']=='tentative' and rec['category']=='wall fixture'
    from backend.app.estimated_behavior import estimated_behavior
    from backend.app.wall_failure import assign_wall_supports
    behavior=estimated_behavior({'key':'object_1','label':'Likely fixture','evidence':spec,
                                 'recognition':rec,'observed_bounds':spec['bounds']})
    assert not behavior['physics']['dynamic']
    body={'key':'object_1','center':[0,1.35,-2.9],'size':[.2,.3,.1],'estimated_behavior':behavior}
    assign_wall_supports([body],[{'part':'wall.back.panel','center':[0,1.5,-3],'size':[6,3,.08]}])
    assert body['wall_support']['part']=='wall.back.panel'


def test_fitting_follows_translated_observations_without_room_coordinates():
    specs,_=fit_structure(cabinet(),FRAME,[])
    delta=np.array([.6,0,-1.1]);moved,_=fit_structure(cabinet()+delta,FRAME,[])
    a=next(s for s in specs if s['shape_family']=='storage frame')
    b=next(s for s in moved if s['shape_family']=='storage frame')
    np.testing.assert_allclose(np.asarray(b['bounds'])-a['bounds'],np.tile(delta,(2,1)),atol=.08)


def test_distinct_low_surface_levels_are_separate_structures():
    p=np.vstack([surface(1,.42,[-.4,-.5],[.2,.2]),surface(1,.78,[-.4,.1],[.3,.85]),
                 surface(0,-.4,[.2,-.2],[.78,.4])])
    specs,_=fit_structure(p,FRAME,[])
    tops=[]
    for s in specs:
        for p in s['structured_parts']:
            if p['kind']=='horizontal surface':tops.append((s,p['center'][1]))
    assert any(abs(y-.42)<.06 for _,y in tops) and any(abs(y-.78)<.06 for _,y in tops)
    assert len({id(s) for s,_ in tops})>=2


def test_protected_geometry_is_not_changed_or_filled_by_completion():
    known={'label':'bed','bounds':[[-1,0,-1],[1,.6,1]],
           'recognition':{'status':'confirmed'},'material':'metal','key':'bed_1'}
    original=copy.deepcopy(known)
    p=np.vstack([cabinet(),surface(1,.5,[-.8,-.8],[.8,.8])])
    residual=residual_points(p,FRAME,[known])
    assert not np.any(np.all((residual>=np.array(known['bounds'][0])-.04)&(residual<=np.array(known['bounds'][1])+.04),axis=1))
    specs,_=fit_structure(p,FRAME,[known])
    assert known==original
    for s in specs:
        for part in s['structured_parts']:
            a,b=part_bounds(part);x,y=np.asarray(known['bounds'])
            assert np.prod(np.maximum(0,np.minimum(b,y)-np.maximum(a,x)))<1e-6


def test_saved_structure_contains_regular_solids_without_raw_scan_layer(tmp_path):
    specs,_=fit_structure(cabinet(),FRAME,[])
    save_structure(tmp_path,'synthetic',FRAME,specs,lambda *a:None)
    scene=trimesh.load(tmp_path/'model.glb',force='scene',process=False)
    assert all(isinstance(m,trimesh.Trimesh) and m.is_watertight for m in scene.geometry.values())
    layout=json.loads((tmp_path/'room-layout.json').read_text())
    assert not layout['observation_layer']
    assert all('observed_mesh' not in (e.get('evidence') or {}) for e in layout['entities'])

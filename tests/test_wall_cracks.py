import numpy as np
import pytest
from backend.app.wall_cracks import compute_cracks
from backend.app.wall_membrane import triangle_matrices, solve_wall
from backend.app.workflow import SimulationRequest
PANELS=[{'part':'wall.back.left','center':[-1,1.5,0],'size':[1,3,.1]},{'part':'wall.back.right','center':[1,1.5,0],'size':[1,3,.1]},{'part':'wall.back.below','center':[0,.5,0],'size':[1,1,.1]},{'part':'wall.back.above','center':[0,2.5,0],'size':[1,1,.1]}]
PANELS=[{**p,'material':'plaster'} for p in PANELS]
def scenario(**kwargs):return SimulationRequest(solver='rigid-objects',hazard='earthquake',duration_s=2,steps=4,**kwargs).model_dump()
def test_zero_and_subthreshold_loading_do_not_draw_cracks():
    for request in (scenario(acceleration_g=0),scenario(acceleration_g=.8,wall_tensile_strength_pa=1e9)):
        result=compute_cracks(PANELS,request,[0,.5,1,2],1)
        assert result['events']==[] and not result['growth'].any()
def test_membrane_constant_strain_patch_and_opening_stress_concentration():
    nodes=np.array([[0,0],[1,0],[0,1.]])
    B,D,area=triangle_matrices(nodes,np.array([[0,1,2]]))
    displacement=np.array([0,0,.002,0,0,.004])
    assert B[0]@displacement==pytest.approx([.002,.004,0])
    assert area[0]==pytest.approx(.5)
    wall=solve_wall(PANELS)
    assert len(wall['corners'])==4
    centers=wall['nodes'][wall['triangles']].mean(1)
    assert not np.any((np.abs(centers[:,0])<.5)&(centers[:,1]>1)&(centers[:,1]<2))
    assert wall['eigen'][:,1].max()>np.median(wall['eigen'][:,1])*1.5
    result=compute_cracks(PANELS,scenario(acceleration_g=.8,wall_tensile_strength_pa=200000),[0,.5,1,2],1)
    assert result['events'] and not result['frames'][0]
    assert np.all(np.diff(result['growth'],axis=0)>=-1e-12)
def test_paths_are_diagonal_supported_and_deterministic():
    request=scenario(acceleration_g=1)
    first=compute_cracks(PANELS,request,[0,1,2],2)
    assert first['paths']==compute_cracks(PANELS,request,[0,1,2],2)['paths']
    assert len(first['paths'])>=4
    for path in first['paths']:
        points=np.asarray(path['points'])*2
        assert np.allclose(points[:,2],.0507)
        assert np.ptp(points[:,0])>.1 and np.ptp(points[:,1])>.1
        assert not np.any((np.abs(points[:,0])<.499)&(points[:,1]>1.001)&(points[:,1]<1.999))
    disabled=compute_cracks(PANELS,scenario(acceleration_g=1,wall_cracking=False),[0,1],1)
    assert disabled['paths']==[] and disabled['stress_pa'].shape==(2,0)

def test_material_thresholds_and_no_brittle_metal_or_unknown_marks():
    request=scenario(acceleration_g=1)
    for material in ('metal','unknown'):
        result=compute_cracks([{**p,'material':material} for p in PANELS],request,[0,1,2],1)
        assert not result['paths'] and not result['events']
    for material,strength,modulus in [('plaster',5e5,2e9),('concrete',2e6,25e9),('wood',8e6,8e9)]:
        result=compute_cracks([{**p,'material':material} for p in PANELS],request,[0,1,2],1)
        assert result['paths']
        assert all(p['material']==material and p['strength_pa']==strength and p['modulus_pa']==modulus for p in result['paths'])

def test_magnitude_presets_control_acceleration_and_validate_range():
    from pydantic import ValidationError
    for magnitude,acceleration in [(3,.01),(5,.1),(7,.6),(9,1.5)]:
        assert scenario(earthquake_input='magnitude',magnitude=magnitude)['acceleration_g']==pytest.approx(acceleration)
    assert scenario(earthquake_input='magnitude',magnitude=6.5)['acceleration_g']==pytest.approx(np.sqrt(.3*.6))
    assert scenario(acceleration_g=.2,magnitude=9)['acceleration_g']==.2
    with pytest.raises(ValidationError):scenario(earthquake_input='magnitude',magnitude=10)

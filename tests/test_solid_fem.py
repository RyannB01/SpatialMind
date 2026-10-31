import json

import numpy as np
import pytest
from scipy import sparse
from scipy.sparse.linalg import factorized

from backend.app.solid_domain import box_domain,validate_domain
from backend.app.solid_domain import save_domain
from backend.app.solid_fem import run_solid_fem
from backend.app.workflow import SimulationRequest
from tests.test_architecture import fixture_model
from backend.app.solid_fem import assemble,boundary_faces,hydrostatic_forces,Newmark,ensure_static_supports


def cube(spacing=.5):
    return box_domain([{'center':[.5,.5,.5],'size':[1,1,1],'material':'metal'}],spacing)


def props(n,E=2e9):
    return np.tile([1000,E,1e7,1,1000,500],(n,1))


def test_affine_strain_and_six_rigid_body_modes():
    nodes,tets,_=cube();K,mass,capacity,H,volume,B,D,dofs=assemble(nodes,tets,props(len(tets)),.25)
    np.testing.assert_allclose(K.toarray(),K.toarray().T,atol=1e-6)
    assert volume.sum()==pytest.approx(1) and mass.sum()==pytest.approx(1000)
    np.testing.assert_allclose(np.asarray(H.sum(1)).ravel(),0,atol=1e-12)
    for axis in range(3):
        translation=np.tile(np.eye(3)[axis],(len(nodes),1))
        rotation=np.cross(np.eye(3)[axis],nodes)
        for u in [translation,rotation]:
            np.testing.assert_allclose(np.einsum('esi,ei->es',B,u.ravel()[dofs]),0,atol=1e-12)
            np.testing.assert_allclose(K@u.ravel(),0,atol=2e-6)
    gradient=np.array([[.01,.03,0],[.02,-.005,.01],[0,.02,.004]])
    u=nodes@gradient.T
    actual=np.einsum('esi,ei->es',B,u.ravel()[dofs])
    expected=np.tile([.01,-.005,.004,.05,.03,0],(len(tets),1))
    np.testing.assert_allclose(actual,expected,atol=1e-12)


def test_uniaxial_bar_matches_hooke_solution_and_poisson_contraction():
    nodes,tets,_=cube();E=2e9;nu=.25;traction=1000
    K,_,_,_,_,B,D,dofs=assemble(nodes,tets,props(len(tets),E),nu)
    faces,owners,normals=boundary_faces(nodes,tets);forces=np.zeros_like(nodes)
    for face,normal in zip(faces,normals):
        if normal[1]>.99 and np.allclose(nodes[face,1],1):
            p=nodes[face];area=np.linalg.norm(np.cross(p[1]-p[0],p[2]-p[0]))/2
            forces[face,1]+=traction*area/3
    fixed=np.zeros(3*len(nodes),bool);fixed[np.flatnonzero(nodes[:,1]==0)*3+1]=True
    origin=np.argmin(np.linalg.norm(nodes,axis=1));fixed[3*origin]=fixed[3*origin+2]=True
    anchor=np.argmin(np.linalg.norm(nodes-[1,0,0],axis=1));fixed[3*anchor+2]=True
    free=np.flatnonzero(~fixed);u=np.zeros(3*len(nodes));u[free]=factorized(K[free][:,free].tocsc())(forces.ravel()[free])
    expected=nodes*np.array([-nu*traction/E,traction/E,-nu*traction/E])
    np.testing.assert_allclose(u.reshape(-1,3),expected,atol=1e-16,rtol=1e-9)
    stress=np.einsum('est,et->es',D,np.einsum('esi,ei->es',B,u[dofs]))
    np.testing.assert_allclose(stress,np.tile([0,traction,0,0,0,0],(len(tets),1)),atol=1e-6)


def test_newmark_preserves_undamped_oscillator_energy():
    K=sparse.csr_matrix([[4.]])
    stepper=Newmark(K,np.array([2.]),np.array([False]),.01,initial_u=[.1])
    initial=.5*4*.1**2
    energies=[]
    for _ in range(1000):
        stepper.step(np.zeros(1));energies.append(.5*2*stepper.v[0]**2+.5*4*stepper.u[0]**2)
    np.testing.assert_allclose(energies,initial,atol=1e-12,rtol=1e-9)


def test_hydrostatic_clipping_recovers_buoyancy_of_partially_wet_cube():
    nodes,tets,_=cube();faces,owners,normals=boundary_faces(nodes,tets)
    force,pressure=hydrostatic_forces(nodes,faces,normals,.37)
    np.testing.assert_allclose(force.sum(0),[0,1000*9.80665*.37,0],atol=1e-8)
    assert pressure.max()>0
    force,_=hydrostatic_forces(nodes,faces,normals,2)
    np.testing.assert_allclose(force.sum(0),[0,1000*9.80665,0],atol=1e-8)


def test_volume_union_does_not_double_mass_and_conflicting_materials_rejected():
    box={'center':[.5,.5,.5],'size':[1,1,1],'material':'metal'}
    nodes,tets,labels=box_domain([box,box],.5)
    *_,volume,B,D,dofs=assemble(nodes,tets,props(len(tets)))
    assert volume.sum()==pytest.approx(1)
    with pytest.raises(ValueError,match='conflicting'):
        box_domain([box,{**box,'material':'wood'}],.5)
    with pytest.raises(ValueError,match='Duplicate'):
        validate_domain(nodes,np.vstack([tets,tets[0]]),np.r_[labels,labels[0]])
    with pytest.raises(ValueError,match='supports'):
        ensure_static_supports(nodes,tets,np.ones(len(tets),bool),np.zeros(len(nodes),bool))


def test_solid_heat_energy_and_full_histories_on_known_domain(tmp_path):
    fixture_model(tmp_path)
    nodes,tets,labels=cube();calibration=json.loads((tmp_path/'calibration.json').read_text())
    domain=save_domain(tmp_path,nodes,tets,labels,calibration,{'source':'explicit verification cube'})
    params=SimulationRequest(solver='solid-fem',hazard='fire',duration_s=2,steps=4,heat_power_w=100,
                             heat_loss_rate_s=0,thermal_expansion_1_k=0).model_dump()
    result=run_solid_fem(tmp_path,tmp_path/'simulations/solid-test',params,lambda *a:None,solid_snapshot=domain)
    data=np.load(tmp_path/'simulations/solid-test/fields.npz')
    assert data['displacement_history_m'].shape==(5,len(nodes),3)
    assert data['stress_history_pa'].shape==(5,len(tets),6)
    _,mass,capacity,*_=assemble(nodes,tets,np.tile([7850,200e9,250e6,45,470,550],(len(tets),1)))
    supplied=np.sum(capacity*(data['temperature_history_c'][-1]-20))
    assert supplied==pytest.approx(200,rel=1e-7)
    assert result['solver_version']=='solid-tetra-fem-v2'
    assert result['history'][-1]['max_temperature_c']>20


def test_solid_identity_and_alignment_are_required(tmp_path):
    fixture_model(tmp_path);nodes,tets,labels=cube();calibration=json.loads((tmp_path/'calibration.json').read_text())
    with pytest.raises(ValueError,match='registered'):
        save_domain(tmp_path,nodes+100,tets,labels,calibration,{})
    domain=save_domain(tmp_path,nodes,tets,labels,calibration,{})
    calibration['meters_per_unit']=2;(tmp_path/'calibration.json').write_text(json.dumps(calibration))
    with pytest.raises(ValueError,match='changed'):
        run_solid_fem(tmp_path,tmp_path/'bad',SimulationRequest(solver='solid-fem',hazard='earthquake').model_dump(),lambda *a:None,solid_snapshot=domain)

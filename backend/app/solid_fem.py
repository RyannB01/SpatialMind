"""Small-strain linear tetrahedral FEM on explicitly defined solid domains."""
import json
import math
from pathlib import Path

import numpy as np
import trimesh
from scipy import sparse
from scipy.sparse import csgraph
from scipy.sparse.linalg import factorized

from .materials import CLASSES,mesh_fingerprint
from .physics import PRIORS,FIELDS,material_catalog
from .solid_domain import validate_domain,domain_fingerprint
from .storage import write_json

VERSION='solid-tetra-fem-v2'
LIMITATION='Linear, small-strain solid FEM on explicitly authored geometry and assumed properties/connections. No concealed structure, collision, fracture/collapse, combustion/smoke CFD or flowing water is inferred. Numerical verification does not certify the real building.'


def element_geometry(nodes,tets):
    points=nodes[tets]
    basis=np.concatenate([np.ones((*points.shape[:2],1)),points],axis=2)
    coefficients=np.linalg.inv(basis)
    gradients=coefficients[:,1:,:].transpose(0,2,1)
    volume=np.abs(np.linalg.det(points[:,1:]-points[:,:1]))/6
    B=np.zeros((len(tets),6,12))
    for i in range(4):
        x,y,z=gradients[:,i].T;j=3*i
        B[:,0,j]=x;B[:,1,j+1]=y;B[:,2,j+2]=z
        B[:,3,j]=y;B[:,3,j+1]=x
        B[:,4,j+1]=z;B[:,4,j+2]=y
        B[:,5,j]=z;B[:,5,j+2]=x
    return volume,gradients,B


def constitutive(young,poisson):
    young=np.atleast_1d(young).astype(float)
    if not (-.49<=poisson<=.49) or np.any(young<0) or not np.isfinite(young).all():
        raise ValueError('Invalid isotropic elastic properties')
    mu=young/(2*(1+poisson));lam=young*poisson/((1+poisson)*(1-2*poisson))
    D=np.zeros((len(young),6,6));D[:,:3,:3]=lam[:,None,None]
    for i in range(3):D[:,i,i]+=2*mu
    for i in range(3,6):D[:,i,i]=mu
    return D


def assemble(nodes,tets,properties,poisson=.25):
    volume,gradients,B=element_geometry(nodes,tets)
    D=constitutive(properties[:,1],poisson)
    localK=volume[:,None,None]*np.einsum('esi,est,etj->eij',B,D,B)
    dofs=(3*tets[:,:,None]+np.arange(3)).reshape(-1,12)
    rows=np.broadcast_to(dofs[:,:,None],localK.shape).ravel();cols=np.broadcast_to(dofs[:,None,:],localK.shape).ravel()
    K=sparse.coo_matrix((localK.ravel(),(rows,cols)),shape=(3*len(nodes),3*len(nodes))).tocsr()
    mass=np.zeros(len(nodes));capacity=np.zeros(len(nodes))
    for i in range(4):
        np.add.at(mass,tets[:,i],properties[:,0]*volume/4)
        np.add.at(capacity,tets[:,i],properties[:,0]*properties[:,4]*volume/4)
    localH=properties[:,3,None,None]*volume[:,None,None]*np.einsum('eik,ejk->eij',gradients,gradients)
    rows=np.broadcast_to(tets[:,:,None],localH.shape).ravel();cols=np.broadcast_to(tets[:,None,:],localH.shape).ravel()
    H=sparse.coo_matrix((localH.ravel(),(rows,cols)),shape=(len(nodes),len(nodes))).tocsr()
    return K,mass,capacity,H,volume,B,D,dofs


def boundary_faces(nodes,tets):
    records={}
    for owner,tet in enumerate(tets):
        for excluded in range(4):
            face=np.delete(tet,excluded);key=tuple(sorted(face))
            if key in records:records[key]=None
            else:records[key]=(owner,face,tet[excluded])
    faces=[];owners=[];normals=[]
    for value in records.values():
        if value is None:continue
        owner,face,opposite=value;p=nodes[face]
        normal=np.cross(p[1]-p[0],p[2]-p[0])
        if normal@(nodes[opposite]-p[0])>0:face=face[[0,2,1]];normal=-normal
        faces.append(face);owners.append(owner);normals.append(normal/np.linalg.norm(normal))
    return np.asarray(faces),np.asarray(owners),np.asarray(normals)


def hydrostatic_forces(nodes,faces,normals,level,density=1000.):
    """Clip wet polygons, then integrate affine pressure × shape functions exactly."""
    forces=np.zeros_like(nodes);pressure=np.zeros(len(faces))
    for face_index,(face,normal) in enumerate(zip(faces,normals)):
        original=nodes[face];polygon=[(p,b) for p,b in zip(original,np.eye(3))];clipped=[]
        for i,(point,bary) in enumerate(polygon):
            previous,old_bary=polygon[i-1];inside=point[1]<=level;was_inside=previous[1]<=level
            if inside!=was_inside:
                fraction=(level-previous[1])/(point[1]-previous[1]);clipped.append((previous+fraction*(point-previous),old_bary+fraction*(bary-old_bary)))
            if inside:clipped.append((point,bary))
        if len(clipped)<3:continue
        total_pressure=0.;wet_area=0.
        for i in range(1,len(clipped)-1):
            triangle=[clipped[0],clipped[i],clipped[i+1]]
            points=np.asarray([p for p,b in triangle]);bary=np.asarray([b for p,b in triangle])
            area=np.linalg.norm(np.cross(points[1]-points[0],points[2]-points[0]))/2
            p=density*9.80665*np.maximum(level-points[:,1],0)
            weights=area/12*(bary.sum(0)*p.sum()+bary.T@p)
            np.add.at(forces,face,-weights[:,None]*normal)
            total_pressure+=area*p.mean();wet_area+=area
        full_area=np.linalg.norm(np.cross(original[1]-original[0],original[2]-original[0]))/2
        pressure[face_index]=total_pressure/full_area
    return forces,pressure


def ensure_static_supports(nodes,tets,active,fixed_nodes):
    rows=[];cols=[]
    for a,b in [(0,1),(0,2),(0,3),(1,2),(1,3),(2,3)]:
        rows.extend(tets[active,a]);cols.extend(tets[active,b])
    graph=sparse.coo_matrix((np.ones(len(rows)),(rows,cols)),shape=(len(nodes),len(nodes))).tocsr();graph=graph+graph.T
    _,components=csgraph.connected_components(graph,directed=False)
    for component in np.unique(components[np.unique(tets[active])]):
        ids=np.flatnonzero(components==component);anchors=ids[fixed_nodes[ids]]
        if not len(anchors):raise ValueError('Static solid response needs declared supports for every connected component')
        relative=nodes[anchors]-nodes[ids].mean(0);R=np.zeros((len(anchors)*3,6))
        for i,point in enumerate(relative):
            R[3*i:3*i+3,:3]=np.eye(3)
            for axis in range(3):R[3*i:3*i+3,3+axis]=np.cross(np.eye(3)[axis],point)
        if np.linalg.matrix_rank(R)<6:raise ValueError('Solid supports leave unconstrained rigid rotations')


class Newmark:
    """Average acceleration (beta=.25, gamma=.5), lumped mass, Rayleigh alpha-M damping."""
    def __init__(self,K,mass,fixed,dt,damping_rate=0.,initial_u=None,initial_v=None):
        self.K=K;self.mass=np.asarray(mass);self.free=np.flatnonzero(~fixed);self.fixed=fixed
        self.dt=dt;self.damping=damping_rate*self.mass
        self.u=np.zeros(len(mass)) if initial_u is None else np.asarray(initial_u,float).copy()
        self.v=np.zeros(len(mass)) if initial_v is None else np.asarray(initial_v,float).copy()
        self.u[fixed]=0;self.v[fixed]=0
        self.a=np.divide(-K@self.u-self.damping*self.v,self.mass,out=np.zeros_like(self.u),where=self.mass>0);self.a[fixed]=0
        self.a0=4/dt**2;self.a1=2/dt;self.a2=4/dt;self.a3=1.
        effective=K+sparse.diags(self.a0*self.mass+self.a1*self.damping)
        self.solve=factorized(effective[self.free][:,self.free].tocsc()) if len(self.free) else None

    def step(self,force):
        rhs=force+self.mass*(self.a0*self.u+self.a2*self.v+self.a3*self.a)+self.damping*(self.a1*self.u+self.v)
        updated=np.zeros_like(self.u)
        if self.solve is not None:updated[self.free]=self.solve(rhs[self.free])
        acceleration=self.a0*(updated-self.u)-self.a2*self.v-self.a3*self.a
        velocity=self.v+self.dt/2*(self.a+acceleration)
        acceleration[self.fixed]=0;velocity[self.fixed]=0
        self.u,self.v,self.a=updated,velocity,acceleration
        return self.u


def principal_stress(stress):
    tensor=np.zeros((len(stress),3,3));tensor[:,0,0]=stress[:,0];tensor[:,1,1]=stress[:,1];tensor[:,2,2]=stress[:,2]
    tensor[:,0,1]=tensor[:,1,0]=stress[:,3];tensor[:,1,2]=tensor[:,2,1]=stress[:,4];tensor[:,0,2]=tensor[:,2,0]=stress[:,5]
    return np.max(np.abs(np.linalg.eigvalsh(tensor)),axis=1)


def run_solid_fem(model_dir:Path,output:Path,params,progress,*,solid_snapshot):
    mesh=trimesh.load(model_dir/'mesh.ply',force='mesh',process=False)
    calibration=json.loads((model_dir/'calibration.json').read_text())
    if mesh_fingerprint(mesh)!=solid_snapshot['mesh_sha256'] or calibration!=solid_snapshot['calibration']:
        raise ValueError('Surface geometry or calibration changed; rebuild the solid domain')
    root=(model_dir/solid_snapshot['artifact_dir']).resolve()
    if not root.is_relative_to(model_dir.resolve()):raise ValueError('Invalid solid artifact')
    with np.load(root/'domain.npz',allow_pickle=False) as data:nodes,tets,labels=validate_domain(data['nodes_m'],data['tets'],data['labels'])
    if domain_fingerprint(nodes,tets,labels)!=solid_snapshot['domain_sha256']:raise ValueError('Solid domain identity changed')
    props=np.zeros((len(tets),6))
    for i,name in enumerate(CLASSES):
        if name not in PRIORS:continue
        values=dict(zip(FIELDS,PRIORS[name]));values.update(params.get('material_overrides',{}).get(name,{}))
        props[labels==i]=[values[k] for k in FIELDS]
    progress(5,'Assembling tetrahedral stiffness, mass and thermal matrices')
    K,mass,capacity,H,volume,B,D,dofs=assemble(nodes,tets,props,params['poisson_ratio'])
    known=labels!=0;active_nodes=mass>0
    floor=float(nodes[active_nodes,1].min());fixed_nodes=(nodes[:,1]<=floor+params['support_band_m'])|~active_nodes
    fixed=np.repeat(fixed_nodes,3);free=np.flatnonzero(~fixed)
    if params['hazard'] in {'fire','flood'} and (params['hazard']=='flood' or params['thermal_expansion_1_k']>0):
        ensure_static_supports(nodes,tets,known,fixed_nodes)
    output.mkdir(parents=True,exist_ok=True)
    dt=params['duration_s']/params['steps'];substeps=max(1,math.ceil(dt*params['frequency_hz']*20)) if params['hazard']=='earthquake' else 1
    mass3=np.repeat(mass,3);alpha=2*params['damping_ratio']*2*np.pi*params['frequency_hz']
    stepper=Newmark(K,mass3,fixed,dt/substeps,alpha) if params['hazard']=='earthquake' else None
    static_needed=params['hazard']=='flood' or (params['hazard']=='fire' and params['thermal_expansion_1_k']>0)
    static=factorized(K[free][:,free].tocsc()) if len(free) and static_needed else None
    temperature=np.full(len(nodes),20.);cool=params['heat_loss_rate_s']*capacity
    thermal=H+sparse.diags(capacity/dt+cool)
    thermal_free=np.flatnonzero(active_nodes)
    heat_solve=factorized(thermal[thermal_free][:,thermal_free].tocsc()) if params['hazard']=='fire' else None
    center=np.asarray(params['source_position'])*calibration['meters_per_unit']
    weights=np.exp(-.5*(np.linalg.norm(nodes-center,axis=1)/params['source_radius_m'])**2)*mass
    if params['hazard']=='fire' and weights.sum()<=1e-300:raise ValueError('Heat origin is too far from known solid material')
    heat=weights/max(weights.sum(),1e-300)*params['heat_power_w']
    faces,owners,normals=boundary_faces(nodes,tets);wet=known[owners]
    faces,owners,normals=faces[wet],owners[wet],normals[wet]
    ids=np.unique(np.linspace(0,len(tets)-1,min(3000,len(tets))).astype(int))
    damage=np.zeros(len(tets));damage[~known]=-1;failed_before=np.zeros(len(tets),bool)
    history=[];preview=[];failure=[];U=[];T=[];S=[];E=[];P=[];damages=[];times=[]
    u=np.zeros(3*len(nodes));pressure=np.zeros(len(tets));max_strain=0.
    for step in range(params['steps']+1):
        time=step*dt;progress(10+int(85*step/params['steps']),f'Solid FEM {params["hazard"]}: {time:.2f} s')
        thermal_strain=np.zeros((len(tets),6))
        if params['hazard']=='earthquake' and step:
            for sub in range(substeps):
                subtime=(step-1)*dt+(sub+1)*dt/substeps
                force=np.zeros((len(nodes),3));force[:,0]=-mass*params['acceleration_g']*9.80665*np.sin(2*np.pi*params['frequency_hz']*subtime)
                u=stepper.step(force.ravel()).copy()
        elif params['hazard']=='fire' and step:
            rhs=capacity/dt*temperature+heat+cool*20
            temperature[thermal_free]=heat_solve(rhs[thermal_free])
            thermal_strain[:,:3]=params['thermal_expansion_1_k']*(temperature[tets].mean(1)-20)[:,None]
            thermal_load=np.einsum('e,esi,est,et->ei',volume,B,D,thermal_strain)
            force=np.zeros(len(u));np.add.at(force,dofs.ravel(),thermal_load.ravel())
            if static is not None:u[free]=static(force[free])
        elif params['hazard']=='flood':
            reference=params.get('water_reference_y_m');reference=floor if reference is None else reference
            level=reference+params['water_level_m']*time/params['duration_s']
            force,boundary_pressure=hydrostatic_forces(nodes,faces,normals,level)
            pressure=np.zeros(len(tets));np.maximum.at(pressure,owners,boundary_pressure)
            if static is not None:u[free]=static(force.ravel()[free])
        strain=np.einsum('esi,ei->es',B,u[dofs])
        stress=np.einsum('est,et->es',D,strain-thermal_strain);peak=principal_stress(stress)
        if not np.isfinite(np.r_[u,temperature,stress.ravel(),strain.ravel()]).all():
            raise ValueError('Solid solver produced non-finite fields; check geometry, material and support assumptions')
        ratio=np.divide(peak,props[:,2],out=np.zeros(len(tets)),where=props[:,2]>0)
        damage[known]=np.maximum(damage[known],np.clip(ratio[known],0,1))
        if params['hazard']=='fire':
            degradation=np.divide(temperature[tets].mean(1)-20,props[:,5]-20,out=np.zeros(len(tets)),where=known)
            damage[known]=np.maximum(damage[known],np.clip(degradation[known],0,1))
        failed=(damage>=1)&known
        failure.extend({'element':int(i),'time_s':time} for i in np.flatnonzero(failed&~failed_before));failed_before=failed
        max_strain=max(max_strain,float(np.max(np.abs(strain[known]))))
        history.append({'time_s':time,'failed_fraction':float(failed.sum()/known.sum()),'mean_damage':float(damage[known].mean()),
                        'max_stress_pa':float(peak[known].max()),'max_strain':float(np.max(np.abs(strain[known]))),
                        'max_displacement_m':float(np.linalg.norm(u.reshape(-1,3)[active_nodes],axis=1).max()),
                        'max_temperature_c':float(temperature[active_nodes].max()),'max_water_pressure_pa':float(pressure.max())})
        display=temperature[tets].mean(1) if params['hazard']=='fire' else np.linalg.norm(u.reshape(-1,3)[tets].mean(1),axis=1) if params['hazard']=='earthquake' else pressure
        preview.append({'time_s':time,'damage':damage[ids].tolist(),'field':display[ids].tolist()});times.append(time)
        U.append(u.reshape(-1,3).copy());T.append(temperature.copy())
        S.append(stress.copy());E.append(strain.copy());P.append(pressure.copy());damages.append(damage.copy())
    np.savez_compressed(output/'fields.npz',times=times,damage=damages,displacement_m=U[-1],displacement_history_m=U,
                        temperature_c=T[-1],temperature_history_c=T,stress_tensor_pa=S[-1],stress_history_pa=S,
                        engineering_strain=E[-1],strain_history=E,water_pressure_pa=P[-1],water_pressure_history_pa=P,
                        nodes_m=nodes,tets=tets,labels=labels)
    summary={'id':output.name,'hazard':params['hazard'],'engine':'linear tetrahedral solid FEM','solver_version':VERSION,
             'parameters':params,'calibration':calibration,'solid_domain':solid_snapshot,'mesh_sha256':solid_snapshot['mesh_sha256'],
             'property_priors':material_catalog(),
             'history':history,'failure_sequence':failure,'known_fraction':float(known.mean()),'limitation':LIMITATION,
             'strain_order':['xx','yy','zz','engineering_xy','engineering_yz','engineering_zx'],
             'stress_order':['xx','yy','zz','xy','yz','zx'],'small_strain_assumption_violated':max_strain>.05,
             'integration_substeps_per_frame':substeps,
             'assumptions':['Lumped mass; isotropic Hooke law','Newmark average acceleration; mass-proportional damping',
                            'Fixed support band; only explicitly coincident domain nodes share degrees of freedom',
                            'Heat diffusion with uniform assumed thermal expansion; prescribed volumetric cooling',
                            'Hydrostatic traction on every wetted boundary; no water flow or differential flood side',
                            'Peak absolute principal stress and temperature thresholds; elastic stiffness retained after threshold crossing']}
    write_json(output/'summary.json',summary)
    write_json(output/'preview.json',{'field_kind':'temperature_c' if params['hazard']=='fire' else 'displacement_m' if params['hazard']=='earthquake' else 'pressure_pa','element_indices':ids.tolist(),'centers':(nodes[tets[ids]].mean(1)/calibration['meters_per_unit']).tolist(),'frames':preview})
    progress(100,'Solid FEM histories and tensor fields saved')
    return summary

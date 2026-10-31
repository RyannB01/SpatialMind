"""Reduced surface-network hazard solver with explicit scale and material assumptions.

This is an exploratory hybrid spring/thermal model, not a building FEM certification.
Surface labels cannot reveal reinforcement, supports, thickness or structural joints.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import trimesh
from scipy import sparse
from scipy.sparse.linalg import factorized

from .materials import CLASSES, mesh_fingerprint
from .storage import write_json

# Representative editable scenario priors, never claimed to be specimen measurements.
# rho kg/m3, E Pa, strength Pa, k W/(m K), cp J/(kg K), degradation C.
PRIORS = {
    "drywall": [800,2e9,3e6,0.17,1090,150], "glass": [2500,70e9,30e6,1.0,800,500],
    "concrete": [2400,25e9,20e6,1.4,880,500], "wood": [600,10e9,30e6,0.12,1600,250],
    "metal": [7850,200e9,250e6,45,470,550], "plaster": [1100,3e9,3e6,0.3,1000,150],
    "brick": [1800,15e9,10e6,0.7,840,650], "fabric": [300,1e7,1e6,0.05,1500,200],
    "plastic": [1000,2e9,25e6,0.2,1500,100], "stone": [2600,40e9,30e6,2.0,800,650],
    "tile": [2300,60e9,30e6,1.1,800,650],
}
FIELDS = ["density_kg_m3","youngs_modulus_pa","strength_pa","conductivity_w_mk","heat_capacity_j_kgk","degradation_c"]
LIMITATION = "Exploratory surface-network scenario. No hidden structure, reinforcement, smoke CFD, collapse mechanics or validated life-safety rating is inferred."
SOLVER_VERSION = "surface-network-v5"


def material_catalog():
    return {name:{**dict(zip(FIELDS,values)),"provenance":"editable illustrative prior"} for name,values in PRIORS.items()}


def calibrate(mesh, first, second, distance_m):
    a,b = np.asarray(first,dtype=float),np.asarray(second,dtype=float)
    if a.shape!=(3,) or b.shape!=(3,) or not np.isfinite(np.r_[a,b,distance_m]).all():
        raise ValueError("Calibration requires two finite 3D points and a measured distance")
    span = float(np.linalg.norm(a-b))
    if span<=1e-8 or distance_m<=0:
        raise ValueError("Calibration points must be distinct and distance positive")
    # References must lie on the observed mesh, not arbitrary invented coordinates.
    _,distances,_ = trimesh.proximity.closest_point(mesh,np.array([a,b]))
    tolerance = max(float(np.linalg.norm(mesh.extents))*0.01,1e-6)
    if (distances>tolerance).any():
        raise ValueError("Reference points must lie on the saved mesh")
    return {"meters_per_unit":distance_m/span,"reference_points":[a.tolist(),b.tolist()],
            "reference_distance_m":distance_m,"mesh_sha256":mesh_fingerprint(mesh),
            "source":"user-measured reference; accuracy depends on that measurement"}


def _network(mesh, labels, thickness, overrides):
    properties = np.zeros((len(mesh.faces),6))
    for i,name in enumerate(CLASSES):
        if name not in PRIORS:
            continue
        values = dict(zip(FIELDS,PRIORS[name]))
        values.update(overrides.get(name,{}))
        properties[labels==i] = [values[k] for k in FIELDS]
    known = labels!=0
    area = mesh.area_faces
    face_mass = area*thickness*properties[:,0]
    masses = np.zeros(len(mesh.vertices))
    capacities = np.zeros(len(mesh.vertices))
    for corner in range(3):
        np.add.at(masses,mesh.faces[:,corner],face_mass/3)
        np.add.at(capacities,mesh.faces[:,corner],face_mass*properties[:,4]/3)
    rows,cols,elastic,thermal=[],[],[],[]
    for a,b in [(0,1),(1,2),(2,0)]:
        ia,ib = mesh.faces[:,a],mesh.faces[:,b]
        length2 = np.sum((mesh.vertices[ia]-mesh.vertices[ib])**2,axis=1)
        weight = area*thickness/np.maximum(length2,1e-12)/3
        rows.extend(ia.tolist()); cols.extend(ib.tolist())
        elastic.extend((weight*properties[:,1]).tolist())
        thermal.extend((weight*properties[:,3]).tolist())
    def laplacian(weights):
        adjacency=sparse.coo_matrix((weights,(rows,cols)),shape=(len(masses),len(masses))).tocsr()
        adjacency=adjacency+adjacency.T
        return sparse.diags(np.asarray(adjacency.sum(axis=1)).ravel())-adjacency
    return properties,known,np.maximum(masses,1e-9),np.maximum(capacities,1e-9),laplacian(elastic),laplacian(thermal)


def run_simulation(model_dir: Path, simulation_dir: Path, params: dict, progress, *, calibration_snapshot=None, material_snapshot=None):
    mesh=trimesh.load(model_dir / "mesh.ply",force="mesh",process=False)
    material_manifest=material_snapshot if material_snapshot is not None else json.loads((model_dir / "materials" / "manifest.json").read_text())
    calibration=calibration_snapshot if calibration_snapshot is not None else json.loads((model_dir / "calibration.json").read_text())
    fingerprint=mesh_fingerprint(mesh)
    if fingerprint!=material_manifest["mesh_sha256"] or fingerprint!=calibration["mesh_sha256"]:
        raise ValueError("Mesh changed; redo calibration and materials before simulation")
    material_root=model_dir / material_manifest.get("artifact_dir","materials")
    if not material_root.resolve().is_relative_to(model_dir.resolve()):
        raise ValueError("Invalid material artifact path")
    labels=np.load(material_root / "faces.npz")["labels"]
    if len(labels)!=len(mesh.faces) or not (labels!=0).any():
        raise ValueError("No confirmed face materials are available")
    scale=calibration["meters_per_unit"]
    mesh.apply_scale(scale)
    # Material exports may split vertices at color seams. Reconnect coincident
    # observed vertices without reordering faces or changing semantic face IDs.
    mesh.merge_vertices()
    thickness=params["thickness_m"]
    props,known,mass,capacity,K,H=_network(mesh,labels,thickness,params.get("material_overrides",{}))
    dt=params["duration_s"]/params["steps"]
    n=len(mesh.vertices)
    active_nodes=np.zeros(n,bool);active_nodes[np.unique(mesh.faces[known])]=True
    displacement=np.zeros((n,3)); velocity=np.zeros((n,3)); temperature=np.full(n,20.)
    fixed=(mesh.vertices[:,1]<=np.min(mesh.vertices[active_nodes,1])+params["support_band_m"])|~active_nodes
    damping=params["damping_ratio"]
    M=sparse.diags(mass)
    free=np.flatnonzero(~fixed)
    substeps=max(1,math.ceil(dt*params["frequency_hz"]*20)) if params["hazard"]=="earthquake" else 1
    mechanical_dt=dt/substeps
    mechanical=(M*(1+mechanical_dt*damping)+mechanical_dt*mechanical_dt*K).tocsc()
    solve=factorized(mechanical[free][:,free]) if len(free) and params["hazard"]=="earthquake" else None
    thermal=sparse.diags(capacity)+dt*H
    cool=0.02*capacity
    solve_heat=factorized((thermal+sparse.diags(dt*cool)).tocsc()) if params["hazard"]=="fire" else None
    center=np.asarray(params["source_position"])*scale
    distance=np.linalg.norm(mesh.vertices-center,axis=1)
    radius=params["source_radius_m"]
    heat_weights=np.exp(-0.5*(distance/radius)**2)*mass*active_nodes
    heat_source=heat_weights/max(float(heat_weights.sum()),1e-12)*params["heat_power_w"]
    damage=np.zeros(len(mesh.faces)); damage[~known]=-1
    frames=[]; times=[]; failure=[]; previous_failed=np.zeros(len(mesh.faces),bool)
    preview_ids=np.unique(np.linspace(0,len(mesh.faces)-1,min(3000,len(mesh.faces))).astype(int))
    preview=[]; history=[]
    simulation_dir.mkdir(parents=True,exist_ok=True)
    for step in range(params["steps"]+1):
        t=step*dt
        progress(int(step/max(params["steps"],1)*95),f"Simulating {params['hazard']} at {t:.1f} s")
        stress=np.zeros(len(mesh.faces)); strain=np.zeros(len(mesh.faces)); pressure=np.zeros(len(mesh.faces))
        if params["hazard"]=="earthquake" and step:
            for substep in range(substeps):
                subtime=(step-1)*dt+(substep+1)*mechanical_dt
                acceleration=params["acceleration_g"]*9.80665*np.sin(2*np.pi*params["frequency_hz"]*subtime)
                force=np.zeros((n,3)); force[:,0]=-mass*acceleration
                rhs=mass[:,None]*(displacement+mechanical_dt*velocity)+mechanical_dt*mechanical_dt*force
                updated=np.zeros_like(displacement)
                if solve is not None:
                    for axis in range(3):
                        updated[free,axis]=solve(rhs[free,axis])
                velocity=(updated-displacement)/mechanical_dt; displacement=updated
            for a,b in [(0,1),(1,2),(2,0)]:
                edges=mesh.vertices[mesh.faces[:,b]]-mesh.vertices[mesh.faces[:,a]]
                delta=displacement[mesh.faces[:,b]]-displacement[mesh.faces[:,a]]
                strain=np.maximum(strain,np.linalg.norm(delta,axis=1)/np.maximum(np.linalg.norm(edges,axis=1),1e-9))
            stress=props[:,1]*strain
            damage[known]=np.maximum(damage[known],np.minimum(stress[known]/props[known,2],1))
        elif params["hazard"]=="fire" and step:
            rhs=capacity*temperature+dt*(heat_source+cool*20)
            temperature=solve_heat(rhs)
            face_t=temperature[mesh.faces].mean(axis=1)
            damage[known]=np.maximum(damage[known],np.clip((face_t[known]-20)/(props[known,5]-20),0,1))
        elif params["hazard"]=="flood":
            reference=params.get("water_reference_y_m")
            reference=float(np.min(mesh.vertices[:,1])) if reference is None else reference
            level=params["water_level_m"]*(t/max(params["duration_s"],1e-9))+reference
            depth=np.maximum(level-mesh.triangles_center[:,1],0)
            pressure=1000*9.80665*depth
            damage[known]=np.maximum(damage[known],np.minimum(pressure[known]/props[known,2],1))
        failed=(damage>=1)&known
        new=np.flatnonzero(failed&~previous_failed)
        failure.extend({"face":int(face),"time_s":round(t,4)} for face in new)
        previous_failed=failed
        frames.append(damage.astype(np.float32).copy()); times.append(t)
        history.append({"time_s":round(t,4),"failed_fraction":float(failed.sum()/known.sum()),
                        "mean_damage":float(damage[known].mean()),"max_stress_pa":float(stress[known].max()),
                        "max_strain":float(strain[known].max()),"max_displacement_m":float(np.linalg.norm(displacement,axis=1).max()),
                        "max_temperature_c":float(temperature.max()),"max_water_pressure_pa":float(pressure.max())})
        display=temperature[mesh.faces].mean(1) if params['hazard']=='fire' else np.linalg.norm(displacement[mesh.faces].mean(1),axis=1) if params['hazard']=='earthquake' else pressure
        preview.append({"time_s":round(t,4),"damage":damage[preview_ids].tolist(),"field":display[preview_ids].tolist()})
    np.savez_compressed(simulation_dir / "fields.npz",times=np.array(times),damage=np.array(frames),
                        displacement_m=displacement,temperature_c=temperature,stress_pa=stress,strain=strain,water_pressure_pa=pressure)
    summary={"id":simulation_dir.name,"hazard":params["hazard"],"engine":"implicit surface spring/thermal network + hydrostatic exposure",
             "solver_version":SOLVER_VERSION,
             "parameters":params,"calibration":calibration,"material_model":material_manifest["checkpoint"],
             "integration_substeps_per_frame":substeps,
             "material_revision":material_manifest["revision"],"mesh_sha256":fingerprint,
             "known_fraction":float(known.mean()),"unknown_faces":int((~known).sum()),"history":history,
             "failure_sequence":failure,"limitation":LIMITATION,
             "assumptions":["Single user-provided surface thickness","Bottom support band is fixed","Illustrative isotropic material priors",
                            "Linear spring model; stiffness does not change after damage","Flood is hydrostatic exposure, not fluid flow",
                            "Fire is heat diffusion and imposed source; no smoke or combustion CFD"]}
    write_json(simulation_dir / "summary.json",summary)
    write_json(simulation_dir / "preview.json",{"field_kind":'temperature_c' if params['hazard']=='fire' else 'displacement_m' if params['hazard']=='earthquake' else 'pressure_pa',"face_indices":preview_ids.tolist(),"centers":(mesh.triangles_center[preview_ids]/scale).tolist(),"frames":preview})
    return summary


def scenario_key(params, calibration, materials):
    return hashlib.sha256(json.dumps([SOLVER_VERSION,params,calibration,materials],sort_keys=True).encode()).hexdigest()[:24]

"""Conservative observed planar patches, supported junctions and camera turns."""
from __future__ import annotations

import json
from pathlib import Path
from uuid import uuid4

import numpy as np
import trimesh
from scipy.spatial import ConvexHull, cKDTree
from scipy.spatial.transform import Rotation

from .materials import mesh_fingerprint, registered_views
from .storage import write_json


def extract_planes(points, *, distance=None, max_planes=10, seed=23):
    points=np.asarray(points,dtype=float)
    points=points[np.isfinite(points).all(1)]
    if len(points)<100:
        return [],0.
    rng=np.random.default_rng(seed)
    if len(points)>16000:
        points=points[rng.choice(len(points),16000,replace=False)]
    diagonal=float(np.linalg.norm(np.quantile(points,.98,axis=0)-np.quantile(points,.02,axis=0)))
    distance=float(distance or diagonal*.006)
    minimum=max(100,int(len(points)*.035))
    remaining=points.copy();planes=[]
    for _ in range(max_planes):
        if len(remaining)<minimum:
            break
        best=np.zeros(len(remaining),bool)
        for _ in range(350):
            a,b,c=remaining[rng.choice(len(remaining),3,replace=False)]
            normal=np.cross(b-a,c-a);length=np.linalg.norm(normal)
            if length<1e-10:
                continue
            normal/=length
            mask=np.abs(remaining@normal-a@normal)<distance
            if mask.sum()>best.sum():
                best=mask
        if best.sum()<minimum:
            break
        for _ in range(2):
            patch=remaining[best];center=patch.mean(0)
            _,_,basis=np.linalg.svd(patch-center,full_matrices=False)
            normal=basis[2]
            best=np.abs(remaining@normal-center@normal)<distance
        patch=remaining[best]
        remaining=remaining[~best]
        # Narrow edges cannot justify a broad planar wall.
        coordinates=(patch-center)@basis[:2].T
        span=np.quantile(coordinates,.98,axis=0)-np.quantile(coordinates,.02,axis=0)
        if np.min(span)<diagonal*.09:
            continue
        if normal[np.argmax(np.abs(normal))]<0:
            normal=-normal
        hull=ConvexHull(coordinates)
        outline=center+coordinates[hull.vertices]@basis[:2]
        vertical=abs(normal[1])<.3
        horizontal=abs(normal[1])>.85
        planes.append({"id":len(planes)+1,"normal":normal.tolist(),"offset":float(center@normal),
                       "center":center.tolist(),"outline":outline.tolist(),"support":len(patch),
                       "rms":float(np.sqrt(np.mean((patch@normal-center@normal)**2))),
                       "orientation":"vertical patch" if vertical else "horizontal patch" if horizontal else "inclined patch",
                       "_points":patch})
    return planes,distance


def supported_junctions(planes, distance):
    junctions=[]
    for i,a in enumerate(planes):
        for b in planes[:i]:
            n1,n2=np.asarray(a["normal"]),np.asarray(b["normal"])
            cosine=float(np.clip(abs(n1@n2),0,1))
            angle=float(np.degrees(np.arccos(cosine)))
            if angle<65:
                continue
            direction=np.cross(n1,n2);direction/=np.linalg.norm(direction)
            origin=np.linalg.solve(np.vstack([n1,n2,direction]),[a["offset"],b["offset"],0.])
            first,second=a["_points"],b["_points"]
            ta=(first-origin)@direction;tb=(second-origin)@direction
            low=max(np.quantile(ta,.02),np.quantile(tb,.02))
            high=min(np.quantile(ta,.98),np.quantile(tb,.98))
            if high-low<distance*12:
                continue
            values=np.linspace(low,high,80)
            samples=origin+values[:,None]*direction
            # Mathematical intersections outside observed patches are rejected.
            valid=(cKDTree(first).query(samples)[0]<distance*4)&(cKDTree(second).query(samples)[0]<distance*4)
            indices=np.flatnonzero(valid)
            if len(indices)<8:
                continue
            # Do not bridge gaps between separately observed edge segments.
            groups=np.split(indices,np.flatnonzero(np.diff(indices)>1)+1)
            group=max(groups,key=len)
            if len(group)<8:
                continue
            start,end=samples[group[0]],samples[group[-1]]
            junctions.append({"planes":[a["id"],b["id"]],"angle_deg":angle,
                              "start":start.tolist(),"end":end.tolist(),"support_samples":len(group),
                              "kind":"observed surface junction",
                              "limitation":"A supported planar intersection, not proof of a structural wall or a separate room."})
    return junctions


def camera_turns(cameras):
    turns=[]
    ordered=sorted(cameras,key=lambda c:c.name)
    for a,b in zip(ordered,ordered[1:]):
        angle=float(np.degrees(Rotation.from_matrix(b.R@a.R.T).magnitude()))
        if angle>=15:
            turns.append({"from":a.name,"to":b.name,"angle_deg":angle,
                          "kind":"tracked camera direction change"})
    return turns


def analyze_layout(model_dir: Path, run_dir: Path, progress):
    mesh=trimesh.load(model_dir / "mesh.ply",force="mesh",process=False)
    progress(5,"Finding broad planar surfaces in observed geometry")
    cloud=trimesh.load(model_dir / "point-cloud.ply") if (model_dir / "point-cloud.ply").exists() else mesh
    planes,distance=extract_planes(cloud.vertices)
    progress(70,"Checking whether neighboring surfaces really meet")
    junctions=supported_junctions(planes,distance)
    cameras,_,_=registered_views(model_dir,run_dir)
    for plane in planes:
        del plane["_points"]
    artifact="layout-versions/"+str(uuid4())
    summary={"artifact_dir":artifact,"mesh_sha256":mesh_fingerprint(mesh),"planes":planes,
             "junctions":junctions,"camera_turns":camera_turns(cameras),"distance_tolerance":distance,
             "unit":"reconstruction units","orientation":"relative camera-path frame; no measured gravity",
             "limitation":"Only supported surface junctions are shown. Furniture may also form planar patches. Turns in the camera path are tracking evidence, not room corners. Missing walls and doorway separations are not completed; no metric floor plan or room count is inferred."}
    write_json(model_dir / artifact / "manifest.json",summary)
    write_json(model_dir / "layout/manifest.json",summary)
    progress(100,"Observed patches, junctions and direction changes saved")
    return summary

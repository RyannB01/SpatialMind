"""Explicit tetrahedral domains, independent from inferred surface geometry."""
import hashlib
import itertools
import json
from pathlib import Path
from uuid import uuid4

import numpy as np
import trimesh

from .materials import CLASSES,mesh_fingerprint
from .storage import write_json

MAX_NODES=4000
MAX_TETS=15000


def validate_domain(nodes,tets,labels):
    nodes=np.asarray(nodes,dtype=float)
    raw=np.asarray(tets)
    if nodes.ndim!=2 or nodes.shape[1]!=3 or not (4<=len(nodes)<=MAX_NODES) or not np.isfinite(nodes).all():
        raise ValueError("Solid nodes require 4–4000 finite XYZ coordinates in meters")
    if raw.ndim!=2 or raw.shape[1]!=4 or not (1<=len(raw)<=MAX_TETS) or raw.dtype.kind not in 'iu':
        raise ValueError("Solid connectivity requires 1–15000 integer tetrahedra")
    tets=raw.astype(np.int64)
    if tets.min()<0 or tets.max()>=len(nodes) or np.any(np.diff(np.sort(tets,axis=1),axis=1)==0):
        raise ValueError("Invalid solid node indices")
    if len(np.unique(np.sort(tets,axis=1),axis=0))!=len(tets):
        raise ValueError("Duplicate solid elements would double mass and stiffness")
    faces=np.concatenate([tets[:,indices] for indices in ([0,1,2],[0,1,3],[0,2,3],[1,2,3])])
    if np.any(np.unique(np.sort(faces,axis=1),axis=0,return_counts=True)[1]>2):
        raise ValueError("Non-manifold solid faces have more than two incident elements")
    labels=np.asarray(labels)
    if labels.shape!=(len(tets),) or labels.dtype.kind not in 'iu' or labels.min()<0 or labels.max()>=len(CLASSES):
        raise ValueError("One canonical material ID is required per tetrahedron")
    if not np.any(labels):
        raise ValueError("A solid domain needs explicitly assigned material properties")
    if len(np.unique(tets))!=len(nodes):
        raise ValueError("Solid domain contains unused nodes")
    points=nodes[tets];edges=points[:,1:]-points[:,:1]
    determinants=np.linalg.det(edges)
    longest=np.max(np.linalg.norm(points[:,:,None,:]-points[:,None,:,:],axis=-1),axis=(1,2))
    if np.any(np.abs(determinants)<np.maximum(longest**3*1e-10,1e-18)):
        raise ValueError("Degenerate or severely slivered solid elements")
    negative=determinants<0
    tets[negative,2],tets[negative,3]=tets[negative,3].copy(),tets[negative,2].copy()
    return nodes,tets,labels.astype(np.uint8)


def domain_fingerprint(nodes,tets,labels):
    return hashlib.sha256(np.asarray(nodes,dtype='<f8').tobytes()+np.asarray(tets,dtype='<i8').tobytes()+np.asarray(labels,np.uint8).tobytes()).hexdigest()


def box_domain(boxes,spacing):
    """Conforming global grid and six Freudenthal tetrahedra per occupied cell.

    Box boundaries are explicit grid planes. Overlaps with the same material
    form a union; conflicting volume materials are rejected. Coincident nodes
    are perfectly bonded, an explicit assumption rather than inferred joints.
    """
    if not boxes or not (.1<=spacing<=1):
        raise ValueError("Explicit solid boxes and cell spacing 0.1–1 m are required")
    bounds=[];ids=[]
    for box in boxes:
        center,size=np.asarray(box['center'],float),np.asarray(box['size'],float)
        if center.shape!=(3,) or size.shape!=(3,) or not np.isfinite(np.r_[center,size]).all() or np.any(size<=0):
            raise ValueError("Invalid solid box geometry")
        bounds.append([center-size/2,center+size/2]);ids.append(CLASSES.index(box['material']))
    bounds=np.asarray(bounds);axes=[]
    for axis in range(3):
        low=float(bounds[:,0,axis].min());high=float(bounds[:,1,axis].max())
        regular=np.linspace(low,high,max(1,int(np.ceil((high-low)/spacing)))+1)
        axes.append(np.unique(np.round(np.r_[regular,bounds[:,:,axis].ravel()],10)))
    if np.prod([len(a)-1 for a in axes])>250000:
        raise ValueError("Solid grid exceeds the PC budget; increase cell spacing")
    nodes=[];cells=[];materials=[];lookup={}
    def node(index):
        if index not in lookup:
            lookup[index]=len(nodes);nodes.append([axes[a][index[a]] for a in range(3)])
        return lookup[index]
    for index in itertools.product(*[range(len(a)-1) for a in axes]):
        center=np.array([(axes[a][i]+axes[a][i+1])/2 for a,i in enumerate(index)])
        inside=np.all(center>=bounds[:,0]-1e-10,axis=1)&np.all(center<=bounds[:,1]+1e-10,axis=1)
        assigned={ids[i] for i in np.flatnonzero(inside)}
        if not assigned:continue
        if len(assigned)>1:raise ValueError("Overlapping solids have conflicting material assignments")
        material=assigned.pop()
        for order in itertools.permutations(range(3)):
            corner=np.asarray(index);tet=[node(tuple(corner))]
            for axis in order:
                corner=corner.copy();corner[axis]+=1;tet.append(node(tuple(corner)))
            cells.append(tet);materials.append(material)
        if len(nodes)>MAX_NODES or len(cells)>MAX_TETS:
            raise ValueError("Solid domain exceeds the PC budget; increase cell spacing")
    return validate_domain(nodes,np.asarray(cells,np.int64),np.asarray(materials,np.uint8))


def save_domain(model_dir,nodes,tets,labels,calibration,provenance):
    nodes,tets,labels=validate_domain(nodes,tets,labels)
    mesh=trimesh.load(model_dir/'mesh.ply',force='mesh',process=False)
    fingerprint=mesh_fingerprint(mesh)
    if calibration['mesh_sha256']!=fingerprint:
        raise ValueError("Solid domain needs calibration matching the current surface mesh")
    scale=calibration['meters_per_unit']
    if not np.isfinite(scale) or scale<=0:raise ValueError('Invalid solid-domain scale')
    bounds=mesh.bounds*scale;tolerance=max(np.linalg.norm(mesh.extents)*scale*.01,1e-6)
    if np.any(nodes.min(0)<bounds[0]-tolerance) or np.any(nodes.max(0)>bounds[1]+tolerance):
        raise ValueError('Metric solid nodes must be registered inside the model envelope')
    artifact='solid-versions/'+str(uuid4());target=model_dir/artifact;target.mkdir(parents=True)
    np.savez_compressed(target/'domain.npz',nodes_m=nodes,tets=tets,labels=labels)
    summary={'artifact_dir':artifact,'mesh_sha256':fingerprint,'domain_sha256':domain_fingerprint(nodes,tets,labels),
             'calibration':json.loads(json.dumps(calibration)),'nodes':len(nodes),'elements':len(tets),'provenance':provenance,
             'material_source':'explicit solid assignments; no concealed structure inferred from pixels',
             'limitation':'Linear solid-domain reference model. Surface appearance, assumed joints and proxy thickness do not establish actual building structure or material properties.'}
    write_json(target/'manifest.json',summary);write_json(model_dir/'solid/manifest.json',summary)
    return summary


def proxy_domain(model_dir:Path,spacing:float,progress,*,layout_snapshot=None,calibration_snapshot=None):
    layout=layout_snapshot or json.loads((model_dir/'room-layout.json').read_text())
    calibration=calibration_snapshot or json.loads((model_dir/'calibration.json').read_text())
    scale=calibration['meters_per_unit'];boxes=[]
    for box in layout.get('solid_boxes',[]):
        boxes.append({**box,'center':(np.asarray(box['center'])*scale).tolist(),'size':(np.asarray(box['size'])*scale).tolist()})
    progress(10,'Meshing explicitly defined floor and wall solids')
    nodes,tets,labels=box_domain(boxes,spacing)
    progress(90,'Saving solid assignments and assumed connections')
    return save_domain(model_dir,nodes,tets,labels,calibration,
                       {'source':'authored proxy envelope','cell_size_m':spacing,'joints':'perfect bonding at exactly coincident grid nodes','geometry_source_model':layout['source_model']})

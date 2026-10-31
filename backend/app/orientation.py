"""Correct a saved scan's vertical sign while retaining semantic face identities."""
import json
import shutil
from pathlib import Path
from uuid import uuid4

import numpy as np
import trimesh

from .materials import export_labeled_mesh, mesh_fingerprint, registered_views
from .layout import analyze_layout
from .reconstruction import _export_surface_with_points_glb
from .storage import write_json


def correct_upright(model_dir: Path, run_dir: Path):
    cameras,old_transform,_=registered_views(model_dir,run_dir)
    source_up=np.median([-camera.R[1] for camera in cameras],axis=0)
    source_up/=np.linalg.norm(source_up)
    display_up=old_transform[:3,:3]@source_up
    if display_up[1]>=0:
        return {"changed":False,"camera_up_alignment":float(display_up[1])}
    if any((model_dir / name).exists() for name in ["calibration.json","texture/manifest.json","simulations"]):
        raise ValueError("Reorientation of calibrated, textured or simulated scans needs a separate migration")
    mesh=trimesh.load(model_dir / "mesh.ply",force="mesh",process=False)
    cloud=trimesh.load(model_dir / "point-cloud.ply")
    previous_hash=mesh_fingerprint(mesh)
    for kind in ["materials","objects"]:
        pointer=model_dir / kind / "manifest.json"
        if pointer.exists():
            manifest=json.loads(pointer.read_text())
            artifact=(model_dir / manifest["artifact_dir"]).resolve()
            if not artifact.is_relative_to(model_dir.resolve()) or not artifact.is_dir() or manifest["mesh_sha256"]!=previous_hash:
                raise ValueError("Semantic artifact does not match the original mesh")
    backup=model_dir / "geometry-versions" / str(uuid4());backup.mkdir(parents=True)
    for name in ["mesh.ply","mesh.obj","model.glb","point-cloud.ply","reconstruction.json"]:
        if (model_dir / name).exists():
            shutil.copy2(model_dir / name,backup / name)
    delta=np.eye(4);delta[1,1]=-1;delta[2,2]=-1
    delta[1,3]=float(np.quantile(cloud.vertices[:,1],.98))
    mesh.apply_transform(delta);cloud.apply_transform(delta)
    # Float32 PLY round-trip establishes the same geometry fingerprint readers use.
    mesh.export(model_dir / "mesh.ply");mesh=trimesh.load(model_dir / "mesh.ply",force="mesh",process=False)
    mesh.export(model_dir / "mesh.obj");cloud.export(model_dir / "point-cloud.ply")
    _export_surface_with_points_glb(mesh,cloud,model_dir / "model.glb")
    new_hash=mesh_fingerprint(mesh)
    for kind in ["materials","objects"]:
        pointer=model_dir / kind / "manifest.json"
        if not pointer.exists():
            continue
        manifest=json.loads(pointer.read_text());old_root=(model_dir / manifest["artifact_dir"]).resolve()
        if not old_root.is_relative_to(model_dir.resolve()) or manifest["mesh_sha256"]!=previous_hash:
            raise ValueError("Semantic artifact does not match the original mesh")
        artifact=f"{kind[:-1] if kind=='objects' else 'material'}-versions/"+str(uuid4())
        target=model_dir / artifact;shutil.copytree(old_root,target)
        labels=np.load(target / "faces.npz")
        if kind=="materials":
            export_labeled_mesh(mesh,labels["labels"],target / "labeled.glb")
        else:
            for obj in manifest["objects"]:
                face_ids=np.flatnonzero(labels["instances"]==obj["id"])
                points=mesh.vertices[np.unique(mesh.faces[face_ids])]
                obj["observed_bounds"]=[points.min(0).tolist(),points.max(0).tolist()]
            neutral=mesh.copy();neutral.visual=trimesh.visual.ColorVisuals(mesh=neutral,face_colors=[190,190,190,255]);neutral.export(target / "neutral.glb")
        manifest.update(artifact_dir=artifact,mesh_sha256=new_hash,orientation_parent=previous_hash)
        write_json(target / "manifest.json",manifest);write_json(pointer,manifest)
    metadata=json.loads((model_dir / "reconstruction.json").read_text())
    frame=metadata["spatial_frame"]
    frame.update(source_to_world=(delta@old_transform).tolist(),
                 upright_source="median registered camera image-up; vertical sign correction",
                 camera_up_alignment=float(-display_up[1]))
    metadata["orientation_correction"]={"geometry_backup":str(backup.relative_to(model_dir)).replace('\\','/'),
                                         "previous_mesh_sha256":previous_hash,"mesh_sha256":new_hash,
                                         "transform":delta.tolist(),"reason":"Camera image-up contradicted the inferred vertical sign"}
    write_json(model_dir / "reconstruction.json",metadata)
    analyze_layout(model_dir,run_dir,lambda *args:None)
    return {"changed":True,"camera_up_alignment":float(-display_up[1]),"mesh_sha256":new_hash}

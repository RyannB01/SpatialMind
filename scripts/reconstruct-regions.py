"""Recover additional tracked regions without pretending their frames are aligned."""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path
from uuid import uuid4

import numpy as np
import trimesh
from scipy.spatial import cKDTree

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "backend"))
from app.reconstruction import (_run,_read_registered_image_names,_read_camera_centers,_read_camera_up_vectors,
    _spatial_frame_from_camera_path,_remove_dense_outliers,_transform_point_cloud,
    _trim_mesh_to_observed_support,_export_point_cloud_glb,MIN_CAMERA_PARALLAX_RATIO,MIN_DENSE_POINT_CLOUD_POINTS)
from app.storage import write_json


def reconstruct_regions(scan_id):
    source=ROOT / "backend/runs" / scan_id
    parent=ROOT / "backend/models" / scan_id
    if source.resolve().parent!=(ROOT / "backend/runs").resolve() or not parent.is_dir():
        raise ValueError("Invalid scan")
    meta=json.loads((parent / "reconstruction.json").read_text())
    sparse=source / ("sparse-recovery" if meta["matching_strategy"]=="detailed-sequential-plus-exhaustive-recovery" else "sparse")
    colmap=str(Path(os.environ["SPATIALMIND_TOOL_ROOT"]) / "colmap-cuda/COLMAP.bat")
    regions=[]
    for component in sorted(sparse.iterdir()):
        if not component.is_dir() or component.name==str(meta["selected_component"]):
            continue
        names=sorted(_read_registered_image_names(component / "images.bin"))
        if len(names)<8:
            continue
        region_id=str(uuid4())
        run=ROOT / "backend/runs" / region_id; output=ROOT / "backend/models" / region_id
        run.mkdir();output.mkdir()
        entry={"model_id":region_id,"component":component.name,"registered_views":len(names),
               "first_view":names[0],"last_view":names[-1],"status":"processing"}
        regions.append(entry)
        try:
            _run([colmap,"model_converter","--input_path",str(component),"--output_path",str(output / "sparse.ply"),"--output_type","PLY"],root=ROOT,label="Region sparse export")
            sparse_cloud=trimesh.load(output / "sparse.ply")
            frame,transform=_spatial_frame_from_camera_path(_read_camera_centers(component / "images.bin"),sparse_cloud,_read_camera_up_vectors(component / "images.bin"))
            entry["parallax_ratio"]=frame["parallax_ratio"]
            if frame["parallax_ratio"]<MIN_CAMERA_PARALLAX_RATIO:
                entry.update(status="insufficient_depth",reason="Insufficient measured camera baseline; image evidence retained")
                continue
            for folder_name in ["images","source-images"]:
                target=run / folder_name;target.mkdir()
                for name in names:
                    shutil.copy2(source / folder_name / name,target / name)
            shutil.copytree(component,run / "sparse" / component.name)
            dense=run / "dense"
            print(f'Region {component.name}: dense reconstruction from {len(names)} verified views',flush=True)
            _run([colmap,"image_undistorter","--image_path",str(run / "source-images"),"--input_path",str(component),"--output_path",str(dense),"--output_type","COLMAP","--max_image_size","768"],root=ROOT,label="Region undistortion")
            _run([colmap,"patch_match_stereo","--workspace_path",str(dense),"--workspace_format","COLMAP","--PatchMatchStereo.gpu_index","0","--PatchMatchStereo.max_image_size","768","--PatchMatchStereo.num_iterations","4","--PatchMatchStereo.geom_consistency","true"],root=ROOT,label="Region dense depth")
            _run([colmap,"stereo_fusion","--workspace_path",str(dense),"--workspace_format","COLMAP","--output_path",str(dense / "fused.ply"),"--StereoFusion.min_num_pixels","2"],root=ROOT,label="Region depth fusion")
            raw=_remove_dense_outliers(trimesh.load(dense / "fused.ply"))
            if len(raw.vertices)<MIN_DENSE_POINT_CLOUD_POINTS:
                raise ValueError("Too few supported dense points")
            cloud=_transform_point_cloud(raw,transform);cloud.export(output / "point-cloud.ply")
            _run([colmap,"poisson_mesher","--input_path",str(dense / "fused.ply"),"--output_path",str(output / "mesh.ply"),"--PoissonMeshing.depth","9"],root=ROOT,label="Region surface mesh")
            mesh=_trim_mesh_to_observed_support(trimesh.load(output / "mesh.ply",force="mesh"),raw)
            if mesh is None or len(mesh.faces)<100:
                (output / "mesh.ply").rename(output / "unsupported-mesh.ply")
                neutral=trimesh.points.PointCloud(cloud.vertices,colors=np.tile([190,190,190,255],(len(cloud.vertices),1)))
                _export_point_cloud_glb(neutral,output / "model.glb")
                representation="point-cloud";vertices=0;faces=0
            else:
                _,nearest=cKDTree(raw.vertices).query(mesh.vertices);mesh.visual.vertex_colors=raw.colors[nearest]
                mesh.apply_transform(transform);mesh.export(output / "mesh.ply");mesh.export(output / "mesh.obj")
                neutral=mesh.copy();neutral.visual=trimesh.visual.ColorVisuals(mesh=neutral,face_colors=[190,190,190,255]);neutral.export(output / "model.glb")
                representation="surface-mesh";vertices=len(mesh.vertices);faces=len(mesh.faces)
            evidence={"registered_views":len(names),"registration_ratio":1.,"analysis_recommended":False,
                      "guidance":"Separate tracked region only. Its placement and scale relative to the main region are unverified."}
            metadata={"parent_scan":scan_id,"representation":representation,"geometry_quality":"surface-mesh" if faces else "dense-point-cloud",
                      "geometry_source":"dense-depth-fusion and supported Poisson mesh","quality":"full",
                      "selected_component":component.name,"registered_views":len(names),"frame_count":len(names),
                      "point_count":len(cloud.vertices),"mesh_faces":faces,"mesh_vertices":vertices,
                      "capture_evidence":evidence,"spatial_frame":frame,"neutral_geometry":True}
            write_json(output / "reconstruction.json",metadata)
            entry.update(status="complete" if faces else "complete-points",point_count=len(cloud.vertices),mesh_faces=faces,representation=representation)
            print(json.dumps(entry),flush=True)
        except Exception as error:
            entry.update(status="failed",reason=str(error))
            print(json.dumps(entry),flush=True)
        finally:
            write_json(parent / "regions/manifest.json",{"regions":regions,"limitation":"Separate local coordinate systems. These regions cannot be merged into a measured room without common tracking or reference measurements."})
    return regions


if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("scan_id");args=parser.parse_args()
    print(json.dumps(reconstruct_regions(args.scan_id),indent=2))

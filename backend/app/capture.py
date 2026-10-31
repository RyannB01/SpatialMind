"""Import genuine timestamped RGB-D/pose packages without synthesized sensor data."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import numpy as np
import trimesh
import cv2
from PIL import Image

from .storage import write_json
from .sensor_sync import synchronize_capture


def ingest_rgbd(package: Path, destination: Path, max_bytes=1024*1024*1024):
    """Manifest: intrinsics, depth_unit_m, frames[{rgb,depth,timestamp_s,camera_to_world}].

    Optical camera axes must be x-right, y-down, z-forward; world must be Y-up,
    metric. Poses must be supplied by a real tracking SDK. Depth is uint16 PNG.
    The importer builds observed depth-grid triangles, dropping depth discontinuities.
    It does not claim to implement ARKit/ARCore itself or to infer device motion.
    """
    with zipfile.ZipFile(package) as archive:
        entries=archive.infolist()
        if len(entries)>10000 or sum(x.file_size for x in entries)>max_bytes:
            raise ValueError("Capture archive exceeds expanded-data limit")
        for entry in entries:
            if entry.filename.startswith(("/","\\")) or ".." in Path(entry.filename.replace("\\","/")).parts:
                raise ValueError("Archive contains an unsafe path")
        if archive.getinfo("manifest.json").file_size>8*1024*1024:
            raise ValueError("Capture manifest exceeds 8 MB limit")
        manifest=json.loads(archive.read("manifest.json"))
        if manifest.get("schema")=="spatialmind-rgbd/v2":
            manifest=synchronize_capture(manifest)
        if manifest.get("schema")!="spatialmind-rgbd/v1" or manifest.get("world_axes")!="Y-up" or manifest.get("pose_source") not in {"ARKit","ARCore","Record3D","measured"}:
            raise ValueError("Supply a genuine spatialmind-rgbd/v1 package with declared Y-up tracked poses")
        intrinsics=manifest["intrinsics"]
        fx,fy,cx,cy=[float(intrinsics[k]) for k in ["fx","fy","cx","cy"]]
        unit=float(manifest["depth_unit_m"])
        if not np.isfinite([fx,fy,cx,cy,unit]).all() or fx<=0 or fy<=0 or unit<=0:
            raise ValueError("Invalid depth units or camera intrinsics")
        distortion=np.asarray(intrinsics.get("distortion_coeffs",[0,0,0,0,0]),dtype=float)
        if distortion.shape!=(5,) or not np.isfinite(distortion).all():
            raise ValueError("Distortion coefficients must be five finite OpenCV radial/tangential values")
        K=np.array([[fx,0,cx],[0,fy,cy],[0,0,1.]])
        destination.mkdir(parents=True,exist_ok=True)
        pixels=destination / "capture-frames"
        pixels.mkdir(exist_ok=True)
        vertices=[]; faces=[]; colors=[]; count=0; previous=-np.inf
        frames=manifest["frames"]
        if not 2<=len(frames)<=120:
            raise ValueError("Provide 2–120 synchronized RGB-D frames")
        for frame_index,frame in enumerate(frames):
            timestamp=float(frame["timestamp_s"])
            pose=np.asarray(frame["camera_to_world"],dtype=float)
            if not np.isfinite(timestamp) or timestamp<=previous:
                raise ValueError("Frame timestamps must be finite and strictly increasing")
            previous=timestamp
            if pose.shape!=(4,4) or not np.isfinite(pose).all() or not np.allclose(pose[3],[0,0,0,1]) or not np.allclose(pose[:3,:3].T@pose[:3,:3],np.eye(3),atol=1e-3) or np.linalg.det(pose[:3,:3])<.99:
                raise ValueError("Camera pose must be a finite rigid transform")
            image=Image.open(archive.open(frame["rgb"])).convert("RGB")
            if image.width*image.height>16*1024*1024:
                raise ValueError("Camera image exceeds the 16-megapixel processing budget")
            depth=np.asarray(Image.open(archive.open(frame["depth"])))
            if depth.shape!=(image.height,image.width) or depth.dtype!=np.uint16:
                raise ValueError("Depth must be a uint16 PNG registered to RGB at identical dimensions")
            if np.any(distortion):
                # Registered RGB/depth share a pixel grid. Warp both with the
                # same optical map, preserving nearest measured depth samples.
                map_x,map_y=cv2.initUndistortRectifyMap(K,distortion,None,K,(image.width,image.height),cv2.CV_32FC1)
                rgb=cv2.remap(np.asarray(image),map_x,map_y,cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
                depth=cv2.remap(depth,map_x,map_y,cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT,borderValue=0)
                image=Image.fromarray(rgb)
            image.save(pixels / f"rgb-{frame_index:04d}.png")
            # Keep bounded observed geometry rather than a full-resolution duplicate per frame.
            stride=max(1,int(np.ceil(max(depth.shape)/96)))
            y,x=np.mgrid[0:image.height:stride,0:image.width:stride]
            z=depth[::stride,::stride]*unit
            valid=(z>.1)&(z<20)
            points=np.stack([(x-cx)*z/fx,(y-cy)*z/fy,z],axis=-1).reshape(-1,3)
            world=trimesh.transform_points(points,pose)
            h,w=z.shape
            a=np.arange(h*w).reshape(h,w)[:-1,:-1].ravel()
            candidates=np.concatenate([np.stack([a,a+1,a+w],axis=1),np.stack([a+1,a+w+1,a+w],axis=1)])
            zflat=z.ravel(); ok=valid.ravel()
            good=ok[candidates].all(axis=1)&((np.max(zflat[candidates],axis=1)-np.min(zflat[candidates],axis=1))<.08)
            vertices.append(world); faces.append(candidates[good]+count)
            colors.append(np.asarray(image)[::stride,::stride].reshape(-1,3)); count+=len(points)
            if count>1200000:
                raise ValueError("Observed geometry exceeds package budget")
        mesh=trimesh.Trimesh(vertices=np.concatenate(vertices),faces=np.concatenate(faces),process=False)
        mesh.visual.vertex_colors=np.concatenate(colors)
        mesh.remove_unreferenced_vertices()
        if not len(mesh.faces):
            raise ValueError("Depth frames contain no connected observed surfaces")
        destination.mkdir(parents=True,exist_ok=True)
        mesh.export(destination / "mesh.ply"); mesh.export(destination / "mesh.obj"); mesh.export(destination / "model.glb")
        trimesh.points.PointCloud(mesh.vertices,colors=mesh.visual.vertex_colors).export(destination / "point-cloud.ply")
        evidence={"registered_views":len(frames),"frame_count":len(frames),"registration_ratio":1,
                  "analysis_recommended":False,"guidance":"Tracked RGB-D package: external pose quality is not independently verified."}
        metadata={"representation":"surface-mesh","geometry_source":"observed registered RGB-D grids",
                  "capture_evidence":evidence,"mesh_faces":len(mesh.faces),"mesh_vertices":len(mesh.vertices),
                  "spatial_frame":{"applied":True,"source_to_world":np.eye(4).tolist(),"source":"external metric Y-up device poses"}}
        if "sync_evidence" in manifest:
            metadata["sync_evidence"]=manifest["sync_evidence"]
        write_json(destination / "reconstruction.json",metadata)
        # Consumer views use the saved PNGs, so the image and pinhole calibration
        # remain consistent after optical correction. Raw stream provenance stays.
        if np.any(distortion):
            manifest={**manifest,"intrinsics":{**intrinsics,"distortion_coeffs":[0,0,0,0,0]},
                      "optical_preprocessing":{"source_distortion_coeffs":distortion.tolist(),
                                               "rgb_sampling":"bilinear","depth_sampling":"nearest measured pixel", "intrinsic_matrix":K.tolist()}}
            metadata["optical_preprocessing"]=manifest["optical_preprocessing"]
            write_json(destination / "reconstruction.json",metadata)
        write_json(destination / "capture.json",manifest)
        return metadata

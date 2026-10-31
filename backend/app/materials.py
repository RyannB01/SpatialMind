"""Learned pixel materials, calibrated visibility projection and multi-view fusion."""
from __future__ import annotations

import hashlib
import json
import os
import struct
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import numpy as np
import trimesh
from PIL import Image

from .storage import write_json

CHECKPOINT = "AllanK24/segformer-b5-finetuned-apple-dms-v2-run1"
REVISION = "668c2c1931a7b039f447e85bfb03d51af948f142"
CLASSES = ["unknown", "drywall", "glass", "concrete", "wood", "metal", "plaster", "brick", "fabric", "plastic", "stone", "tile"]
COLORS = [[115,115,125],[236,218,167],[62,142,227],[147,147,147],[172,85,29],[64,69,75],
          [227,209,191],[178,70,54],[163,112,201],[93,193,169],[156,139,120],[230,171,181]]
# A painted/plastered surface does not establish drywall or the hidden substrate.
LABEL_MAP = {"drywall":1,"gypsum board":1,"glass":2,"concrete":3,"wood":4,"metal":5,
             "paint/plaster/enamel":6,"plaster":6,"brickwork":7,"fabric/cloth":8,
             "carpet/rug":8,"plastic, clear":9,"plastic, non-clear":9,
             "stone, natural":10,"stone, polished":10,"engineered stone":10,"tile":11}
LABEL_MAP.update({name:i for i,name in enumerate(CLASSES)})


@dataclass
class Camera:
    name: str
    width: int
    height: int
    K: np.ndarray
    R: np.ndarray
    t: np.ndarray


def _read(stream, fmt):
    size = struct.calcsize("<" + fmt)
    raw = stream.read(size)
    if len(raw) != size:
        raise ValueError("Truncated COLMAP camera file")
    return struct.unpack("<" + fmt, raw)


def read_colmap_cameras(sparse: Path) -> list[Camera]:
    """Read the UNDISTORTED dense workspace; reject distorted camera models."""
    intrinsics = {}
    with (sparse / "cameras.bin").open("rb") as stream:
        for _ in range(_read(stream, "Q")[0]):
            camera_id, model, width, height = _read(stream, "iiQQ")
            if model == 1:  # PINHOLE
                fx, fy, cx, cy = _read(stream, "dddd")
            elif model == 0:  # SIMPLE_PINHOLE
                fx, cx, cy = _read(stream, "ddd")
                fy = fx
            else:
                raise ValueError("Materials require COLMAP's undistorted PINHOLE cameras")
            intrinsics[camera_id] = (width, height, np.array([[fx,0,cx],[0,fy,cy],[0,0,1.]]))
    from .reconstruction import _qvec_to_rotation_matrix
    cameras = []
    with (sparse / "images.bin").open("rb") as stream:
        for _ in range(_read(stream, "Q")[0]):
            row = _read(stream, "idddddddi")
            name = bytearray()
            while True:
                char = stream.read(1)
                if not char:
                    raise ValueError("Truncated COLMAP image name")
                if char == b"\0":
                    break
                name.extend(char)
            count = _read(stream, "Q")[0]
            stream.seek(24 * count, 1)
            width, height, K = intrinsics[row[8]]
            cameras.append(Camera(name.decode("utf-8"), width, height, K,
                                  _qvec_to_rotation_matrix(np.array(row[1:5])), np.array(row[5:8])))
    return cameras


def mesh_fingerprint(mesh: trimesh.Trimesh) -> str:
    return hashlib.sha256(np.asarray(mesh.vertices, dtype="<f8").tobytes() +
                          np.asarray(mesh.faces, dtype="<i8").tobytes()).hexdigest()


class Segmenter:
    def __init__(self, cache: Path, checkpoint=CHECKPOINT, revision=REVISION):
        import torch
        from transformers import AutoImageProcessor, SegformerForSemanticSegmentation
        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        torch.set_num_threads(min(4, os.cpu_count() or 1))
        self.processor = AutoImageProcessor.from_pretrained(checkpoint, revision=revision, cache_dir=str(cache), trust_remote_code=False)
        self.model = SegformerForSemanticSegmentation.from_pretrained(checkpoint, revision=revision, cache_dir=str(cache), trust_remote_code=False).to(self.device).eval()
        self.mapping = {int(k): LABEL_MAP.get(str(v).lower(),0) for k,v in self.model.config.id2label.items()}

    def predict(self, image: Image.Image, threshold=0.6):
        torch = self.torch
        with torch.inference_mode():
            inputs = self.processor(images=image.convert("RGB"), return_tensors="pt").to(self.device)
            logits = self.model(**inputs).logits
            # Resize logits before argmax; preserve pixel registration to the calibrated image.
            logits = torch.nn.functional.interpolate(logits, size=(image.height,image.width), mode="bilinear", align_corners=False)
            probabilities = logits.softmax(dim=1)
            confidence, source = probabilities.max(dim=1)
            source = source[0].cpu().numpy()
            confidence = confidence[0].cpu().numpy()
        labels = np.zeros(source.shape, dtype=np.uint8)
        for source_id, material_id in self.mapping.items():
            labels[source == source_id] = material_id
        labels[confidence < threshold] = 0
        return labels, confidence.astype(np.float32)


def project_visible_faces(mesh: trimesh.Trimesh, camera: Camera, source_to_world: np.ndarray,
                          labels: np.ndarray, confidence: np.ndarray):
    """Cast rays to face centroids; accept only the first surface on each ray.

    Trimesh ray queries are chunked to bound memory. Centroid sampling deliberately
    leaves boundary faces uncertain rather than assigning a label from a hidden wall.
    """
    world_to_source = np.linalg.inv(source_to_world)
    centers = trimesh.transform_points(mesh.triangles_center, world_to_source)
    points = centers @ camera.R.T + camera.t
    front = points[:,2] > 1e-8
    projected = points @ camera.K.T
    uv = projected[:,:2] / np.maximum(projected[:,2:3], 1e-8)
    in_view = front & (uv[:,0]>=0) & (uv[:,0]<camera.width) & (uv[:,1]>=0) & (uv[:,1]<camera.height)
    face_ids = np.flatnonzero(in_view)
    origin_source = -camera.R.T @ camera.t
    origin = trimesh.transform_points(origin_source[None,:], source_to_world)[0]
    from .ray_acceleration import intersector
    rays = intersector(mesh)
    visible = []
    # Small batches bound R-tree candidate arrays on fragmented room meshes.
    for start in range(0,len(face_ids),128):
        chunk = face_ids[start:start+128]
        directions = mesh.triangles_center[chunk] - origin
        directions /= np.maximum(np.linalg.norm(directions,axis=1,keepdims=True),1e-12)
        first = rays.intersects_first(np.repeat(origin[None,:],len(chunk),axis=0), directions)
        visible.extend(chunk[first == chunk].tolist())
    face_ids = np.array(visible,dtype=int)
    if not len(face_ids):
        return face_ids, np.array([],dtype=np.uint8), np.array([],dtype=np.float32)
    pixels = np.floor(uv[face_ids]).astype(int)
    # Pixel array must be at original camera resolution.
    if labels.shape != (camera.height,camera.width):
        raise ValueError("Segmentation dimensions do not match calibrated camera")
    return face_ids, labels[pixels[:,1],pixels[:,0]], confidence[pixels[:,1],pixels[:,0]]


def fuse_votes(votes: np.ndarray, observations: np.ndarray, min_views=2, agreement=0.65):
    winners = votes.argmax(axis=1).astype(np.uint8)
    support = votes[np.arange(len(votes)),winners]
    totals = votes.sum(axis=1)
    fractions = np.divide(support, totals, out=np.zeros_like(support), where=totals>0)
    winners[(observations < min_views) | (fractions < agreement)] = 0
    return winners, fractions.astype(np.float32)


def export_labeled_mesh(mesh, labels, destination: Path):
    scene = trimesh.Scene()
    for material_id, name in enumerate(CLASSES):
        subset = np.flatnonzero(labels == material_id)
        if not len(subset):
            continue
        part = mesh.submesh([subset],append=True)
        part.visual = trimesh.visual.ColorVisuals(mesh=part, face_colors=np.array(COLORS[material_id]+[255]))
        part.metadata = {"material_label":name,"source_face_indices":subset.tolist(),"semantic_id":material_id}
        scene.add_geometry(part, node_name=name, geom_name=name)
    scene.export(destination)


def registered_views(model_dir: Path, run_dir: Path):
    """Return original camera pixels and the exact geometry alignment for consumers."""
    metadata = json.loads((model_dir / "reconstruction.json").read_text())
    transform = metadata.get("spatial_frame",{}).get("source_to_world")
    if transform is None and metadata.get("spatial_frame",{}).get("applied"):
        # Recover exactly the upstream camera-path transform for older real scans.
        from .reconstruction import _read_camera_centers, _spatial_frame_from_camera_path
        component = str(metadata["selected_component"])
        raw_cloud = trimesh.load(model_dir / "sparse.ply")
        _, transform = _spatial_frame_from_camera_path(_read_camera_centers(run_dir / "sparse" / component / "images.bin"),raw_cloud)
        if transform is None:
            raise ValueError("Cannot recover this legacy mesh's camera alignment")
    transform = np.eye(4) if transform is None else np.asarray(transform)
    image_root = run_dir / "dense" / "images"
    if (model_dir / "capture.json").exists():
        capture = json.loads((model_dir / "capture.json").read_text())
        k = capture["intrinsics"]
        K = np.array([[k["fx"],0,k["cx"]],[0,k["fy"],k["cy"]],[0,0,1.]])
        image_root = model_dir / "capture-frames"
        cameras = []
        for i,frame in enumerate(capture["frames"]):
            pose = np.linalg.inv(np.asarray(frame["camera_to_world"]))
            image = Image.open(image_root / f"rgb-{i:04d}.png")
            cameras.append(Camera(f"rgb-{i:04d}.png",image.width,image.height,K,pose[:3,:3],pose[:3,3]))
    else:
        cameras = read_colmap_cameras(run_dir / "dense" / "sparse")
    return cameras, transform, image_root


def label_model(model_dir: Path, run_dir: Path, cache_dir: Path, progress, *, threshold=0.6,
                min_views=2, max_views=12, checkpoint=CHECKPOINT, revision=REVISION):
    mesh = trimesh.load(model_dir / "mesh.ply",force="mesh",process=False)
    if not len(mesh.faces):
        raise ValueError("Material labeling requires a surface mesh")
    cameras, transform, image_root = registered_views(model_dir,run_dir)
    cameras = [cameras[i] for i in np.unique(np.linspace(0,len(cameras)-1,min(max_views,len(cameras))).astype(int))]
    if len(cameras) < min_views:
        raise ValueError("Not enough calibrated views for material fusion")
    progress(5,"Loading learned material model")
    segmenter = Segmenter(cache_dir,checkpoint,revision)
    votes = np.zeros((len(mesh.faces),len(CLASSES)),dtype=np.float32)
    observations = np.zeros(len(mesh.faces),dtype=np.uint16)
    artifact_dir = "material-versions/" + str(uuid4())
    output = model_dir / artifact_dir
    output.mkdir(parents=True,exist_ok=True)
    for i,camera in enumerate(cameras):
        progress(10 + int(75*i/len(cameras)),f"Segmenting and projecting view {i+1}/{len(cameras)}")
        image = Image.open(image_root / camera.name).convert("RGB")
        labels, confidence = segmenter.predict(image,threshold)
        np.savez_compressed(output / (Path(camera.name).stem + ".npz"),labels=labels,confidence=confidence)
        Image.fromarray(np.asarray(COLORS,dtype=np.uint8)[labels]).save(output / (Path(camera.name).stem + "-mask.png"))
        faces, material_ids, weights = project_visible_faces(mesh,camera,transform,labels,confidence)
        valid = material_ids != 0
        np.add.at(votes,(faces[valid],material_ids[valid]),weights[valid])
        observations[faces[valid]] += 1
    labels, confidence = fuse_votes(votes,observations,min_views)
    np.savez_compressed(output / "faces.npz",labels=labels,confidence=confidence,observations=observations)
    export_labeled_mesh(mesh,labels,output / "labeled.glb")
    summary = {"checkpoint":checkpoint,"revision":revision,"device":segmenter.device,
               "artifact_dir":artifact_dir,
               "mesh_sha256":mesh_fingerprint(mesh),"classes":CLASSES,"colors":COLORS,
               "faces":len(labels),"views":len(cameras),"min_views":min_views,"pixel_threshold":threshold,
               "known_fraction":float(np.mean(labels!=0)),
               "labels_sha256":hashlib.sha256(labels.tobytes()).hexdigest(),
               "counts":{name:int(np.sum(labels==i)) for i,name in enumerate(CLASSES)},
               "limitation":"Surface appearance only. Paint/plaster is not inferred drywall. Unknown faces retain no assigned physics."}
    write_json(output / "manifest.json",summary)
    write_json(model_dir / "materials" / "manifest.json",summary)
    return summary

"""Observed object masks projected onto a scan; no invented object geometry."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import cv2
import numpy as np
import trimesh
from PIL import Image

from .materials import mesh_fingerprint, project_visible_faces, registered_views
from .storage import write_json


class ObjectSegmenter:
    def __init__(self, checkpoint: Path):
        config=(checkpoint.resolve().parent / ".ultralytics")
        (config / "Ultralytics").mkdir(parents=True,exist_ok=True)
        os.environ.setdefault("YOLO_CONFIG_DIR", str(config))
        from ultralytics import YOLO
        self.model = YOLO(str(checkpoint))
        if self.model.task != "segment":
            raise ValueError("A segmentation checkpoint is required for observed 3D objects")

    def predict(self, image: Image.Image, threshold: float):
        result = self.model(image, conf=threshold, imgsz=960, retina_masks=True,
                            device="cpu", verbose=False)[0]
        detections = []
        if result.masks is None:
            return detections
        for box, mask in zip(result.boxes, result.masks.data.cpu().numpy()):
            label = str(result.names[int(box.cls[0])])
            # A reflected person is not room furniture.
            if label == "person":
                continue
            if mask.shape != (image.height, image.width):
                raise ValueError("Object masks must match the original calibrated image")
            detections.append({"label": label, "confidence": float(box.conf[0]),
                               "box": box.xyxy[0].cpu().tolist(), "mask": mask > .5})
        return detections


def merge_observations(observations: list[dict], min_overlap=.25):
    """Merge same-class observations only through shared observed mesh faces.

    Disallow two detections from the same image in one track. This prevents a
    chair seen separately in one frame being collapsed into another chair.
    """
    parents = list(range(len(observations)))
    views = [{o["view"]} for o in observations]
    def root(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i
    candidates = []
    for i, a in enumerate(observations):
        for j in range(i):
            b = observations[j]
            if a["label"] != b["label"] or a["view"] == b["view"]:
                continue
            overlap = len(a["faces"] & b["faces"]) / max(1, min(len(a["faces"]), len(b["faces"])))
            if overlap >= min_overlap:
                candidates.append((overlap, i, j))
    for _, i, j in sorted(candidates, reverse=True):
        a, b = root(i), root(j)
        if a != b and not views[a].intersection(views[b]):
            parents[b] = a
            views[a].update(views[b])
    tracks = {}
    for i in range(len(observations)):
        tracks.setdefault(root(i), []).append(observations[i])
    return list(tracks.values())


def fuse_objects(mesh, observations, material_labels=None, min_views=2, min_faces=20):
    tracks = merge_observations(observations)
    candidates = []
    # Sparse dictionaries keep memory bounded as object instances increase.
    totals = np.zeros(len(mesh.faces))
    best = np.zeros(len(mesh.faces))
    winners = np.full(len(mesh.faces), -1, dtype=np.int32)
    for track in tracks:
        weights, support = {}, {}
        for o in track:
            for face in o["faces"]:
                weights[face] = weights.get(face, 0.) + o["confidence"]
                support[face] = support.get(face, 0) + 1
        ids = np.array([f for f in weights if support[f] >= min_views], dtype=int)
        scores = np.array([weights[f] for f in ids])
        candidate = len(candidates)
        candidates.append((track, ids))
        totals[ids] += scores
        take = scores > best[ids]
        winners[ids[take]] = candidate
        best[ids[take]] = scores[take]
    winners[np.divide(best, totals, out=np.zeros_like(best), where=totals>0) < .65] = -1
    labels = np.zeros(len(mesh.faces), dtype=np.uint16)
    objects = []
    for i, (track, _) in enumerate(candidates):
        faces = np.flatnonzero(winners == i)
        if len(faces) < min_faces:
            continue
        points = mesh.vertices[np.unique(mesh.faces[faces])]
        object_id = len(objects)+1
        labels[faces] = object_id
        materials = {}
        if material_labels is not None:
            from .materials import CLASSES
            materials = {CLASSES[int(k)]: int(n) for k, n in zip(*np.unique(material_labels[faces], return_counts=True))}
        objects.append({"id": object_id, "label": track[0]["label"],
                        "views": sorted({o["view"] for o in track}),
                        "confidence": float(np.mean([o["confidence"] for o in track])),
                        "faces": len(faces), "observed_bounds": [points.min(0).tolist(), points.max(0).tolist()],
                        "materials": materials})
    return labels, objects


def label_objects(model_dir: Path, run_dir: Path, checkpoint: Path, progress,
                  *, threshold=.5, max_views=24, predictor=None, publish=True):
    mesh = trimesh.load(model_dir / "mesh.ply", force="mesh", process=False)
    cameras, transform, image_root = registered_views(model_dir, run_dir)
    cameras = [cameras[i] for i in np.unique(np.linspace(0,len(cameras)-1,min(max_views,len(cameras))).astype(int))]
    progress(3, "Loading furniture and object segmentation model")
    predictor = predictor or ObjectSegmenter(checkpoint)
    artifact = "object-versions/" + str(uuid4())
    output = model_dir / artifact
    output.mkdir(parents=True)
    observations, detections = [], []
    for i, camera in enumerate(cameras):
        progress(8+int(80*i/len(cameras)), f"Locating observed objects in view {i+1}/{len(cameras)}")
        image = Image.open(image_root / camera.name).convert("RGB")
        instances = predictor.predict(image, threshold)
        pixels = np.zeros((camera.height,camera.width), dtype=np.uint16)
        confidence = np.zeros(pixels.shape, dtype=np.float32)
        for k, detection in enumerate(instances, start=1):
            mask = cv2.erode(detection["mask"].astype(np.uint8), np.ones((3,3),np.uint8)) > 0
            take = mask & (confidence < detection["confidence"])
            pixels[take] = k
            confidence[take] = detection["confidence"]
        np.savez_compressed(output / (Path(camera.name).stem + ".npz"), instances=pixels, confidence=confidence)
        faces, ids, _ = project_visible_faces(mesh, camera, transform, pixels, confidence)
        for k, detection in enumerate(instances, start=1):
            observed = set(faces[ids == k].tolist())
            item = {"view":camera.name, "label":detection["label"], "confidence":detection["confidence"],
                    "box":detection["box"], "observed_faces":len(observed)}
            detections.append(item)
            if observed:
                observations.append({**item,"faces":observed})
    # Keep detection evidence for portions that did not join camera tracking.
    # These remain image observations and never acquire invented 3D positions.
    source_images=sorted((run_dir / "source-images").glob("*.jpg"))
    registered_names={camera.name for camera in cameras}
    unregistered=[p for p in source_images if p.name not in registered_names]
    for i in np.unique(np.linspace(0,len(unregistered)-1,min(16,len(unregistered))).astype(int)) if unregistered else []:
        image_path=unregistered[i]
        image=Image.open(image_path).convert("RGB")
        for detection in predictor.predict(image,threshold):
            detections.append({"view":image_path.name,"label":detection["label"],"confidence":detection["confidence"],
                               "box":detection["box"],"observed_faces":0,"location":"image only; unregistered view"})
    material_labels = None
    material_manifest = model_dir / "materials/manifest.json"
    if material_manifest.exists():
        summary = json.loads(material_manifest.read_text())
        material_root = (model_dir / summary["artifact_dir"]).resolve()
        if not material_root.is_relative_to(model_dir.resolve()):
            raise ValueError("Invalid material artifact")
        if summary["mesh_sha256"] == mesh_fingerprint(mesh):
            material_labels = np.load(material_root / "faces.npz")["labels"]
    labels, objects = fuse_objects(mesh, observations, material_labels)
    np.savez_compressed(output / "faces.npz", instances=labels)
    write_json(output / "detections.json", detections)
    # Keep geometry unchanged, remove observed colors and textures for a clear
    # neutral surface representation. Labels are metadata, never painted guesses.
    neutral = mesh.copy()
    neutral.visual = trimesh.visual.ColorVisuals(mesh=neutral, face_colors=[190,190,190,255])
    neutral.export(output / "neutral.glb")
    summary = {"artifact_dir":artifact,"mesh_sha256":mesh_fingerprint(mesh),
               "checkpoint":str(checkpoint.name), "checkpoint_sha256":hashlib.sha256(checkpoint.read_bytes()).hexdigest() if checkpoint.exists() else None,
               "views":len(cameras), "min_views":2,"threshold":threshold,
               "objects":objects,"detections":len(detections),"object_face_fraction":float(np.mean(labels!=0)),
               "image_inventory":{name:sum(d["label"]==name for d in detections) for name in sorted({d["label"] for d in detections}) if len({d['view'] for d in detections if d['label']==name})>=2},
               "image_inventory_note":"Counts are detections across images, not numbers of physical objects. Image-only evidence has no inferred 3D location.",
               "unit":"reconstruction units", "neutral_geometry":True,
               "limitation":"Bounds cover only reconstructed, visible object surfaces confirmed in at least two views. They are not complete solid objects. COCO classes omit doors, windows, cupboards and many small items; those remain in scan geometry without automatic instance labels. Scale is unmeasured."}
    write_json(output / "manifest.json", summary)
    if publish:
        write_json(model_dir / "objects/manifest.json", summary)
    progress(100,"Observed object surfaces and neutral mesh saved")
    return summary

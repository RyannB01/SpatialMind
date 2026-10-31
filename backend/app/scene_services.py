"""Persisted scene facts, floor plans, reports, and grounded spatial chat."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import requests
import trimesh
from openai import OpenAI
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


SUPPORTED_LABELS = {"chair", "couch", "dining table", "bed", "tv", "refrigerator", "door", "window", "desk", "laptop", "cabinet"}


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_scene(model_dir: Path) -> dict[str, Any]:
    path = model_dir / "analysis.json"
    if not path.exists():
        raise FileNotFoundError("Scene analysis has not been generated.")
    return _read_json(path)


def inspect_model_quality(model_path: Path) -> dict[str, Any]:
    """Describe mesh density without claiming a visual model is trustworthy."""
    try:
        model = trimesh.load(model_path, force="scene")
        geometries = list(getattr(model, "geometry", {}).values())
        vertices = sum(len(getattr(geometry, "vertices", ())) for geometry in geometries)
        faces = sum(len(getattr(geometry, "faces", ())) for geometry in geometries)
        # GLB readers may restore exported point primitives either as
        # ``PointCloud`` objects or as geometry with vertices and no faces.
        # Treat both forms as point clouds so sparse, real scan output is not
        # falsely labelled as an empty mesh.
        point_cloud_geometries = sum(
            isinstance(geometry, trimesh.points.PointCloud)
            or (len(getattr(geometry, "vertices", ())) > 0 and len(getattr(geometry, "faces", ())) == 0)
            for geometry in geometries
        )
    except Exception:
        return {
            "status": "unreadable",
            "viewer_recommended": False,
            "vertices": 0,
            "faces": 0,
            "message": "The GLB could not be read. Re-run reconstruction from a better room scan.",
        }

    if point_cloud_geometries and faces < 100:
        if vertices < 100:
            return {
                "status": "insufficient-point-cloud",
                "viewer_recommended": False,
                "vertices": vertices,
                "faces": 0,
                "message": "This saved point cloud has too few reconstructed points for a useful room view.",
            }
        if vertices < 500:
            return {
                "status": "sparse-point-cloud",
                "viewer_recommended": True,
                "vertices": vertices,
                "faces": 0,
                "message": "This is a sparse, real point-cloud preview from camera tracking. It can show captured coverage, but it is not a room surface and must not be used for measurements or layout conclusions.",
            }
        if vertices < 2_000:
            return {
                "status": "limited-point-cloud",
                "viewer_recommended": True,
                "vertices": vertices,
                "faces": 0,
                "message": "This is a limited real point cloud. It is useful for viewing captured coverage, but it is not a closed surface and does not validate measurements or layout conclusions.",
            }
        return {
            "status": "point-cloud",
            "viewer_recommended": True,
            "vertices": vertices,
            "faces": 0,
            "message": "This is a real reconstructed point cloud. It is useful for viewing scan coverage, but it is not a closed surface mesh.",
        }
    if vertices < 100 or faces < 100:
        return {
            "status": "insufficient",
            "viewer_recommended": False,
            "vertices": vertices,
            "faces": faces,
            "message": "This saved GLB has too little surface geometry to represent the room reliably.",
        }
    if vertices < 5000 or faces < 5000:
        return {
            "status": "limited",
            "viewer_recommended": True,
            "vertices": vertices,
            "faces": faces,
            "message": "This model can be viewed, but its mesh detail is limited and does not validate measurements or spatial conclusions.",
        }
    return {
        "status": "ready",
        "viewer_recommended": True,
        "vertices": vertices,
        "faces": faces,
        "message": "This model has enough mesh geometry for normal interactive viewing; scan accuracy still depends on coverage and calibration.",
    }


def _room_metrics(point_cloud_path: Path) -> dict[str, float]:
    cloud = trimesh.load(point_cloud_path)
    vertices = cloud.vertices
    if len(vertices) < 100:
        raise ValueError("The point cloud is not dense enough for reliable spatial measurements.")
    bounds = vertices.max(axis=0) - vertices.min(axis=0)
    # COLMAP units are unscaled. We preserve the values as reconstruction units
    # until the user supplies a calibration reference in a later iteration.
    horizontal = sorted([float(bounds[0]), float(bounds[1]), float(bounds[2])], reverse=True)
    length, width, height = horizontal[0], horizontal[1], horizontal[2]
    return {
        "length": round(length, 2), "width": round(width, 2), "height": round(height, 2),
        "floor_area": round(length * width, 2), "unit": "reconstruction units",
    }


def detect_objects(images_dir: Path) -> list[dict[str, Any]]:
    """Use YOLO when it is deliberately enabled; otherwise return no invented labels."""
    if os.getenv("SPATIALMIND_ENABLE_YOLO", "1") != "1":
        return []
    # Keep Ultralytics' settings/cache inside the project so a locked roaming
    # profile cannot make otherwise valid local object detection noisy or fail.
    config_root = Path(os.getenv("YOLO_CONFIG_DIR", str(Path(__file__).resolve().parents[1] / ".ultralytics")))
    config_root.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("YOLO_CONFIG_DIR", str(config_root))
    try:
        from ultralytics import YOLO  # type: ignore[import-not-found]
    except ImportError:
        return []
    model = YOLO(os.getenv("SPATIALMIND_YOLO_MODEL", "yolo11n.pt"))
    candidates: dict[str, dict[str, Any]] = {}
    images = sorted(images_dir.glob("*.jpg"))
    step = max(1, len(images) // 12)
    for image in images[::step][:12]:
        result = model(str(image), verbose=False)[0]
        for box in result.boxes:
            confidence = float(box.conf[0])
            label = str(result.names[int(box.cls[0])])
            if label not in SUPPORTED_LABELS or confidence < 0.45:
                continue
            current = candidates.get(label)
            if not current or confidence > current["confidence"]:
                xyxy = [round(float(value), 1) for value in box.xyxy[0].tolist()]
                candidates[label] = {"id": label.replace(" ", "-"), "label": label.title(), "confidence": round(confidence, 2), "bounding_box": xyxy, "estimated_location": "image-space estimate"}
    return sorted(candidates.values(), key=lambda value: value["confidence"], reverse=True)


def _summary(metrics: dict[str, Any], objects: list[dict[str, Any]]) -> str:
    detected = ", ".join(item["label"].lower() for item in objects[:6])
    object_note = f" Detected objects: {detected}." if detected else " No object labels have been confirmed yet."
    return (
        f"A reconstructed indoor scene with an estimated footprint of {metrics['floor_area']} "
        f"square reconstruction units ({metrics['length']} × {metrics['width']})."
        f" Measurements need a known-size reference before they can be stated in metres.{object_note}"
    )


def create_scene_analysis(scan_id: str, model_dir: Path, images_dir: Path) -> dict[str, Any]:
    metrics = _room_metrics(model_dir / "point-cloud.ply")
    objects = detect_objects(images_dir)
    scene = {
        "id": scan_id,
        "room_type": "indoor room (unclassified)",
        "metrics": metrics,
        "objects": objects,
        "summary": _summary(metrics, objects),
        "observations": [
            "Geometry is reconstructed from camera motion and has no absolute scale without calibration.",
            "Object labels are included only when the local detector is enabled and confident.",
            "The floor plan is a schematic footprint from point-cloud bounds; detected objects are not yet spatially placed on it.",
        ],
    }
    (model_dir / "analysis.json").write_text(json.dumps(scene, indent=2), encoding="utf-8")
    write_floor_plan_svg(scene, model_dir / "floor-plan.svg")
    return scene


def write_floor_plan_svg(scene: dict[str, Any], destination: Path) -> None:
    metrics = scene["metrics"]
    width, height = max(metrics["length"], 1), max(metrics["width"], 1)
    scale = min(420 / width, 280 / height)
    room_w, room_h = width * scale, height * scale
    x, y = (500 - room_w) / 2, (340 - room_h) / 2
    labels = ", ".join(item["label"] for item in scene["objects"][:6]) or "None confirmed"
    destination.write_text(
        f'''<svg xmlns="http://www.w3.org/2000/svg" width="500" height="340" viewBox="0 0 500 340">
<rect width="500" height="340" fill="#2f2926"/><text x="24" y="32" fill="#fbf5ef" font-family="Arial" font-size="18">SpatialMind schematic floor footprint</text>
<rect x="{x:.1f}" y="{y:.1f}" width="{room_w:.1f}" height="{room_h:.1f}" fill="#4a3d35" stroke="#e5bd86" stroke-width="4"/>
<text x="{x:.1f}" y="{y - 10:.1f}" fill="#d8aeba" font-family="Arial" font-size="12">{metrics['length']} × {metrics['width']} reconstruction units</text>
<text x="24" y="315" fill="#cfc1b6" font-family="Arial" font-size="11">Detected in video: {labels}. Positions are not mapped yet.</text></svg>''',
        encoding="utf-8",
    )


def _enforce_uncalibrated_units(answer: str, scene: dict[str, Any]) -> str:
    """Keep local-model phrasing from turning relative COLMAP units into metres."""
    metrics = scene.get("metrics", {})
    if metrics.get("unit") != "reconstruction units":
        return answer
    # Some local-model responses may include a mojibake prefix before a
    # superscript two. Use plain, readable wording in the browser either way.
    answer = answer.replace("\u00c2", "")
    def replace_metric_words(match: re.Match[str]) -> str:
        return "square reconstruction units" if match.group(0).lower().startswith("square") else "reconstruction units"

    answer = re.sub(r"\b(?:square\s+)?(?:meters?|metres?)\b", replace_metric_words, answer, flags=re.IGNORECASE)
    answer = re.sub(r"\b(?:m²|m2)\b", "square reconstruction units", answer, flags=re.IGNORECASE)
    answer = re.sub(
        r"\breconstruction\s+units?\s*(?:\u00b2|2)(?=\s|[.,;:!?)]|$)",
        "square reconstruction units",
        answer,
        flags=re.IGNORECASE,
    )
    answer = re.sub(r"(?<=\d)\s+m\b", " reconstruction units", answer, flags=re.IGNORECASE)
    if "reconstruction unit" not in answer.lower():
        answer = f"This scan is uncalibrated, so its values are reconstruction units rather than real-world metres. {answer}"
    return answer


def spatial_answer(scene: dict[str, Any], question: str) -> str:
    context = json.dumps({"summary": scene["summary"], "metrics": scene["metrics"], "objects": scene["objects"], "observations": scene["observations"]})
    # Prefer the free local Ollama service. It never sends the user's room data
    # off the computer and makes the product usable without an API subscription.
    if os.getenv("SPATIALMIND_LOCAL_LLM", "ollama").lower() == "ollama":
        try:
            response = requests.post(
                os.getenv("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat",
                json={
                    "model": os.getenv("OLLAMA_MODEL", "qwen2.5:3b"),
                    "stream": False,
                    "think": False,
                    "options": {"temperature": 0.2, "num_ctx": 4096, "num_predict": 220},
                    "messages": [
                        {"role": "system", "content": "You are SpatialMind's spatial reasoning assistant. Return only a finished user-facing answer, never analysis or hidden reasoning. Answer only from the supplied scene data. State uncertainty clearly. The supplied metrics use reconstruction units, not metres: never convert, rename, or abbreviate them as metres or m. Never claim furniture, free-space measurements, or safety clearance when absent. Give concise, practical advice in at most 100 words. Scene data: " + context},
                        {"role": "user", "content": question},
                    ],
                },
                timeout=90,
            )
            response.raise_for_status()
            answer = response.json().get("message", {}).get("content", "").strip()
            if answer:
                return _enforce_uncalibrated_units(answer, scene)
        except requests.RequestException:
            pass
    if os.getenv("OPENAI_API_KEY"):
        response = OpenAI().responses.create(
            model=os.getenv("SPATIALMIND_MODEL", "gpt-5.6"),
            instructions=("You are SpatialMind's spatial reasoning assistant. Answer only from the supplied scene data. "
                          "State uncertainty clearly. Never claim metres, furniture, or free-space measurements when absent. "
                          "Give concise, practical advice. Scene data: " + context),
            input=question,
        )
        return _enforce_uncalibrated_units(response.output_text, scene)
    return (
        "Local AI is not running yet. Start Ollama with the qwen2.5:3b model, then SpatialMind will use it without an API key. "
        f"Current verified scene: {scene['summary']}"
    )


def create_report(scene: dict[str, Any], destination: Path) -> Path:
    styles = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(destination), pagesize=A4, rightMargin=1.8 * cm, leftMargin=1.8 * cm, topMargin=1.8 * cm)
    content = [Paragraph("SpatialMind Room Report", styles["Title"]), Spacer(1, 12), Paragraph(scene["summary"], styles["BodyText"]), Spacer(1, 12)]
    metrics = scene["metrics"]
    table = Table([["Metric", "Value"], ["Length", str(metrics["length"])], ["Width", str(metrics["width"])], ["Height", str(metrics["height"])], ["Floor footprint", str(metrics["floor_area"])], ["Scale", metrics["unit"]]])
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), HexColor("#15203a")), ("TEXTCOLOR", (0, 0), (-1, 0), HexColor("#ffffff")), ("GRID", (0, 0), (-1, -1), 0.5, HexColor("#d9e2f0")), ("PADDING", (0, 0), (-1, -1), 7)]))
    content.extend([table, Spacer(1, 14), Paragraph("Detected objects", styles["Heading2"])])
    if scene["objects"]:
        content.append(Paragraph(", ".join(f"{item['label']} ({round(item['confidence'] * 100)}%)" for item in scene["objects"]), styles["BodyText"]))
    else:
        content.append(Paragraph("No confirmed objects. Enable the optional local YOLO detector to analyse scan frames.", styles["BodyText"]))
    content.extend([Spacer(1, 12), Paragraph("Notes", styles["Heading2"]), *[Paragraph(note, styles["BodyText"]) for note in scene["observations"]]])
    doc.build(content)
    return destination

"""SpatialMind API: upload, asynchronous reconstruction, models, and spatial chat."""
from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .reconstruction import ReconstructionError, reconstruct_scan
from .scene_services import create_report, create_scene_analysis, inspect_model_quality, load_scene, spatial_answer
from .workflow import create_workflow,build_automatic_version
from .access import install_access

app = FastAPI(title="SpatialMind API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_origin_regex=r"https?://(192\.168\.\d{1,3}\.\d{1,3}|[a-z0-9-]+\.trycloudflare\.com)(:\d+)?",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
UPLOAD_DIR = BACKEND_DIR / "uploads"
MODEL_DIR = BACKEND_DIR / "models"
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
UPLOAD_CHUNK_BYTES = 1024 * 1024
SUPPORTED_VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv"}
jobs: dict[str, dict] = {}
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="spatialmind-reconstruction")

class ChatRequest(BaseModel):
    room_id: str
    message: str = Field(min_length=1, max_length=2000)


def _reconstruction_metadata(model_dir: Path) -> dict:
    """Read optional facts written by the reconstruction worker."""
    path = model_dir / "reconstruction.json"
    if not path.exists():
        return {}
    try:
        metadata = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return metadata if isinstance(metadata, dict) else {}


def _analysis_eligible(metadata: dict) -> bool:
    """Require current capture evidence before exposing room-level conclusions."""
    evidence = metadata.get("capture_evidence")
    return isinstance(evidence, dict) and evidence.get("analysis_recommended") is True


def _capture_needs_rescan(metadata: dict) -> bool:
    """Identify saved previews with too little camera tracking to present as 3D."""
    evidence = metadata.get("capture_evidence")
    registered_views = evidence.get("registered_views") if isinstance(evidence, dict) else None
    return isinstance(registered_views, (int, float)) and not isinstance(registered_views, bool) and registered_views < 4


def _require_analysis_eligible(model_dir: Path) -> None:
    if not _analysis_eligible(_reconstruction_metadata(model_dir)):
        raise HTTPException(409, "This scan is view-only because capture evidence does not support room analysis.")


def _model_directory(model_id: str) -> Path:
    """Return one direct child of the model store, never a user-selected path."""
    model_root = MODEL_DIR.resolve()
    candidate = (MODEL_DIR / model_id).resolve()
    if candidate == model_root or candidate.parent != model_root:
        raise HTTPException(404, "Model not found.")
    return candidate


workflow_router, store = create_workflow(PROJECT_DIR, executor, _model_directory)
app.include_router(workflow_router)
authorize_model, project_role, project_for = install_access(app, store)


@app.api_route("/models/{model_id}/{asset:path}", methods=["GET", "HEAD"])
def saved_asset(model_id: str, asset: str):
    root = _model_directory(model_id).resolve()
    path = (root / asset).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "Asset not found")
    return FileResponse(path)


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "SpatialMind API", "health": "/health"}


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "architecture": "materials-and-simulation-v1"}


@app.post("/upload", status_code=201)
async def upload_scan(video: UploadFile = File(...)) -> dict[str, str]:
    suffix = Path(video.filename or "scan.mp4").suffix.lower()
    content_type = video.content_type or ""
    if suffix not in SUPPORTED_VIDEO_SUFFIXES:
        raise HTTPException(415, "Please upload an MP4, MOV, M4V, WebM, AVI, or MKV video file.")
    if content_type and not content_type.startswith("video/") and content_type not in {"application/octet-stream", "binary/octet-stream"}:
        raise HTTPException(415, "Please upload a video file.")
    scan_id = str(uuid4())
    UPLOAD_DIR.mkdir(exist_ok=True)
    destination = UPLOAD_DIR / f"{scan_id}{suffix}"
    uploaded_bytes = 0
    try:
        with destination.open("xb") as output:
            while chunk := await video.read(UPLOAD_CHUNK_BYTES):
                uploaded_bytes += len(chunk)
                if uploaded_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(413, "Video must be smaller than 500 MB.")
                output.write(chunk)
    except (HTTPException, OSError):
        destination.unlink(missing_ok=True)
        raise
    finally:
        await video.close()
    jobs[scan_id] = {"status": "uploaded", "progress": 0, "message": "Video received"}
    store.update_task(scan_id, scan_id, "reconstruction", "uploaded", jobs[scan_id])
    return {"scan_id": scan_id, "status": "uploaded"}


@app.post("/reconstruct")
def reconstruct(scan_id: str, quality: str = "quick") -> dict[str, str | int]:
    if quality not in {"quick", "full"}:
        raise HTTPException(422, "quality must be quick or full")
    if scan_id not in jobs:
        raise HTTPException(404, "Scan not found.")
    if jobs[scan_id]["status"] in {"queued", "processing"}:
        return {"job_id": scan_id, "status": jobs[scan_id]["status"], "progress": jobs[scan_id]["progress"]}
    jobs[scan_id].update({"status": "queued", "progress": 1, "quality": quality, "message": "Queued for quick reconstruction" if quality == "quick" else "Queued for full reconstruction"})
    store.update_task(scan_id, scan_id, "reconstruction", "queued", jobs[scan_id])
    executor.submit(_run_reconstruction, scan_id, quality)
    return {"job_id": scan_id, "status": "queued", "progress": 1}


def _run_reconstruction(scan_id: str, quality: str) -> None:
    def progress(value: int, message: str) -> None:
        jobs[scan_id].update({"status": "processing", "progress": value, "message": message})
        store.update_task(scan_id, scan_id, "reconstruction", "running", jobs[scan_id])
    try:
        video = next(UPLOAD_DIR.glob(f"{scan_id}.*"))
        result = reconstruct_scan(scan_id, video, PROJECT_DIR, progress, quality)
        sparse_preview = result.get("geometry_quality") == "sparse-preview"
        capture_evidence = result.get("capture_evidence")
        analysis_recommended = isinstance(capture_evidence, dict) and capture_evidence.get("analysis_recommended") is True
        analysis_available = False
        message = "3D model ready"
        if sparse_preview:
            message = "Sparse point-cloud preview ready; room analysis needs stronger capture coverage"
            progress(98, "Sparse point-cloud preview saved; room analysis needs stronger capture coverage")
        elif not analysis_recommended:
            message = "3D preview ready; capture coverage is too limited for a trustworthy room analysis"
            progress(98, "3D preview saved; room analysis was withheld because capture coverage is limited")
        else:
            try:
                progress(98, "Analysing the reconstructed scene and drawing a floor plan")
                create_scene_analysis(scan_id, MODEL_DIR / scan_id, PROJECT_DIR / "backend" / "runs" / scan_id / "images")
                analysis_available = True
            except Exception:
                # A valid 3D asset must remain available when optional object
                # detection, metrics, or report inputs cannot be generated.
                message = "3D model ready; scene analysis is unavailable"
            if os.getenv('SPATIALMIND_AUTO_STRUCTURE','1') != '0':
                try:
                    structural=build_automatic_version(PROJECT_DIR,store,_model_directory,scan_id,
                                lambda value,text:progress(98,text))
                    result['structural_model_id']=structural['model_id']
                    geometry_check=structural.get('room_layout',{}).get('geometry_validation',{'passed':True})
                    message='Neutral structural model ready for reference scenarios' if geometry_check['passed'] else 'Structural geometry is incomplete; repair it in the hazard lab before object scenarios'
                except Exception as error:
                    metadata=_reconstruction_metadata(MODEL_DIR/scan_id)
                    metadata['structural_model_error']=str(error)
                    from .storage import write_json
                    write_json(MODEL_DIR/scan_id/'reconstruction.json',metadata)
                    message='Observed model ready; automatic structure needs attention in the hazard lab'
        jobs[scan_id].update({"status": "complete", "progress": 100, "message": message, "scene_analysis_available": analysis_available, **result})
    except (ReconstructionError, StopIteration) as error:
        jobs[scan_id].update({"status": "failed", "message": str(error), "progress": 0})
    except Exception as error:
        jobs[scan_id].update({"status": "failed", "message": f"Unexpected reconstruction error: {error}", "progress": 0})
    store.update_task(scan_id, scan_id, "reconstruction", jobs[scan_id]["status"], jobs[scan_id])
    if jobs[scan_id]["status"] == "complete":
        store.version(scan_id, "reconstruction", jobs[scan_id])


@app.get("/jobs/{scan_id}")
def get_job(scan_id: str) -> dict:
    authorize_model(scan_id)
    if scan_id not in jobs:
        try:
            saved = store.get_task(scan_id)
            return {"id": scan_id, **saved["payload"], "status": saved["status"]}
        except KeyError:
            raise HTTPException(404, "Reconstruction job not found.")
    return {"id": scan_id, **jobs[scan_id]}


@app.get("/model/{model_id}")
def get_model(model_id: str) -> dict:
    model_dir = _model_directory(model_id)
    if not (model_dir / "model.glb").exists():
        raise HTTPException(404, "Model not found.")
    metadata = _reconstruction_metadata(model_dir)
    analysis_available = _analysis_eligible(metadata) and (model_dir / "analysis.json").exists()
    return {
        "id": model_id,
        "format": "glb",
        "url": f"/models/{model_id}/model.glb",
        "representation": metadata.get("representation", "surface-mesh"),
        "point_cloud_url": f"/models/{model_id}/point-cloud.ply" if (model_dir / "point-cloud.ply").exists() else None,
        "mesh_obj_url": f"/models/{model_id}/mesh.obj" if (model_dir / "mesh.obj").exists() else None,
        "floor_plan_url": f"/floor-plan/{model_id}" if analysis_available and (model_dir / "floor-plan.svg").exists() else None,
        "quality": inspect_model_quality(model_dir / "model.glb"),
        "scan_mode": metadata.get("quality"),
        "analysis_available": analysis_available,
        **{
            key: metadata[key]
            for key in (
                "geometry_quality",
                "geometry_source",
                "matching_strategy",
                "frame_count",
                "point_count",
                "selected_component",
                "registered_views",
                "sparse_points",
                "sparse_components",
                "capture_evidence",
                "estimated_envelope",
                "spatial_frame",
                "mesh_vertices",
                "mesh_faces",
                "structural_model_id",
                "structural_model_error",
            )
            if key in metadata
        },
    }


@app.get("/library")
def get_library() -> dict:
    scans = []
    for model_dir in MODEL_DIR.iterdir() if MODEL_DIR.exists() else []:
        model = model_dir / "model.glb"
        if not model_dir.is_dir() or not model.exists():
            continue
        if project_role(project_for(model_dir.name)) is None:
            continue
        metadata = _reconstruction_metadata(model_dir)
        analysis_available = _analysis_eligible(metadata) and (model_dir / "analysis.json").exists()
        try:
            scene = load_scene(model_dir) if analysis_available else {}
        except FileNotFoundError:
            scene = {}
        needs_rescan = _capture_needs_rescan(metadata)
        has_structure = (model_dir / "room-layout.json").is_file()
        structural_id = metadata.get("structural_model_id")
        if isinstance(structural_id, str):
            try:
                if not (_model_directory(structural_id) / "model.glb").is_file():
                    structural_id = None
            except HTTPException:
                structural_id = None
        else:
            structural_id = None
        scans.append({
            "id": model_dir.name,
            "created_at": model.stat().st_mtime,
            "has_scene_analysis": bool(scene) and analysis_available,
            "representation": metadata.get("representation", "surface-mesh"),
            "scan_mode": metadata.get("quality"),
            "capture_status": "needs-rescan" if needs_rescan else "available",
            "has_structure": has_structure,
            "structural_model_id": structural_id,
            "summary": scene.get("summary") if scene else (
                "No usable 3D camera coverage was reconstructed. Record one slow room loop with overlapping viewpoints."
                if needs_rescan
                else "Defined room structure available for inspection and reference scenarios."
                if has_structure
                else "Observed geometry available; scene analysis has not been generated for this capture."
            ),
            "quality": inspect_model_quality(model),
        })
    scans.sort(key=lambda item: item["created_at"], reverse=True)
    return {"scans": scans}


@app.get("/objects/{model_id}")
def get_objects(model_id: str) -> dict:
    model_dir = _model_directory(model_id)
    _require_analysis_eligible(model_dir)
    try:
        return {"model_id": model_id, "objects": load_scene(model_dir)["objects"]}
    except FileNotFoundError:
        raise HTTPException(404, "Scene analysis not found.")


@app.get("/scene/{model_id}")
def get_scene(model_id: str) -> dict:
    model_dir = _model_directory(model_id)
    _require_analysis_eligible(model_dir)
    try:
        return load_scene(model_dir)
    except FileNotFoundError:
        raise HTTPException(404, "Scene analysis not found.")


@app.get("/floor-plan/{model_id}")
def get_floor_plan(model_id: str) -> FileResponse:
    model_dir = _model_directory(model_id)
    _require_analysis_eligible(model_dir)
    plan = model_dir / "floor-plan.svg"
    if not plan.exists():
        raise HTTPException(404, "Floor plan not found.")
    return FileResponse(plan, media_type="image/svg+xml", filename="spatialmind-floor-plan.svg")


@app.get("/report/{model_id}")
def get_report(model_id: str) -> FileResponse:
    model_dir = _model_directory(model_id)
    _require_analysis_eligible(model_dir)
    report = model_dir / "spatialmind-report.pdf"
    try:
        scene = load_scene(model_dir)
    except FileNotFoundError:
        raise HTTPException(404, "Scene analysis not found.")
    if not report.exists():
        create_report(scene, report)
    return FileResponse(report, media_type="application/pdf", filename="spatialmind-report.pdf")


@app.post("/chat")
def chat(request: ChatRequest) -> dict[str, str | list[float]]:
    authorize_model(request.room_id)
    model_dir = _model_directory(request.room_id)
    _require_analysis_eligible(model_dir)
    try:
        scene = load_scene(model_dir)
    except FileNotFoundError:
        raise HTTPException(404, "Scene analysis not found.")
    return {"answer": spatial_answer(scene, request.message), "room_id": request.room_id, "highlight_position": [0.0, 0.0, 0.0]}

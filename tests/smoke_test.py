"""Small end-to-end health check for a locally running SpatialMind stack.

Run from the project root after starting the backend and frontend:
    .\\backend\\.venv\\Scripts\\python.exe tests\\smoke_test.py --frontend
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def fetch(url: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> tuple[bytes, str]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(url, data=data, method=method, headers={"content-type": "application/json"} if data else {})
    try:
        with urlopen(request, timeout=30) as response:  # noqa: S310 - caller supplies only local URLs.
            return response.read(), response.headers.get_content_type()
    except (HTTPError, URLError, TimeoutError) as error:
        raise RuntimeError(f"{method} {url} failed: {error}") from error


def json_from(url: str, *, method: str = "GET", payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body, _ = fetch(url, method=method, payload=payload)
    try:
        value = json.loads(body)
    except (ValueError, UnicodeError) as error:
        raise RuntimeError(f"{url} returned unreadable JSON.") from error
    require(isinstance(value, dict), f"{url} returned an invalid JSON object.")
    return value


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def check_backend(base_url: str, model_id: str | None, include_chat: bool, *, require_model: bool = False) -> str | None:
    health = json_from(f"{base_url}/health")
    require(health.get("status") == "ok", "Backend health response is invalid.")

    library = json_from(f"{base_url}/library")
    scans = library.get("scans")
    require(isinstance(scans, list), "The model library returned an invalid scan list.")
    if not scans and not model_id:
        require(not require_model and not include_chat, "A completed model is required for the requested model/chat check. Capture or import a room first.")
        print("PASS backend services (empty library; capture or import a room for model checks)")
        return None
    selected_id = model_id or next((scan["id"] for scan in scans if scan.get("has_scene_analysis")), scans[0]["id"])

    model = json_from(f"{base_url}/model/{selected_id}")
    require(model.get("format") == "glb" and model.get("url"), "Model metadata is missing the GLB asset.")
    glb, content_type = fetch(f"{base_url}{model['url']}")
    require(glb[:4] == b"glTF", f"Model asset is not a GLB file ({content_type}).")

    evidence = model.get("capture_evidence")
    if evidence and ("registered_views" in evidence or "frame_count" in evidence):
        require(
            isinstance(evidence.get("registered_views"), int) and isinstance(evidence.get("frame_count"), int),
            "Capture evidence is missing registered or selected camera-view counts.",
        )
        require(
            0 <= float(evidence.get("registration_ratio", -1)) <= 1,
            "Capture evidence has an invalid registration ratio.",
        )
    if evidence and evidence.get("analysis_recommended") is False:
        require(model.get("floor_plan_url") is None, "A capture marked preview-only must not expose a floor plan.")
    envelope = model.get("estimated_envelope")
    if envelope:
        require(
            envelope.get("kind") == "observed-coverage-envelope"
            and len(envelope.get("center", [])) == 3
            and len(envelope.get("size", [])) == 3,
            "Coverage estimate metadata is malformed.",
        )

    if not scans or not next((scan for scan in scans if scan["id"] == selected_id and scan.get("has_scene_analysis")), None):
        require(not include_chat, "Chat requires persisted scene analysis; this model does not provide it.")
        print(f"PASS backend core: {selected_id} (no persisted analysis to check)")
        return selected_id

    scene = json_from(f"{base_url}/scene/{selected_id}")
    require(bool(scene.get("summary")), "Scene analysis is missing its summary.")
    require(bool(scene.get("metrics")), "Scene analysis is missing metrics.")
    objects = json_from(f"{base_url}/objects/{selected_id}")
    require("objects" in objects, "Object endpoint returned an invalid payload.")
    plan, plan_type = fetch(f"{base_url}/floor-plan/{selected_id}")
    require(plan.lstrip().startswith(b"<svg") and plan_type == "image/svg+xml", "Floor plan is not SVG.")
    report, report_type = fetch(f"{base_url}/report/{selected_id}")
    require(report.startswith(b"%PDF") and report_type == "application/pdf", "Report is not PDF.")

    if include_chat:
        chat = json_from(
            f"{base_url}/chat",
            method="POST",
            payload={"room_id": selected_id, "message": "What information is verified for this room?"},
        )
        answer = str(chat.get("answer", ""))
        require(bool(answer), "Spatial chat returned no answer.")
        if scene.get("metrics", {}).get("unit") == "reconstruction units":
            require(
                not re.search(r"\d[\d.,]*\s*(?:meters?|metres?|m(?:2|²)?)\b", answer, flags=re.IGNORECASE),
                "Spatial chat converted uncalibrated reconstruction units into metres.",
            )
            require("\u00c2" not in answer and not re.search(r"\breconstruction\s+units?\s*(?:\u00b2|2)(?=\s|[.,;:!?)]|$)", answer, flags=re.IGNORECASE), "Spatial chat returned a malformed square-unit label.")

    print(f"PASS backend: {selected_id}")
    return selected_id


def check_frontend(base_url: str) -> None:
    for route in ("/", "/scan", "/library", "/api/library"):
        body, _ = fetch(f"{base_url}{route}")
        require(body, f"Frontend route {route} returned an empty response.")
    page, _ = fetch(f"{base_url}/")
    require(b"SpatialMind" in page, "Frontend homepage is not serving SpatialMind.")
    print("PASS frontend routes and proxy")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify the local SpatialMind stack.")
    parser.add_argument("--backend", default="http://127.0.0.1:8000", help="FastAPI base URL")
    parser.add_argument("--frontend", action="store_true", help="Also verify the Next.js frontend and proxy routes")
    parser.add_argument("--frontend-url", default="http://127.0.0.1:3000", help="Next.js base URL")
    parser.add_argument("--model", help="Specific completed model ID to verify")
    parser.add_argument("--include-chat", action="store_true", help="Also call the local AI chat endpoint")
    parser.add_argument("--require-model", action="store_true", help="Fail if no completed model is available")
    args = parser.parse_args()
    try:
        selected = check_backend(args.backend.rstrip("/"), args.model, args.include_chat, require_model=args.require_model)
        if args.frontend:
            check_frontend(args.frontend_url.rstrip("/"))
        print(f"SpatialMind smoke test complete for {selected or 'application services'}.")
        return 0
    except RuntimeError as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

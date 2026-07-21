# SpatialMind

SpatialMind turns a phone video of a room into a private, PC-hosted digital twin. The phone is used for capture; the original video, reconstruction files, and full 3D model remain on the PC that processes the scan.

## Purpose

Many scanning tools stop after creating a model. SpatialMind is built to make a scan useful: inspect its geometry, see which objects were actually detected, review a schematic floor footprint, export files, create a report, and ask questions grounded in saved scan data.

The application does not present estimates as verified facts. Without a known-size reference, depth sensor, or LiDAR, dimensions remain **reconstruction units**, not metres. Floor-plan and summary dimensions visibly retain that reconstruction-unit label so they do not imply a real-world scale.

## What works now

| Feature | Use and purpose | Where it runs |
| --- | --- | --- |
| Phone camera capture | Records a room walk-through in a mobile browser. | Phone |
| Live capture pace cue | Samples the local camera preview while recording and prompts the user to move a little when nearly still or slow down when the scene changes abruptly. It is guidance only; COLMAP still validates the real camera path later. | Phone |
| Existing video upload | Streams a saved MP4, MOV, M4V, WebM, AVI, or MKV to the PC in 1 MB chunks, then uses the same reconstruction path (up to 500 MB). This avoids loading a whole phone video into backend memory. | Phone or PC |
| Quick Preview | Selects 18-28 sharp, spread-out views and uses lower-cost dense processing for a fast scan attempt. | PC |
| Detailed scan | Selects 24-42 sharp views, preserves extra bridge views at weak-overlap turns, then uses guided sequential matching across a 12-view window for a richer reconstruction while keeping the normal workload bounded. | PC |
| Frame filtering | Selects sharp frames across the entire video, then adaptively adds up to four midpoint frames where adjacent selected views lack enough visual overlap. This helps preserve a continuous camera path through rapid turns without exhausting the 28/42-view performance budget. | PC |
| Frame clarification and registration audit | Before COLMAP, every selected frame receives local luminance contrast correction and gentle edge clarification for camera matching. The source is retained whenever it has more trackable features, so this step never creates or guesses image content. A paired untouched phone frame with the same pixels and dimensions is kept for dense depth and colour, preventing registration preparation from washing out the final model. Each completed scan records the source/clarified feature counts and whether COLMAP actually registered that frame. | PC |
| Weak-scan recovery | A Detailed scan below 70% camera registration receives one bounded all-pairs matching and remapping retry. It can reconnect a room loop or corner revisit, but it never invents unseen geometry. | PC |
| Static-capture check | Stops a mostly fixed camera recording before COLMAP starts. A door, bed, or wall held from one position has no parallax, so no trustworthy 3D model is presented. | PC |
| Camera-baseline check | Rejects a rotate-in-place 360-degree pan after COLMAP tracks the cameras. Image rotation alone is not enough to triangulate room depth. | PC |
| Real 3D reconstruction | Uses camera tracking and multi-view dense geometry. Detailed scans retain points supported by at least two calibrated depth maps (Quick uses four), then remove isolated floaters. The more inclusive Detailed setting preserves surfaces a short room walk observes only twice; it does not estimate or invent unseen room geometry. After Poisson meshing, SpatialMind removes surface patches that are not supported by nearby observed depth points, reducing false bridges across object gaps or occlusions. When meshing succeeds, the browser asset includes that observed surface plus its supporting dense points. A valid but unmeshable result remains an explicitly labelled colored point cloud. | PC |
| 3D exports | Saves GLB and PLY assets; successful surface scans also provide mesh PLY and OBJ. | PC |
| Desktop 3D viewer | Opens the saved GLB with orbit, zoom, perspective/front/top views, reset, and mesh wireframe. When a scan contains both a surface mesh and supporting dense points, it shows the clean surface first and provides an **Observed detail** toggle for the real points, preventing dense observations from visually obscuring room structure. Imported photogrammetry meshes are rendered double-sided with their saved vertex colours; this affects only browser presentation, never the saved geometry. Point clouds are clearly labelled and do not pretend to be surfaces. | PC browser |
| Observed coverage estimate | For any sufficiently tracked scan, the desktop viewer can optionally draw a conservative bounding box around observed COLMAP points. It is clearly labelled as an estimate, not walls or verified dimensions. | PC browser |
| Scan library | Keeps completed scan folders on the PC and lets the user reopen them. | PC browser |
| Local object detection | Runs YOLO on selected scan frames. Objects appear only when they are actually detected. | PC |
| Schematic floor plan | Shows a room footprint. It intentionally does not claim furniture positions until object localisation is available. | Phone and PC |
| PDF report | Creates a downloadable summary of the scan, measurements, detected objects, and limitations. | PC |
| Local spatial assistant | Uses Qwen2.5 3B through Ollama, with saved scene facts as context and no OpenAI API key. | PC |
| Mobile companion view | Keeps the phone light by showing status, reports, floor plan, facts, and chat while the full GLB stays on the PC. | Phone |
| Warm interface | Uses a calm cocoa, sand, rose, and lavender visual system rather than a harsh black/neon scan dashboard. | Phone and PC |

## Reconstruction honesty

SpatialMind has four distinct result states:

- **Surface mesh**: the reconstruction produced connected surface geometry. It can be viewed in wireframe and exported as OBJ/mesh PLY.
- **Point cloud**: the scan produced real colored 3D points but not a trustworthy closed surface. It is useful for checking captured coverage, but not a finished room shell.
- **Sparse point-cloud preview**: camera tracking found at least 12 observed points but dense depth could not produce a fuller result. SpatialMind saves real observed points rather than discarding them or inventing surfaces. Previews with 100 or more points can be opened to inspect coverage; they are explicitly low quality and must not be used for measurements or floor-layout conclusions.
- **Needs rescan**: the scan lacks enough overlap, texture, sharpness, or geometry. SpatialMind preserves the files and explains the problem instead of fabricating a room.

Some GLB readers represent exported points as geometry with zero faces rather than a dedicated point-cloud type. SpatialMind detects both forms so a saved sparse preview is labelled honestly in the library instead of being mistaken for a broken mesh.

If meshing cannot produce a valid surface, SpatialMind discards that failed mesh attempt and exports only the verified point cloud. When Poisson produces a mesh, a support pass removes faces that stray beyond a radius derived from the scan's own dense-point spacing. It never fills an unseen area or offers an invalid mesh as a downloadable room model.

COLMAP can form more than one disconnected camera-tracking component from a room video. SpatialMind records each component's registered-view and sparse-point counts in `reconstruction.json`, then carries the component with the most registered views forward into dense reconstruction (using sparse-point count only to break a tie). It never assumes folder `0` is the best room model, and it never fills unobserved walls or furniture with guessed geometry.

Detailed scans first prepare each selected view for feature tracking using local CLAHE luminance contrast and a gentle unsharp mask. The prepared image is retained only when its ORB trackability score is at least as high as the original; it does not deblur motion blur, create missing room detail, or change geometry. The matching copy and its untouched source copy have the same filename and dimensions: COLMAP uses the clarified copy for feature matching, then the untouched colour source for undistortion, dense depth, and vertex colour. After COLMAP, `frame-registration.json` records exactly which prepared frame files registered. Detailed matching then uses a fast guided sequential matcher. If fewer than 70% of selected views register, SpatialMind adds the remaining non-temporal image pairs and runs the mapper once more, retaining the retry only when it registers more cameras. This recovery pass can reconnect a true room loop that briefly changes direction or revisits an early doorway. It cannot recover a blank, blurred, or never-observed surface, and it is deliberately skipped for a healthy first pass so normal scans stay fast.

Every reconstruction also records **capture evidence**: selected frames, registered camera views, registration ratio, sparse-point count, and disconnected components. SpatialMind only generates room analysis, a floor plan, report, and grounded chat when there are at least 16 registered views, 70% registered coverage, and 1,000 sparse points. A partial point cloud remains viewable, but it cannot be promoted into room facts merely because it has many dense points.

Before COLMAP runs, SpatialMind also checks whether the selected video views contain real camera movement. A mostly fixed recording is stopped with a clear capture message rather than spending several minutes creating a misleading dot cloud. After COLMAP tracks the cameras, a second scale-independent baseline check catches a 360-degree pan taken from one spot. Recording for longer or turning in place does not add the parallax needed for 3D geometry.

Older saved artifacts created before this check are kept locally, but scans with fewer than four registered camera views are labelled **Needs rescan** in the PC library and open rescan guidance instead of the 3D viewer.

For a scan with at least 12 registered views and 1,000 sparse points, the desktop viewer may offer an optional **observed coverage estimate**. It uses robust 2nd-98th percentile bounds of real COLMAP points and is deliberately separate from the model. It does not guess wall positions, does not create a mesh, has no real-world scale, and is never used for analysis, measurements, or reports.

For accepted walk-throughs, SpatialMind also derives a relative Y-up coordinate frame from the camera path before packaging the point cloud. This makes the desktop grid horizontal with the observed camera motion and places the lower observed point percentile on that grid. The grid is a viewing aid, not a measured floor plan or a metre scale. Detailed fusion retains depth points seen in at least two calibrated views, while Quick retains four; dense point clouds are additionally filtered only for isolated depth-map floaters. No points are added and no missing wall is guessed.

The latest detailed validation used 38 selected views from the supplied moving phone capture, tracked 35 camera views (92%), and produced 366,539 filtered dense reconstruction points plus a 38,917-vertex, 71,001-face surface mesh. It passed the coverage gate and received the relative camera-path grid frame. The inclusive two-view Detailed fusion recovered substantially more observed detail than the older three-view setting; the Quick path stays stricter to limit noise. This full quality rebuild took about 12 minutes on the local PC, so Detailed scan is quality-first rather than a fixed-duration guarantee and currently exceeds the five-minute target for this scan. Final quality still depends on real camera movement, coverage, light, texture, and GPU workload. A close-up, blurry, low-overlap, fixed, or rotate-in-place video can correctly fail even if it is long.

## Architecture

```text
Phone browser
  -> records or selects a video
  -> reaches the PC frontend through a development HTTPS tunnel

PC: Next.js frontend
  -> forwards browser requests to the private FastAPI service
  -> provides phone capture UI, desktop library, and Three.js viewer

PC: FastAPI backend
  -> stores source video and reconstruction assets
  -> extracts and filters frames
  -> inserts bounded bridge views at low-overlap turns
  -> rejects mostly fixed recordings before reconstruction
  -> runs COLMAP, with one bounded detailed-scan recovery retry when registration is weak
  -> validates camera baseline and aligns accepted geometry to a relative horizontal frame
  -> runs local YOLO detection
  -> creates scene facts, floor plan, and PDF report
  -> asks the local Ollama model from saved scene facts

PC storage: backend/uploads/<scan-id>.<video-extension>
  -> original captured video

PC working data: backend/runs/<scan-id>/images/
  -> selected clarified frames, frame-preparation.json, and reconstruction intermediates

PC working data: backend/runs/<scan-id>/source-images/
  -> untouched paired phone frames used for dense depth and model colour

PC completed scan: backend/models/<scan-id>/
  -> point-cloud.ply
  -> mesh.ply and mesh.obj when a real surface mesh exists
  -> model.glb
  -> reconstruction.json (model type, selected COLMAP component, capture evidence, and an optional coverage estimate)
  -> frame-registration.json (per-frame preparation facts and final COLMAP registration results)
  -> analysis.json, floor-plan.svg, and spatialmind-report.pdf only when capture evidence supports room analysis
```

The phone does not load the full GLB, point cloud, mesh, or original video. It receives the lightweight companion data and can request the generated floor plan or report when the user chooses to view them.

## See a reconstruction on the PC

Open the app on the processing computer:

```text
http://localhost:3000/library
```

Select a completed scan and choose **Open 3D viewer**. Surface meshes offer orbit, zoom, front/top/perspective presets, and wireframe. The mesh view hides supporting dense points by default so the reconstructed structure is readable; use **Observed detail** to inspect the real points behind it. A point cloud is still real reconstruction output, but it is not a closed surface, so wireframe is deliberately unavailable.

When a scan has sufficient tracking evidence, the desktop viewer can offer a collapsed **Coverage estimate** toggle. The amber box is fitted around observed point-cloud extent only. It is not a room shell or a metre measurement. If the camera path supports it, the grid is aligned to the relative camera-motion plane; it is still not a metre scale.

The phone result view is intentionally lightweight. It contains the scan status plus floor plan, report, detected objects, and local assistant only when the capture evidence supports them. Use the PC library to see the full 3D model. A nearly still recording is instead shown as a rescan prompt; it is not treated as a 3D room.

## Run SpatialMind locally

### Easiest local start

From the project root, this starts any missing local services without touching saved scans:

```powershell
cd C:\Users\Ryann\Documents\SpatialMind
powershell -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

The launcher handles Windows paths such as `C:\Program Files\nodejs\npm.cmd`, builds the frontend when needed, and serves the verified production frontend rather than a changing development asset. This keeps phone tunnel CSS and JavaScript URLs stable. The same command starts both the API and frontend without manually opening extra terminals.

It starts Ollama with models in `D:\SpatialMind\models`, FastAPI on port 8000, and Next.js on port 3000. It prints the PC application and library URLs. If a service is already listening, the script leaves it alone.

### Separate terminal tabs

Use these only when you want to start services manually.

1. Local AI (only when Ollama is not already running):

```powershell
$env:OLLAMA_MODELS = "D:\SpatialMind\models"
& "D:\SpatialMind\Ollama\ollama.exe" serve
```

2. Backend:

```powershell
cd C:\Users\Ryann\Documents\SpatialMind\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

3. Frontend development server (use this only while actively editing the frontend):

```powershell
cd C:\Users\Ryann\Documents\SpatialMind\frontend
npm.cmd run dev
```

For the stable local server used by the launcher, first run `npm.cmd run build` after frontend edits, then run `npm.cmd run start`.

### Connect a phone

Leave the backend private. Tunnel the frontend only:

```powershell
cloudflared tunnel --protocol http2 --url http://localhost:3000
```

Open the generated `https://...trycloudflare.com/scan` address on the phone. A quick tunnel URL changes each time Cloudflare Tunnel is restarted, so use the URL currently printed by that tunnel terminal.

The phone only calls the frontend's same-origin `/api` routes; those routes forward to the private API on the PC. `frontend/.env.local` therefore uses `SPATIALMIND_API_URL=http://127.0.0.1:8000`. Do not put a temporary `trycloudflare.com` address in `NEXT_PUBLIC_API_URL`: it is not needed and becomes stale whenever the tunnel restarts. The HTTPS tunnel is important for phone camera permission; a phone browser will not normally allow camera capture from a plain `http://` local-network address.

### If Next.js looks unstyled or shows a bootstrap error

Stop the SpatialMind frontend terminal, then run:

```powershell
cd C:\Users\Ryann\Documents\SpatialMind\frontend
Remove-Item -Recurse -Force .next
npm.cmd run dev
```

Reload the same phone tunnel URL after the frontend says it is ready. This clears generated Next.js files only; it does not delete source files or scans.

### Publishing the source safely

The repository's `.gitignore` intentionally excludes local environment files, uploaded room videos, completed scans, generated reports, local databases, downloaded model weights, Python/Node dependencies, and COLMAP binaries. This keeps private capture data and machine-specific secrets out of version control. A fresh clone uses the setup instructions above to install dependencies and create its own local runtime data.

## Local AI and data safety

SpatialMind uses **Qwen2.5 3B** with Ollama:

```text
D:\SpatialMind\Ollama
D:\SpatialMind\models
```

It costs nothing to use locally and keeps chat context on the PC. The assistant receives saved scene facts rather than an invented room description. A response guard keeps uncalibrated measurements in reconstruction units, so the local model cannot silently convert them into metres.

## Verification

Run the frontend production build after frontend changes:

```powershell
cd C:\Users\Ryann\Documents\SpatialMind\frontend
npm.cmd run build
```

The frontend currently uses Next.js 15.5.19 with React 18.2. The 3D viewer uses Three.js directly rather than a React renderer bridge, avoiding a browser-runtime compatibility issue and removing 66 unused transitive packages. The final dependency audit has no high or critical production advisories. It still reports a moderate advisory in the PostCSS copy bundled inside Next.js; npm reports no compatible automatic fix for it. Keep Next.js patched, and do not use untrusted CSS as application input.

With the backend and frontend running, perform the integrated smoke test:

```powershell
cd C:\Users\Ryann\Documents\SpatialMind
.\backend\.venv\Scripts\python.exe tests\smoke_test.py --frontend --model audit-current-full --include-chat
```

The smoke test checks health, library/model metadata, the saved GLB, scene facts, object list, SVG floor plan, PDF report, frontend proxy routes, and a local AI response. It also rejects metric-unit output for an uncalibrated scan.

## How the technology is used

| Software or method | Why it is used |
| --- | --- |
| React 18.2, Next.js 15.5.19, TypeScript | A maintainable responsive UI for desktop and phone browsers. React 18.2 and its matching type packages keep the UI under strict TypeScript checks. |
| Tailwind CSS | Consistent layout and the calm glass-card visual design. |
| FastAPI and Python | Typed upload, job, model, report, and chat APIs. |
| OpenCV | Video decoding, WebM timestamp probing, sharp-frame selection, local contrast clarification, feature-readiness comparison, and capture checks. |
| COLMAP | Camera tracking, sparse geometry, dense depth, and surface reconstruction. |
| NVIDIA CUDA | Accelerates feature matching and dense reconstruction on the RTX 2050. |
| Three.js, GLTFLoader, and OrbitControls | Renders the saved GLB directly in the desktop browser with orbit, zoom, pan, viewpoint, wireframe, and an optional clearly labelled coverage-estimate overlay. It avoids a React renderer bridge, making the viewer smaller and more stable. |
| trimesh and NumPy | Validate and export point clouds and meshes, convert GLB assets, and fit the optional robust observed-point coverage envelope. |
| YOLO11n through Ultralytics | Local object detection from scan imagery. Its cache is kept under `backend/.ultralytics/`. |
| Ollama and Qwen2.5 3B | Free local spatial assistant with no cloud API key required. |
| ReportLab | Generates PDF room reports. |
| Cloudflare Tunnel | Gives a phone HTTPS access to the local frontend during development. |
| Blender (optional) | Can be used for visual inspection or post-processing of a surface mesh. |

## Capture guidance

1. Choose **Quick Preview** for the fastest 18-28-view attempt, or **Detailed** for the 24-42-view attempt.
2. Record one slow loop of the whole room. A 40-second Quick scan or 60-second Detailed scan is a good target.
3. Start from a doorway or corner, then keep moving steadily.
4. Keep walls, corners, doors, windows, and textured furniture in view.
5. Preserve around 50 percent overlap from one viewpoint to the next.
6. Avoid filming one small object, blank walls, dark areas, reflections, abrupt turns, and motion blur.
7. Do not stay in one spot. Even a long, sharp video of one door or part of a bed cannot be reconstructed into room depth.
8. Do not simply turn 360 degrees in place. Walk a small loop or step between viewpoints so the same door, wall, and furniture are seen from different positions.

Long recordings do not automatically improve results. Overlapping views of textured room features are what let camera tracking and 3D geometry work.

## Current limits

- A normal phone video has no absolute scale by itself. Add a known-size marker, phone depth sensor, or LiDAR before treating measurements as real-world metres.
- Quick Preview is optimized for speed, not a guarantee. Weak footage may correctly fail sparse camera tracking.
- A mostly stationary recording is rejected before COLMAP. It needs physical camera movement plus overlapping room views; duration alone does not create 3D information.
- A rotate-in-place 360-degree pan can pass the image-motion check but still has no useful camera baseline. SpatialMind rejects it after camera tracking rather than presenting a collapsed dot cloud as a room.
- Detailed mode uses guided sequential matching over a bounded 12-view temporal window, plus bounded bridge-frame selection, to stay practical on the local 4 GB RTX 2050. Only a weak first pass can trigger one all-pairs recovery retry, so those difficult scans may take longer than a normal Detailed scan. It cannot guarantee one exact completion time for every room.
- A real point cloud is not a watertight room mesh. The optional observed coverage estimate is a visual aid only, not an inferred room shell or a verified measurement.
- The app withholds floor plans, reports, object-based room conclusions, and grounded chat when camera-registration evidence is weak, even if a GLB exists. That prevents a disconnected hallway or close-up from being described as a complete room.
- The current floor plan is a footprint schematic. Furniture locations are not yet mapped into it.
- YOLO only reports classes it recognizes at sufficient confidence. It can miss objects, especially in dim or occluded footage.
- Older saved artifacts without current capture-evidence metadata are explicitly view-only in the library. They remain available for inspection or export, but cannot unlock scene facts, plans, reports, or chat.
- Microsoft Store Blender may block unattended headless usage. A portable or standard Blender installation is safer if automated post-processing is required.

## Product direction

SpatialMind is intended to grow into a **private spatial intelligence platform**, not merely a 3D viewer. These are planned directions, not current claims:

- calibrated measurements using a reference marker, phone depth, or LiDAR;
- incremental reconstruction that shows a coarse model before refinement finishes;
- object localization and object-aware floor plans;
- export workflows for Blender, Unity, Unreal, and game-development pipelines;
- account-backed projects, named scans, history, sharing controls, quotas, encrypted backups, and LAN/private-PC modes.

## Project structure

```text
SpatialMind/
  frontend/         Next.js UI, phone capture, desktop viewer, API proxy
  backend/          FastAPI, reconstruction, local AI, detection, reports
  ai/               Local AI guidance
  reconstruction/   Reconstruction notes and tooling
  vision/           Vision notes and tooling
  database/         Reserved persistent-data layer
  docs/             Product and engineering documentation
  scripts/          Local startup helper
  tests/            Automated smoke test
  tools/            COLMAP distributions and supporting tools
```

## How Codex & GPT-5.6 were used

This project was developed using Codex powered by GPT-5.6 Terra as an AI software engineering partner throughout the entire development process. Rather than using AI only for code generation, I relied on Codex to accelerate the full software development lifecycle—from planning and architecture to implementation, debugging, testing, and refinement.

GPT-5.6 Terra was used within Codex to break down the project into manageable development tasks, generate project scaffolding, implement core modules, integrate different components, and rapidly prototype new features. It also helped troubleshoot runtime errors, suggest optimizations, refactor code for maintainability, and identify edge cases that improved the robustness of the application.

Beyond implementation, Codex assisted with architectural decisions, evaluating different approaches for real-time 3D reconstruction, reviewing code quality, generating documentation, and creating a structured development workflow. By iterating with GPT-5.6 Terra inside Codex, I was able to experiment with multiple implementation strategies, compare trade-offs, and converge on a cleaner, more scalable solution.

The final application is the result of an AI-assisted engineering workflow where Codex, powered by GPT-5.6 Terra, accelerated development while I directed the product vision, validated design decisions, integrated components, tested functionality, and iteratively refined the system into a complete working solution.

## Documentation rule

Whenever a feature, dependency, command, architecture choice, limitation, or user-visible behavior changes, update this README in the same change. Keep the present capabilities and limits factual; do not describe future work as complete.

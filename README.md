# SpatialMind

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-tested%20with%203.14-3776AB.svg)](#quickstart)
[![Node.js](https://img.shields.io/badge/Node.js-22%2B-339933.svg)](#quickstart)
[![Platform](https://img.shields.io/badge/Desktop-Windows%20%2B%20WSL2-0078D4.svg)](#quickstart)

**Record a room. Inspect its 3D structure. Explore disasters. Send a robot through the aftermath.**

SpatialMind connects phone capture, computer vision and robotics in one local workflow. A PC reconstructs observed geometry, fits defined room structures and assigns object and material labels. The browser explores fire, flood and earthquake reference scenarios; Gazebo adds obstacle-aware navigation and package retrieval.

## See it in action

[![SpatialMind preview: phone capture, defined structure, fire, flood, earthquake and Gazebo package retrieval](docs/media/spatialmind-demo.gif)](docs/media/spatialmind-demo.mp4)

**[Watch the 39-second silent demo](docs/media/spatialmind-demo.mp4)** · [Setup](#quickstart) · [User guide](HOW_TO_USE_SPATIALMIND.txt) · [Architecture](docs/architecture.md)

The edited demo uses recorded application output: the phone capture page, a saved hostel structure, archived SpatialMind disaster examples, and a Gazebo rescue mission. The archived disaster examples and hostel mission are different saved rooms, not one continuous scan-to-robot run. The hostel structure is a reviewed video-derived approximation with reference dimensions.

This is an exploratory digital-twin and robotics project. Hazard results are illustrative, not building-safety predictions. Observations, fitted geometry, estimated identities and physical assumptions keep separate provenance.

## Recorded results

| Check | Recorded result | What it establishes |
| --- | --- | --- |
| Material projection on a real scan | **26,303 / 71,001 faces (37.05%)** labeled from four calibrated views | Coverage of the reconstructed surface; not measured classification accuracy |
| Recorded-view texture projection | **86.89%** face coverage in a **4096 × 4096** atlas | How much geometry received source-camera RGB; not geometric reconstruction accuracy |

These are individual recorded runs, not general performance guarantees. See [verification evidence and remaining limits](docs/implementation-phases.md#current-evidence). Automated checks cover geometry, provenance, numerical reference behavior, API workflows and robot planning; commands to run them are [below](#development-and-verification).

## Quickstart

**Windows + PowerShell · Python 3.14 · Node.js 22+** is the exercised desktop environment. Gazebo additionally needs WSL2 Ubuntu 24.04 and WSLg. Dense COLMAP reconstruction needs compatible NVIDIA/CUDA tools; CPU-only setup does not provide equivalent dense reconstruction.

```powershell
git clone https://github.com/RyannB01/SpatialMind.git
cd SpatialMind
python -m venv backend/.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-materials.txt
Copy-Item backend/.env.example backend/.env
Copy-Item frontend/.env.local.example frontend/.env.local
cd frontend
npm.cmd ci
npm.cmd run build
cd ..
```

Complete the [COLMAP and model-weight setup](#2-install-reconstruction-tools-and-model-weights) before processing a recording, then start the application:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

Open [SpatialMind](http://localhost:3000), the [model library](http://localhost:3000/library), or the [API documentation](http://localhost:8000/docs). Gazebo and Ollama are optional for the website.

**Trying it without a room recording?** Watch the bundled demo first. Private scans and prepared missions are not bundled; a working model requires your own recording or a supported imported scan. The demo media does not populate the model library.

## What it does

- **Capture a room:** upload a video or record through a private HTTPS phone-capture gateway. Registered RGB-D packages are supported separately.
- **Recover geometry:** select overlapping frames, register cameras with COLMAP, and reconstruct observed surfaces.
- **Build defined structures:** fit room surfaces and object assemblies from available geometry, outlines and recognition evidence.
- **Identify objects and materials:** project YOLO instance masks and pinned SegFormer predictions into 3D, combining observations across views. Estimates fill otherwise unclassified objects without overwriting established identities.
- **Inspect the environment:** orbit the model, inspect labels and confidence, calibrate scale with a measured distance, and manage model versions.
- **Explore hazards:** run earthquake, material-fire and flood reference scenarios with time playback, object movement and material-dependent responses.
- **Export for robotics:** generate geometry, labels and Gazebo assets; build normal-patrol and post-disaster package-retrieval missions.
- **Keep processing local:** assets and job metadata stay on the PC. Optional spatial chat uses Ollama or a separately configured API.

## Architecture

```mermaid
flowchart LR
    A[Phone video or registered RGB-D] --> B[Frame preparation and camera registration]
    B --> C[Observed 3D geometry]
    C --> D[Object and material recognition]
    D --> E[Defined room structure and provenance]
    E --> F[Browser inspection and hazard scenarios]
    F --> G[Geometry and Gazebo export]
    G --> H[Recorded hazard replay]
    H --> I[Aftermath collision geometry]
    I --> J[A* robot navigation and package retrieval]
```

The website communicates with FastAPI through same-origin routes. SQLite stores projects, tasks and versions; large artifacts remain files. Heavy reconstruction and simulation jobs use a bounded worker. The robot runs in Gazebo, not in the browser.

See [architecture](docs/architecture.md) and [implementation status](docs/implementation-phases.md) for details.

## Technology

| Area | Components |
| --- | --- |
| Web application | Next.js, React, TypeScript, Tailwind CSS |
| 3D rendering | Three.js |
| API and storage | Python, FastAPI, SQLite |
| Vision and reconstruction | OpenCV, COLMAP, PyTorch, YOLO11s-seg, SegFormer |
| Geometry and numerical methods | NumPy, SciPy, trimesh |
| Object simulation | Rapier 3D, component heat and flood models |
| Robotics | Gazebo Jetty / Sim 10, Gazebo Transport, grid-based A* |
| Optional chat | Ollama |
| Phone connectivity | Capture-only gateway and optional Cloudflare tunnel |

## Full setup

The current desktop workflow targets **Windows with PowerShell**. Gazebo runs through **WSL2 Ubuntu 24.04 with WSLg**. The project has been exercised with Python 3.14 and Node.js 22 or newer. Dense COLMAP reconstruction needs a compatible NVIDIA/CUDA installation; a CPU-only installation does not provide equivalent dense reconstruction.

### 1. Install application dependencies

Run the application dependency commands in [Quickstart](#quickstart). Keep credentials in the local environment files. They are ignored by Git; the committed examples contain no secrets. Set `SPATIALMIND_ENABLE_YOLO=1` after installing the object checkpoint.

### 2. Install reconstruction tools and model weights

Place the COLMAP Windows distributions under:

```text
tools/colmap/COLMAP.bat
tools/colmap-cuda/COLMAP.bat
```

Keep each distribution's supporting DLLs and plugins with it. The CUDA build is preferred when present. An absolute `SPATIALMIND_TOOL_ROOT` in `backend/.env` can override the default project-local tools directory.

Download the official YOLO segmentation checkpoint into the model directory:

```powershell
New-Item -ItemType Directory -Force backend/checkpoints | Out-Null
Push-Location backend/checkpoints
& ..\.venv\Scripts\python.exe -c "from ultralytics import YOLO; YOLO('yolo11s-seg.pt')"
Pop-Location
```

Material inference uses `AllanK24/segformer-b5-finetuned-apple-dms-v2-run1`, pinned to revision `668c2c1931a7b039f447e85bfb03d51af948f142`. The first material run downloads the checkpoint to `backend/checkpoints`; subsequent runs use that cache. Downloading dependencies and weights requires internet access. See the [COLMAP project](https://github.com/colmap/colmap) and [Ultralytics segmentation documentation](https://docs.ultralytics.com/tasks/segment/) for their tools and model terms.

### 3. Start SpatialMind

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

Open **http://localhost:3000**. The library is at **http://localhost:3000/library** and the API documentation is at **http://localhost:8000/docs**.

The launcher uses the current project directory and starts the backend and frontend. Ollama is optional: if installed locally or on `PATH`, it can be started for chat; its absence does not block scanning or simulation. The configured default chat model is `qwen2.5:3b` and must be installed separately.

For manual startup in two terminals:

```powershell
# Backend, from the project root
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --env-file .env
```

```powershell
# Frontend, from the project root
cd frontend
npm.cmd run start
```

## Using the application

1. Record a slow room walkthrough with overlapping views and real camera translation. Include corners, floor-wall junctions and furniture from several positions.
2. Upload it at `/scan`, or use the phone capture flow described in the [user guide](HOW_TO_USE_SPATIALMIND.txt).
3. Open the completed model from the library. Inspect its structure, object identities, material provenance and geometry warnings.
4. Where available, calibrate scale using a measured distance before interpreting metric results.
5. Open the hazard lab, select a scenario, run it and inspect the time history. A new parameter set requires a new run.
6. Use the full geometry/labels/Gazebo export when creating a robotics mission.

Incomplete coverage, blur or a rotate-in-place recording can prevent a usable reconstruction. The program reports those limitations instead of treating missing observations as measurements.

## Gazebo robot missions

Gazebo is optional for the website. Install WSL Ubuntu 24.04, complete its first-run setup, then run the included installer inside that distribution as root:

```powershell
$linuxProject = (wsl -d Ubuntu-24.04 -- wslpath -a -- $PWD.Path.Replace('\','/')).Trim()
wsl -d Ubuntu-24.04 -u root -- bash "$linuxProject/scripts/install-gazebo-wsl.sh"
wsl -d Ubuntu-24.04 -u root -- apt-get install -y python3-numpy python3-protobuf python3-gz-transport15 python3-gz-msgs12
```

Export a defined room from SpatialMind and save the full ZIP under `exports/imports`. Build its missions:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\new-gazebo-mission.ps1 -Source .\exports\imports\room.zip -Name my-room -Hazard all -Severity strong -HorizontalFactor 1
```

Run a robot mission:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Folder .\exports\missions\my-room -Hazard earthquake -Mode rescue
```

| Mode | Behavior |
| --- | --- |
| `normal` | Patrol in the intact room |
| `disaster` | Replay the computed hazard, then stop; the robot stays parked |
| `aftermath` | Display the saved damaged environment |
| `rescue` | Navigate the aftermath, collect the package and return it to base |
| `all` | Normal patrol, hazard replay, then retrieval |

Close an earlier mission window before starting another. The launcher starts both Gazebo and the controller; opening an SDF alone does not start robot navigation. `-HorizontalFactor 1` preserves exported horizontal dimensions; enlargement is an explicit option.

For a website-to-robot walkthrough using a saved model already in this installation:

```powershell
powershell -ExecutionPolicy Bypass -File .\RUN_EARTHQUAKE_DEMO.ps1 -MissionFolder .\exports\missions\my-room\earthquake
```

That helper requires the mission's source model to exist in the local SpatialMind library. For an externally imported ZIP whose original model is unavailable, use the suite launcher directly. Private scans and prepared missions are not bundled in the Git repository.

## Scope and limitations

- Observed surfaces, fitted geometry, estimated categories and physical assumptions have different provenance. A surface label does not establish concealed construction or reinforcement.
- RGB-only reconstruction does not establish measured dimensions. Incomplete surfaces and misclassification remain possible.
- Hazard models are exploratory reference scenarios, not validated building-safety predictions, combustion/smoke CFD or a resolved flowing-water solver.
- Gazebo hazard motion is recorded replay of the computed response. The robot is parked during replay; collisions are restored before live aftermath navigation. This does not test robot survival during collapse.
- Robot navigation uses known geometry and simulator poses. It does not implement onboard SLAM, LiDAR mapping or camera-based autonomous localisation.
- The robot checks obstacle clearance, pickup and delivery, but a traversable route is not guaranteed for every room or damage pattern.

## Development and verification

The library distinguishes defined structures from observed geometry and opens an
available structure directly in the hazard lab. Scene-analysis errors distinguish
missing analysis, access restrictions and service failures rather than assuming
every unavailable result is a sparse scan.

```powershell
.\backend\.venv\Scripts\python.exe -m compileall -q backend/app
.\backend\.venv\Scripts\python.exe -m pytest tests -q
cd frontend
npm.cmd run build
```

With the application running, check the local stack from the project root:

```powershell
.\backend\.venv\Scripts\python.exe tests/smoke_test.py --frontend
```

A fresh, empty library checks application services without claiming a model was
validated. Add `--require-model` to require a completed scan, or `--model <id>` to
check a particular saved model. `--include-chat` additionally requires persisted
scene analysis and a configured chat provider. Fitted structures can have different
capture metadata from raw photogrammetry observations.

The [repository consistency audit](docs/repository-audit.md) records the review of
older files. Unused placeholder folders and an orphaned Blender conversion helper
were removed; reconstruction exports through the current backend pipeline.

Tests cover geometric identity and provenance, recognition/estimation boundaries, numerical reference behavior, API workflows, visibility and robot planning. Passing these checks does not establish real-world reconstruction accuracy or disaster-response validity.

## Repository layout

```text
backend/app/       API, reconstruction, semantics and scenario computation
frontend/          Browser application, viewer and Rapier helpers
scripts/           Setup, model utilities, mission builders and controllers
tests/             Automated checks
docs/              Architecture, data contracts and model assumptions
```

Local environment files, uploaded videos, generated models, exported missions, weights, tools, databases and installed runtimes are intentionally ignored. A fresh clone needs its own setup and captured or imported room.

## Technical documentation

- [Architecture](docs/architecture.md)
- [Implementation status](docs/implementation-phases.md)
- [Registered RGB-D package format](docs/rgbd-package.md)
- [Object behavior](docs/object-behavior.md)
- [Material fire model](docs/material-fire.md)
- [Wall cracking](docs/wall-cracking.md)
- [Solid domain format and solver](docs/solid-domain.md)

## Contributing

Issues and pull requests are welcome. For a reconstruction or simulation issue, include the affected stage, software and hardware versions, capture conditions, expected behavior and relevant logs. Share a minimal reproducible example when possible; remove credentials and private room data before uploading attachments.

Run the relevant [verification commands](#development-and-verification) for code changes and update this README when capabilities, setup or limitations change.

## License

SpatialMind's original project code is available under the [MIT License](LICENSE), copyright © 2026 Ryann Binoy.

Third-party libraries, tools, model weights and datasets retain their own licenses. In particular, check Ultralytics' license and the SegFormer checkpoint's upstream terms before reuse or redistribution; the project MIT license does not relicense those components. Uploaded scans and generated room data are not supplied by this repository. Demo media is provided to illustrate the project and does not grant rights to the underlying private scan data.

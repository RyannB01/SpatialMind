"""Build a lean, verifiable IR runtime handoff without credentials or caches."""
from pathlib import Path
import hashlib
import json
import zipfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'output' / 'ir-project'
TOOL_ROOT = ROOT / 'tools'
MODEL = '721058fc-4830-4a8e-ae67-97fc254ffada'
SCRIPTS = ['build-gazebo-mission.py', 'build-gazebo-suite.py',
           'gazebo-disaster-playback.py', 'gazebo-mission-session.py',
           'run-gazebo-mission.py', 'install-gazebo-wsl.sh', 'repair-wslg.sh',
           'run-gazebo-wsl.sh', 'start-gazebo.ps1', 'start-gazebo-mission.ps1',
           'start-gazebo-suite.ps1', 'new-gazebo-mission.ps1', 'manage-users.py',
           'demonstrate-earthquake.ps1', 'prepare-earthquake-demo.py']

SETUP = r'''param([switch]$SkipBuild)
$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command python -ErrorAction SilentlyContinue)) { throw 'Install Python 3.14 (64-bit) with python on PATH, then rerun.' }
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Install Node.js 22 or newer with npm, then rerun.' }
if (-not (Test-Path backend/.venv/Scripts/python.exe)) {
    & python -m venv backend/.venv
    if ($LASTEXITCODE -ne 0) { throw 'Python environment creation failed.' }
}
& ./backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-materials.txt
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }
Push-Location frontend
try {
    & npm.cmd ci
    if ($LASTEXITCODE -ne 0) { throw 'Node dependency installation failed.' }
    if (-not $SkipBuild) {
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
    }
} finally { Pop-Location }
if (-not (Test-Path backend/.env)) {
    $modelPath=Join-Path $PSScriptRoot 'backend/checkpoints/models--AllanK24--segformer-b5-finetuned-apple-dms-v2-run1/snapshots/668c2c1931a7b039f447e85bfb03d51af948f142'
    @"
SPATIALMIND_LOCAL_LLM=ollama
OLLAMA_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:3b
SPATIALMIND_ENABLE_YOLO=1
SPATIALMIND_AUTO_STRUCTURE=1
SPATIALMIND_AUTH_REQUIRED=0
SPATIALMIND_TOOL_ROOT=$($PSScriptRoot.Replace('\','/'))/tools
SPATIALMIND_OBJECT_MODEL=$($PSScriptRoot.Replace('\','/'))/backend/checkpoints/yolo11s-seg.pt
SPATIALMIND_MATERIAL_MODEL=$($modelPath.Replace('\','/'))
"@ | Set-Content -LiteralPath backend/.env -Encoding UTF8
}
Write-Host 'Setup complete. Run START.ps1. See START_HERE.txt for Gazebo and phone setup.'
'''

START = r'''$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
$python=Join-Path $PSScriptRoot 'backend/.venv/Scripts/python.exe'
if (-not (Test-Path $python)) { throw 'Run SETUP.ps1 first.' }
if (-not (Test-Path frontend/.next/BUILD_ID)) { throw 'Run SETUP.ps1 to build the website first.' }
function Listening($port) {
    return $null -ne ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | Where-Object Port -eq $port)
}
if (-not (Listening 8000)) {
    Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000','--env-file','.env') -WorkingDirectory (Join-Path $PSScriptRoot 'backend') -WindowStyle Hidden
}
if (-not (Listening 3000)) {
    $npm=(Get-Command npm.cmd -ErrorAction Stop).Source
    Start-Process -FilePath $env:ComSpec -ArgumentList @('/d','/c',('""'+$npm+'" run start -- --hostname 127.0.0.1 --port 3000"')) -WorkingDirectory (Join-Path $PSScriptRoot 'frontend') -WindowStyle Hidden
}
Write-Host 'Services starting. Open http://localhost:3000 after a few seconds.'
Write-Host 'Optional chat requires a separately installed Ollama server with qwen2.5:3b.'
'''

GUIDE = r'''SPATIALMIND + GAZEBO: IR PROJECT RUNTIME PACKAGE

Extract the SpatialMind folder to a local drive. D:\SpatialMind is recommended
because the detailed user guide uses that path. On this PC that folder already
contains the project: extract elsewhere first if preserving your existing work.
Replace D:\SpatialMind in guide commands if using another folder.

1. ONE-TIME WINDOWS SETUP
Install 64-bit Python 3.14 and Node.js 22 or newer, with both on PATH.
Open PowerShell inside this extracted SpatialMind folder:
  powershell -ExecutionPolicy Bypass -File .\SETUP.ps1
Internet is required to install Python/npm dependencies. Existing virtual
environments and node_modules are deliberately excluded because they are
machine-specific. YOLO and the SegFormer checkpoint, COLMAP CPU/CUDA tools,
frontend lockfile and all runtime source are included.

2. START SPATIALMIND
  powershell -ExecutionPolicy Bypass -File .\START.ps1
Open http://localhost:3000/library
The included hostel demo is model 721058fc-4830-4a8e-ae67-97fc254ffada:
  http://localhost:3000/lab/721058fc-4830-4a8e-ae67-97fc254ffada
The library discovers the included saved model. User accounts, old databases,
private source videos and unrelated scans are excluded. New runtime storage is
created automatically. This demo is the existing video-reviewed room proxy;
future scans use the automatic structure pipeline. Its source video and dense
camera run are not included, so use a new scan for reconstruction/refinement.
New dense scans require compatible NVIDIA CUDA hardware for COLMAP stereo.
Ollama is optional for chat: install separately, run ollama serve and
ollama pull qwen2.5:3b. Scanning, scenarios and Gazebo do not require chat.

3. ONE-TIME GAZEBO SETUP (Windows 11 with WSLg)
In an Administrator PowerShell, install WSL Ubuntu if not already installed:
  wsl --install -d Ubuntu-24.04
Restart Windows if requested and complete Ubuntu's initial user setup.
Back in PowerShell in this project folder:
  $linuxProject = (wsl -d Ubuntu-24.04 -- wslpath -a -- $PWD.Path.Replace('\','/')).Trim()
  wsl -d Ubuntu-24.04 -u root -- bash "$linuxProject/scripts/install-gazebo-wsl.sh"
  wsl -d Ubuntu-24.04 -u root -- apt-get install -y python3-numpy python3-protobuf python3-gz-transport15 python3-gz-msgs12
  wsl -d Ubuntu-24.04 -- python3 -c "from gz.transport import Node; from gz.msgs.twist_pb2 import Twist; import numpy"
The installer configures the official Gazebo repository and installs Jetty.
The final import check must succeed before running the robot.

4. RUN THE PREBUILT DEMO: NO REBUILD REQUIRED
Run ONE of these PowerShell commands at a time; close Gazebo before the next:
  powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Hazard earthquake -Mode normal
  powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Hazard earthquake -Mode all
  powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Hazard fire -Mode all
  powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Hazard flood -Mode all
Modes: normal = patrol; disaster = event replay; aftermath = damaged room;
rescue = aftermath robot retrieval; all = full sequence.
The robot exists only in Gazebo. Hazard motion is recorded reference replay;
aftermath collisions are restored before the live robot mission. Debris remains.
The demo is 2x wider/longer, with original height. Dimensions are reference scale.

5. NEW SCANS, PHONE HTTPS AND YOUR OWN EXPORTED ROOMS
Read HOW_TO_USE_SPATIALMIND.txt, sections 2-7. Use START.ps1 instead of the old
start-local.ps1 mentioned there; START.ps1 is the portable package launcher.
Install cloudflared separately if using phone capture. The guide's gateway and
tunnel commands are unchanged. Generated private tokens are never prepackaged.
Export the FULL Gazebo package from SpatialMind. Save it in exports/imports.
  powershell -ExecutionPolicy Bypass -File .\scripts\new-gazebo-mission.ps1 -Source .\exports\imports\your-room.zip -Name your-room-v1 -Hazard all -Severity strong -HorizontalFactor 1
  powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Folder .\exports\missions\your-room-v1 -Hazard fire -Mode all
The builder uses the exported geometry; it does not manually rebuild the room.

CONTENTS / EXCLUSIONS
Includes runtime source, dependency manifests, model weights, COLMAP tools,
one saved demo structure, its three ready-to-run Gazebo missions and guides.
Excludes .git, caches, installed environments, recordings, old scans/exports,
reports/PPT/video, authoring scripts, credentials, personal login database,
logs and historical result traces. Gazebo/WSL, Node/Python and optional
Cloudflare/Ollama are system installations and must be installed separately.
MANIFEST.json lists every packaged file, size and SHA-256 for integrity checks.
'''


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    files = {}
    def add_tree(source, dest, skip=lambda p: False):
        for p in sorted(source.rglob('*')):
            if p.is_file() and not skip(p.relative_to(source)):
                files[str(Path(dest) / p.relative_to(source)).replace('\\', '/')] = p
    common = lambda p: any(x in {'__pycache__', '.next', 'node_modules', '.pytest_cache'} for x in p.parts) or p.suffix in {'.pyc', '.log'} or (p.name.startswith('.env') and p.name != '.env.example')
    add_tree(ROOT/'backend/app', 'backend/app', common)
    add_tree(ROOT/'frontend', 'frontend', common)
    for p in (ROOT/'backend').glob('requirements*.txt'): files['backend/'+p.name] = p
    files['backend/.env.example'] = ROOT/'backend/.env.example'
    for name in SCRIPTS: files['scripts/'+name] = ROOT/'scripts'/name
    files['README.md'] = ROOT/'README.md'
    files['RUN_EARTHQUAKE_DEMO.ps1'] = ROOT/'RUN_EARTHQUAKE_DEMO.ps1'
    files['HOW_TO_USE_SPATIALMIND.txt'] = ROOT/'HOW_TO_USE_SPATIALMIND.txt'
    add_tree(ROOT/'backend/models'/MODEL, 'backend/models/'+MODEL,
             lambda p: p.parts[0] == 'simulations' or p.name == 'export.zip' or common(p))
    checkpoint = ROOT/'backend/checkpoints'
    files['backend/checkpoints/yolo11s-seg.pt'] = checkpoint/'yolo11s-seg.pt'
    model_cache = 'models--AllanK24--segformer-b5-finetuned-apple-dms-v2-run1'
    add_tree(checkpoint/model_cache/'snapshots', 'backend/checkpoints/'+model_cache+'/snapshots')
    for tool in ['colmap', 'colmap-cuda']: add_tree(TOOL_ROOT/tool, 'tools/'+tool, common)
    suite = ROOT/'exports/missions/hostel-enhanced'
    skip_names = {'debug-inventory.json','playback-create-error.json','playback-feedback.json',
                  'playback-result.json','playback-status.json','session.lock','transport-partition.txt'}
    def skip_mission(p):
        return common(p) or p.name in skip_names or p.name.startswith('mission-result') or any(x in {'earthquake-slabs','playback-models','playback-meshes'} for x in p.parts)
    add_tree(suite, 'exports/missions/hostel-enhanced', skip_mission)
    presentation = ROOT/'exports/missions/hostel-presentation'
    if presentation.exists():
        add_tree(presentation, 'exports/missions/hostel-presentation', skip_mission)
    # Every static Gazebo URI must resolve to an asset actually in the archive.
    for hazard in ['earthquake','fire','flood']:
        prefix = 'exports/missions/hostel-enhanced/'+hazard+'/'
        for sdf in ['mission.sdf','aftermath.sdf']:
            for uri in ET.parse(files[prefix+sdf]).iter('uri'):
                assert prefix+uri.text in files, (hazard, sdf, uri.text)
        with zipfile.ZipFile(files[prefix+'playback-assets.zip']) as z:
            assert z.testzip() is None
            assert any(n.startswith('playback-models/') and n.endswith('.sdf') for n in z.namelist())
            assert any(n.startswith('playback-meshes/') for n in z.namelist())
    generated = {'SETUP.ps1': SETUP, 'START.ps1': START, 'START_HERE.txt': GUIDE}
    archive = OUT/'SpatialMind_IR_Project.zip'
    manifest = []
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for name, path in files.items():
            blob = path.read_bytes()
            z.writestr('SpatialMind/'+name, blob)
            manifest.append({'path':name,'bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest()})
        for name, text in generated.items():
            blob = text.encode('utf-8')
            z.writestr('SpatialMind/'+name, blob)
            manifest.append({'path':name,'bytes':len(blob),'sha256':hashlib.sha256(blob).hexdigest()})
        z.writestr('SpatialMind/MANIFEST.json', json.dumps(manifest, indent=2))
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        assert not any('/.env' in n and not n.endswith('.env.example') for n in z.namelist())
        assert not any('/node_modules/' in n or '/.venv/' in n for n in z.namelist())
        for row in manifest:
            assert hashlib.sha256(z.read('SpatialMind/'+row['path'])).hexdigest() == row['sha256']
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (OUT/'SpatialMind_IR_Project.zip.sha256').write_text(digest+'  '+archive.name+'\n')
    print(json.dumps({'archive':str(archive),'files':len(manifest)+1,'megabytes':round(archive.stat().st_size/1048576,1),'sha256':digest,'verified':True}),flush=True)

if __name__ == '__main__':
    build()

"""Compare accelerated source-camera selection against a saved texture face map."""
import argparse
import json
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
import trimesh
from backend.app.materials import registered_views
from backend.app.texturing import choose_views
from backend.app.storage import write_json

parser=argparse.ArgumentParser()
parser.add_argument("model_id")
args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
base=root / "backend/models"
folder=(base / args.model_id).resolve()
if folder.parent!=base.resolve(): raise SystemExit("Invalid model identifier")
manifest=json.loads((folder / "texture/manifest.json").read_text())
mesh=trimesh.load(folder / "mesh.ply",force="mesh",process=False)
cameras,transform,_=registered_views(folder,root / "backend/runs" / args.model_id)
cameras=[camera for camera in cameras if camera.name in manifest["views"]]
started=time.perf_counter()
selected=choose_views(mesh,cameras,transform,lambda p,m:print(p,m,flush=True))
expected=np.load(folder / manifest["artifact_dir"] / "faces.npz")["camera_index"]
result={"elapsed_seconds":time.perf_counter()-started,"faces":len(selected),"views":len(cameras),
        "same_camera_selection_fraction":float(np.mean(selected==expected)),"mismatches":int(np.sum(selected!=expected)),
        "reference_artifact":manifest["artifact_dir"],"mesh_sha256":manifest["mesh_sha256"]}
write_json(root / "data/verification/visibility-benchmark.json",result)
print(result)
if result["mismatches"]: raise SystemExit("Visibility selection differs from saved reference; investigate before release")

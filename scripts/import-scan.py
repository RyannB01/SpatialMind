"""Copy one existing private scan into this checkout without altering its source."""
import argparse
import shutil
from pathlib import Path

parser=argparse.ArgumentParser()
parser.add_argument("source",type=Path)
parser.add_argument("model_id")
args=parser.parse_args()
root=Path(__file__).resolve().parents[1]
if Path(args.model_id).name!=args.model_id or args.model_id in {".",".."}:
    raise SystemExit("Invalid model identifier")
source_model=args.source / "backend" / "models" / args.model_id
target_model=root / "backend" / "models" / args.model_id
if target_model.exists():
    raise SystemExit("Destination model already exists; nothing overwritten")
shutil.copytree(source_model,target_model)
source_run=args.source / "backend" / "runs" / args.model_id
target_run=root / "backend" / "runs" / args.model_id
for sub in ["sparse","dense/sparse","dense/images"]:
    if (source_run / sub).exists():
        shutil.copytree(source_run / sub,target_run / sub)
print(f"Copied {args.model_id}; original scan unchanged")

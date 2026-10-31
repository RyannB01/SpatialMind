"""Wait for this scan's processing, then correct orientation with an asset backup."""
import argparse
import json
import sys
import time
from pathlib import Path

import requests

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT / "backend"))
from app.orientation import correct_upright

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("scan_id");parser.add_argument("--wait-tasks",type=Path);args=parser.parse_args()
    folder=(ROOT / "backend/models" / args.scan_id).resolve()
    if folder.parent!=(ROOT / "backend/models").resolve():
        raise ValueError("Invalid scan")
    if args.wait_tasks:
        jobs=json.loads(args.wait_tasks.read_text())
        while True:
            tasks=[requests.get('http://127.0.0.1:8001/workflow/tasks/'+j['task_id'],timeout=30).json() for j in jobs.values()]
            if all(t['status'] not in {'queued','running'} for t in tasks):
                break
            print('Waiting for active labeling tasks before changing geometry',flush=True);time.sleep(20)
    print(json.dumps(correct_upright(folder,ROOT / "backend/runs" / args.scan_id)),flush=True)

"""Evaluate a bounded public DMS validation subset using original lossless masks."""
from __future__ import annotations
import argparse
import hashlib
import io
import sys
from pathlib import Path
import numpy as np
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.app.materials import Segmenter, CLASSES, CHECKPOINT, REVISION
from backend.app.storage import write_json

parser=argparse.ArgumentParser()
parser.add_argument("parquet",type=Path)
parser.add_argument("--count",type=int,default=5)
parser.add_argument("--threshold",type=float,default=.6)
parser.add_argument("--output",type=Path,default=Path("data/materials/public-validation/evaluation.json"))
args=parser.parse_args()
if not 1<=args.count<=100 or not 0<=args.threshold<=1:
    raise SystemExit("Use 1–100 images and a probability threshold in [0,1]")
import pyarrow.parquet as pq
root=Path(__file__).resolve().parents[1]
segmenter=Segmenter(root / "backend/checkpoints")
confusion=np.zeros((len(CLASSES),len(CLASSES)),np.int64)
examples=[]; evaluated=0; correct=0; covered=0
for batch in pq.ParquetFile(args.parquet).iter_batches(batch_size=min(args.count,5)):
    for row in batch.to_pylist():
        image=Image.open(io.BytesIO(row["image"]["bytes"])).convert("RGB")
        label_image=Image.open(io.BytesIO(row["label"]["bytes"]))
        if label_image.format not in {"PNG","TIFF"}:
            raise SystemExit("Original labels are not lossless; evaluation refused")
        raw=np.asarray(label_image)
        if raw.ndim!=2 or raw.shape!=(image.height,image.width):
            raise SystemExit("Label image must preserve original per-pixel class IDs")
        truth=np.zeros(raw.shape,np.uint8)
        for source_id,material in segmenter.mapping.items():
            truth[raw==source_id]=material
        predicted,confidence=segmenter.predict(image,args.threshold)
        keep=truth!=0
        evaluated+=int(keep.sum()); correct+=int(((truth==predicted)&keep).sum())
        covered+=int(((predicted!=0)&keep).sum())
        confusion+=np.bincount((truth[keep]*len(CLASSES)+predicted[keep]).ravel(),minlength=len(CLASSES)**2).reshape(confusion.shape)
        examples.append({"image_id":row["image_id"],"labeled_pixels":int(keep.sum()),"mask_sha256":hashlib.sha256(row["label"]["bytes"]).hexdigest()})
        print(f"Evaluated {len(examples)}/{args.count}: {row['image_id']}",flush=True)
        if len(examples)>=args.count:
            break
    if len(examples)>=args.count:
        break
intersection=np.diag(confusion); union=confusion.sum(0)+confusion.sum(1)-intersection
iou=np.divide(intersection,union,out=np.full(len(CLASSES),np.nan),where=union>0)
metrics={"dataset":"AllanK24/apple-dms-materials-v2","split":"validation","subset":"first images of validation shard 0000",
         "checkpoint":CHECKPOINT,"revision":REVISION,"images":len(examples),"threshold":args.threshold,
         "classes":CLASSES,"per_class_iou":{name:float(iou[i]) if np.isfinite(iou[i]) else None for i,name in enumerate(CLASSES)},
         "mean_supported_class_iou":float(np.nanmean(iou[1:])),"pixel_accuracy":correct/max(evaluated,1),
         "prediction_coverage":covered/max(evaluated,1),"confusion":confusion.tolist(),"examples":examples,
         "limitation":"Small public validation subset, not independent room ground truth or a drywall evaluation. Unsupported ground-truth materials are excluded; low-confidence predictions are unknown."}
write_json(args.output,metrics)
print({k:metrics[k] for k in ["images","mean_supported_class_iou","pixel_accuracy","prediction_coverage"]})

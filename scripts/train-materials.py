"""Offline SegFormer fine-tuning and held-out evaluation from real paired masks.

Dataset JSON: {"train":[{"image":"path","mask":"path"}],"validation":[...]}.
Masks contain canonical IDs from backend.app.materials.CLASSES, 255 for ignored pixels.
No train/validation image overlap is accepted. Predictions retain unknown class 0.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import numpy as np
from PIL import Image
import torch
from backend.app.materials import CLASSES
from backend.app.storage import write_json


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("dataset",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--epochs",type=int,default=10)
    parser.add_argument("--base",default="nvidia/mit-b0")
    parser.add_argument("--evaluate-only",action="store_true")
    args=parser.parse_args()
    from transformers import AutoImageProcessor, SegformerForSemanticSegmentation
    dataset=json.loads(args.dataset.read_text())
    base=args.dataset.resolve().parent
    split={key:[{"image":(base / r["image"]).resolve(),"mask":(base / r["mask"]).resolve()} for r in dataset[key]] for key in ["train","validation"]}
    if not split["train"] or not split["validation"] or {r["image"] for r in split["train"]}&{r["image"] for r in split["validation"]}:
        raise SystemExit("Provide nonempty independent train and validation splits")
    identities={key:{hashlib.sha256(row["image"].read_bytes()).hexdigest() for row in rows} for key,rows in split.items()}
    if identities["train"] & identities["validation"]:
        raise SystemExit("Identical image content appears in train and validation")
    if args.epochs<1:
        raise SystemExit("epochs must be positive")
    torch.manual_seed(42)
    checkpoint=str(args.output) if args.evaluate_only else args.base
    processor=AutoImageProcessor.from_pretrained(checkpoint,do_reduce_labels=False)
    model=SegformerForSemanticSegmentation.from_pretrained(checkpoint,num_labels=len(CLASSES),id2label=dict(enumerate(CLASSES)),label2id={n:i for i,n in enumerate(CLASSES)},ignore_mismatched_sizes=not args.evaluate_only)
    device="cuda" if torch.cuda.is_available() else "cpu"
    model.to(device); torch.manual_seed(42)
    optimizer=torch.optim.AdamW(model.parameters(),lr=5e-5)
    def load(row):
        image=Image.open(row["image"]).convert("RGB")
        mask=np.asarray(Image.open(row["mask"]))
        if mask.shape!=(image.height,image.width) or np.any((mask>=len(CLASSES))&(mask!=255)):
            raise ValueError("Masks must match image dimensions and canonical class IDs")
        return processor(images=image,segmentation_maps=mask,return_tensors="pt").to(device)
    if not args.evaluate_only:
        model.train()
        for epoch in range(args.epochs):
            losses=[]
            for row in split["train"]:
                batch=load(row); optimizer.zero_grad()
                loss=model(**batch).loss; loss.backward(); optimizer.step(); losses.append(float(loss.detach()))
            print(f"epoch {epoch+1}: loss {np.mean(losses):.5f}",flush=True)
        args.output.mkdir(parents=True,exist_ok=True)
        model.save_pretrained(args.output,safe_serialization=True); processor.save_pretrained(args.output)
    confusion=np.zeros((len(CLASSES),len(CLASSES)),dtype=np.int64)
    model.eval()
    with torch.inference_mode():
        for row in split["validation"]:
            inputs=load(row); truth=inputs.pop("labels")[0].cpu().numpy()
            logits=model(**inputs).logits
            logits=torch.nn.functional.interpolate(logits,size=truth.shape,mode="bilinear",align_corners=False)
            pred=logits.argmax(dim=1)[0].cpu().numpy(); keep=truth!=255
            confusion+=np.bincount((truth[keep]*len(CLASSES)+pred[keep]).ravel(),minlength=len(CLASSES)**2).reshape(confusion.shape)
    intersection=np.diag(confusion); union=confusion.sum(0)+confusion.sum(1)-intersection
    iou=np.divide(intersection,union,out=np.full(len(CLASSES),np.nan),where=union>0)
    result={"classes":CLASSES,"per_class_iou":{n:float(iou[i]) if np.isfinite(iou[i]) else None for i,n in enumerate(CLASSES)},
            "mean_iou":float(np.nanmean(iou)),"confusion":confusion.tolist(),"validation_images":len(split["validation"]),
            "base":args.base,"epochs":0 if args.evaluate_only else args.epochs,"seed":42}
    write_json(args.output / "evaluation.json",result)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()

import json

import numpy as np
import trimesh
from PIL import Image

from backend.app.objects import fuse_objects, label_objects, merge_observations
from backend.app.materials import mesh_fingerprint


def observation(view, faces, label="chair"):
    return {"view":view,"faces":set(faces),"label":label,"confidence":.9}


def test_separate_chairs_and_same_view_cannot_merge():
    values=[observation("a",range(4)),observation("a",range(4,8)),
            observation("b",range(4)),observation("b",range(4,8)),
            observation("c",range(8))]
    tracks=merge_observations(values)
    assert len(tracks)==2
    assert all(len({o["view"] for o in t})==len(t) for t in tracks)


def test_object_surfaces_need_two_views_and_reject_class_conflict():
    mesh=trimesh.creation.box()
    values=[observation("a",[0,1]),observation("b",[0,1]),
            observation("a",[2,3],"bed"),observation("b",[2,3],"bed"),
            observation("c",[2,3],"couch"),observation("d",[2,3],"couch"),
            observation("a",[4,5],"bottle")]
    ids, objects=fuse_objects(mesh,values,min_faces=1)
    assert len(objects)==1 and objects[0]["label"]=="chair"
    assert ids[:2].tolist()==[1,1] and not np.any(ids[2:])


def test_object_pipeline_preserves_neutral_geometry_and_provenance(tmp_path):
    mesh=trimesh.creation.box(); mesh.export(tmp_path / "mesh.ply")
    original=trimesh.load(tmp_path / "mesh.ply",force="mesh",process=False)
    (tmp_path / "reconstruction.json").write_text(json.dumps({"spatial_frame":{"source_to_world":np.eye(4).tolist()}}))
    (tmp_path / "capture-frames").mkdir()
    frames=[]
    for i in range(2):
        Image.new("RGB",(64,64)).save(tmp_path / "capture-frames" / f"rgb-{i:04d}.png")
        pose=np.eye(4);pose[2,3]=-5; frames.append({"camera_to_world":pose.tolist()})
    (tmp_path / "capture.json").write_text(json.dumps({"intrinsics":{"fx":50,"fy":50,"cx":32,"cy":32},"frames":frames}))
    class Predictor:
        def predict(self,image,threshold):
            return [{"label":"chair","confidence":.9,"box":[0,0,64,64],"mask":np.ones((64,64),bool)}]
    summary=label_objects(tmp_path,tmp_path,tmp_path / "fixture.pt",lambda *a:None,predictor=Predictor())
    # A tiny fixture has fewer than 20 faces, so no complete object is claimed.
    assert summary["objects"]==[] and summary["detections"]==2
    assert summary["mesh_sha256"]==mesh_fingerprint(original)
    saved=trimesh.load(tmp_path / summary["artifact_dir"] / "neutral.glb",force="mesh",process=False)
    np.testing.assert_allclose(saved.vertices,original.vertices)
    np.testing.assert_array_equal(saved.faces,original.faces)
    assert np.load(tmp_path / summary["artifact_dir"] / "faces.npz")["instances"].shape==(12,)
    before=(tmp_path/'objects/manifest.json').read_bytes()
    weak=label_objects(tmp_path,tmp_path,tmp_path/'fixture.pt',lambda *a:None,predictor=Predictor(),threshold=.25,publish=False)
    assert weak['artifact_dir']!=summary['artifact_dir']
    assert (tmp_path/'objects/manifest.json').read_bytes()==before

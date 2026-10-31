import io
import json
import zipfile
import numpy as np
from PIL import Image
import pytest
from backend.app.capture import ingest_rgbd


def package(path,bad_timestamp=False):
    rgb=io.BytesIO(); Image.fromarray(np.full((12,16,3),128,np.uint8)).save(rgb,format="PNG")
    depth=io.BytesIO(); Image.fromarray(np.full((12,16),2000,np.uint16)).save(depth,format="PNG")
    pose=np.eye(4); pose[1,1]=-1; pose[2,2]=-1
    manifest={"schema":"spatialmind-rgbd/v1","world_axes":"Y-up","pose_source":"measured",
              "intrinsics":{"fx":20,"fy":20,"cx":8,"cy":6},"depth_unit_m":.001,"frames":[]}
    with zipfile.ZipFile(path,"w") as archive:
        for i in range(2):
            archive.writestr(f"rgb/{i}.png",rgb.getvalue()); archive.writestr(f"depth/{i}.png",depth.getvalue())
            manifest["frames"].append({"rgb":f"rgb/{i}.png","depth":f"depth/{i}.png","timestamp_s":0 if bad_timestamp else i*.1,"camera_to_world":pose.tolist()})
        archive.writestr("manifest.json",json.dumps(manifest))


def test_recorded_depth_uses_metric_values_without_synthesis(tmp_path):
    package(tmp_path / "input.zip")
    result=ingest_rgbd(tmp_path / "input.zip",tmp_path / "model")
    assert result["geometry_source"]=="observed registered RGB-D grids"
    assert result["mesh_faces"]>0
    import trimesh
    mesh=trimesh.load(tmp_path / "model/mesh.ply",force="mesh")
    assert np.allclose(mesh.vertices[:,2],-2)
    assert (tmp_path / "model/capture-frames/rgb-0000.png").exists()


def test_invalid_timestamps_rejected(tmp_path):
    package(tmp_path / "input.zip",bad_timestamp=True)
    with pytest.raises(ValueError,match="strictly increasing"):
        ingest_rgbd(tmp_path / "input.zip",tmp_path / "model")


def test_archive_traversal_rejected(tmp_path):
    with zipfile.ZipFile(tmp_path / "unsafe.zip","w") as archive:
        archive.writestr("../outside.txt","unsafe")
    with pytest.raises(ValueError,match="unsafe"):
        ingest_rgbd(tmp_path / "unsafe.zip",tmp_path / "model")


def test_registered_optical_correction_preserves_measured_depth(tmp_path):
    package(tmp_path / "raw.zip")
    with zipfile.ZipFile(tmp_path / "raw.zip") as source:
        manifest=json.loads(source.read("manifest.json"))
        manifest["intrinsics"]["distortion_coeffs"]=[.2,0,0,0,0]
        with zipfile.ZipFile(tmp_path / "corrected.zip","w") as target:
            for name in source.namelist():
                target.writestr(name,json.dumps(manifest) if name=="manifest.json" else source.read(name))
    result=ingest_rgbd(tmp_path / "corrected.zip",tmp_path / "model")
    assert result["optical_preprocessing"]["depth_sampling"]=="nearest measured pixel"
    normalized=json.loads((tmp_path / "model/capture.json").read_text())
    assert normalized["intrinsics"]["distortion_coeffs"]==[0,0,0,0,0]
    import trimesh
    mesh=trimesh.load(tmp_path / "model/mesh.ply",force="mesh")
    assert np.allclose(mesh.vertices[:,2],-2)


def test_separate_recorded_streams_reach_geometry_and_saved_provenance(tmp_path):
    package(tmp_path / "raw.zip")
    with zipfile.ZipFile(tmp_path / "raw.zip") as source:
        original=json.loads(source.read("manifest.json"))
        manifest={k:v for k,v in original.items() if k!="frames"}
        manifest["schema"]="spatialmind-rgbd/v2"
        manifest["rgb_frames"]=[{"rgb":f["rgb"],"timestamp_s":f["timestamp_s"]} for f in original["frames"]]
        manifest["depth_frames"]=[{"depth":f["depth"],"timestamp_s":f["timestamp_s"]+.002} for f in original["frames"]]
        manifest["poses"]=[{"timestamp_s":f["timestamp_s"],"position_m":[0,0,0],"orientation_xyzw":[1,0,0,0]} for f in original["frames"]]
        with zipfile.ZipFile(tmp_path / "streams.zip","w") as target:
            for name in source.namelist():
                target.writestr(name,json.dumps(manifest) if name=="manifest.json" else source.read(name))
    result=ingest_rgbd(tmp_path / "streams.zip",tmp_path / "model")
    assert result["sync_evidence"]["max_depth_delta_s"]==pytest.approx(.002)
    normalized=json.loads((tmp_path / "model/capture.json").read_text())
    assert normalized["source_schema"]=="spatialmind-rgbd/v2"
    assert "poses" in normalized
    assert "imu" not in normalized["frames"][0]

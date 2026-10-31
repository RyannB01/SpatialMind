import copy
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from backend.app.sensor_sync import synchronize_capture


def streams():
    return {"schema":"spatialmind-rgbd/v2","world_axes":"Y-up","pose_source":"measured",
            "intrinsics":{"fx":100,"fy":100,"cx":8,"cy":6},"depth_unit_m":.001,
            "synchronization":{"max_pose_gap_s":1,"max_imu_gap_s":1},
            "rgb_frames":[{"timestamp_s":.25,"rgb":"a.png"},{"timestamp_s":.75,"rgb":"b.png"}],
            "depth_frames":[{"timestamp_s":.24,"depth":"a-depth.png"},{"timestamp_s":.76,"depth":"b-depth.png"}],
            "poses":[{"timestamp_s":0,"position_m":[0,0,0],"orientation_xyzw":[0,0,0,1]},
                     {"timestamp_s":1,"position_m":[2,0,0],"orientation_xyzw":Rotation.from_euler("z",90,degrees=True).as_quat().tolist()}],
            "imu_acceleration_includes_gravity":False,
            "imu_samples":[{"timestamp_s":0,"angular_velocity_rad_s":[0,0,0],"linear_acceleration_m_s2":[0,0,0]},
                           {"timestamp_s":1,"angular_velocity_rad_s":[0,0,2],"linear_acceleration_m_s2":[4,0,0]}]}


def test_pose_slerp_and_imu_interpolation_are_measured():
    result=synchronize_capture(streams()); frame=result["frames"][0]
    pose=np.array(frame["camera_to_world"])
    assert pose[0,3]==pytest.approx(.5)
    assert Rotation.from_matrix(pose[:3,:3]).as_euler("xyz",degrees=True)[2]==pytest.approx(22.5)
    assert frame["imu"]["angular_velocity_rad_s"]==[0,0,.5]
    assert frame["imu"]["linear_acceleration_m_s2"]==[1,0,0]
    assert result["sync_evidence"]["max_depth_delta_s"]==pytest.approx(.01)


def test_clock_offsets_are_applied_before_association():
    value=streams()
    for frame in value["depth_frames"]: frame["timestamp_s"]+=10
    value["clock_offsets_s"]={"depth":-10}
    assert synchronize_capture(value)["frames"][0]["depth_delta_s"]==pytest.approx(-.01)


def test_missing_imu_is_never_synthesized():
    value=streams(); del value["imu_samples"]
    result=synchronize_capture(value)
    assert result["sync_evidence"]["imu_present"] is False
    assert "imu" not in result["frames"][0]


@pytest.mark.parametrize("fault",["depth","pose-gap","extrapolation","duplicate","quaternion"])
def test_incompatible_sensor_streams_fail(fault):
    value=streams()
    if fault=="depth": value["depth_frames"][0]["timestamp_s"]=.1
    if fault=="pose-gap": value["synchronization"]["max_pose_gap_s"]=.1
    if fault=="extrapolation": value["poses"][0]["timestamp_s"]=.5
    if fault=="duplicate": value["rgb_frames"][1]["timestamp_s"]=.25
    if fault=="quaternion": value["poses"][0]["orientation_xyzw"]=[0,0,0,2]
    with pytest.raises(ValueError): synchronize_capture(value)

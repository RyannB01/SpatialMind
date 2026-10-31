"""Timestamp association and interpolation of recorded RGB/depth/pose/IMU streams."""
from __future__ import annotations

import bisect
import numpy as np
from scipy.spatial.transform import Rotation, Slerp


def _times(samples,offset,name):
    if not samples or len(samples)>100000:
        raise ValueError(f"{name} stream must contain 1–100000 samples")
    times=np.asarray([sample["timestamp_s"] for sample in samples],dtype=float)+offset
    if not np.isfinite(times).all() or (np.diff(times)<=0).any():
        raise ValueError(f"{name} timestamps must be finite and strictly increasing")
    return times


def _vectors(samples,key,size,name):
    array=np.asarray([sample[key] for sample in samples],dtype=float)
    if array.shape!=(len(samples),size) or not np.isfinite(array).all():
        raise ValueError(f"{name} {key} values must be finite vectors of length {size}")
    return array


def _bracket(times,timestamp,max_gap,name):
    if timestamp<times[0] or timestamp>times[-1]:
        raise ValueError(f"{name} does not bracket RGB timestamp; extrapolation is forbidden")
    right=bisect.bisect_left(times,timestamp)
    if times[right]==timestamp:
        return right,right,0.
    left=right-1
    gap=times[right]-times[left]
    if gap>max_gap:
        raise ValueError(f"{name} sample gap exceeds synchronization tolerance")
    return left,right,float((timestamp-times[left])/gap)


def synchronize_capture(manifest):
    """Normalize a v2 package to registered v1 frames, retaining measured evidence.

    Depth uses nearest-time association within a declared tolerance. Tracked pose
    translation is linear-interpolated and orientation uses quaternion SLERP.
    Gyroscope/acceleration are interpolated independently; no IMU positions or
    synthetic sensor channels are generated. All original streams remain saved.
    """
    if manifest.get("schema")!="spatialmind-rgbd/v2":
        raise ValueError("Expected spatialmind-rgbd/v2 sensor stream manifest")
    offsets=manifest.get("clock_offsets_s",{})
    offset_values={name:float(offsets.get(name,0)) for name in ["rgb","depth","poses","imu"]}
    if not np.isfinite(list(offset_values.values())).all():
        raise ValueError("Sensor clock offsets must be finite")
    policy=manifest.get("synchronization",{})
    depth_tolerance=float(policy.get("max_depth_delta_s",.033))
    pose_gap=float(policy.get("max_pose_gap_s",.2))
    imu_gap=float(policy.get("max_imu_gap_s",.1))
    if not np.isfinite([depth_tolerance,pose_gap,imu_gap]).all() or not 0<depth_tolerance<=.1 or not 0<pose_gap<=1 or not 0<imu_gap<=1:
        raise ValueError("Synchronization tolerances exceed supported recorded-stream limits")
    rgb=manifest["rgb_frames"]; depth=manifest["depth_frames"]; poses=manifest["poses"]
    if not 2<=len(rgb)<=120:
        raise ValueError("Provide 2–120 RGB frames for synchronization")
    rgb_times=_times(rgb,offset_values["rgb"],"RGB")
    depth_times=_times(depth,offset_values["depth"],"Depth")
    pose_times=_times(poses,offset_values["poses"],"Pose")
    positions=_vectors(poses,"position_m",3,"Pose")
    quaternions=_vectors(poses,"orientation_xyzw",4,"Pose")
    if not np.allclose(np.linalg.norm(quaternions,axis=1),1,atol=1e-3):
        raise ValueError("Tracked orientation quaternions must have unit norm")
    imu=manifest.get("imu_samples",[])
    if imu:
        imu_times=_times(imu,offset_values["imu"],"IMU")
        gyro=_vectors(imu,"angular_velocity_rad_s",3,"IMU")
        acceleration=_vectors(imu,"linear_acceleration_m_s2",3,"IMU")
        if not isinstance(manifest.get("imu_acceleration_includes_gravity"),bool):
            raise ValueError("Declare whether recorded IMU acceleration includes gravity")
    frames=[]; deltas=[]
    for index,timestamp in enumerate(rgb_times):
        right=bisect.bisect_left(depth_times,timestamp)
        candidates=[i for i in [right-1,right] if 0<=i<len(depth_times)]
        closest=min(candidates,key=lambda i:abs(depth_times[i]-timestamp))
        delta=float(depth_times[closest]-timestamp)
        if abs(delta)>depth_tolerance:
            raise ValueError("Depth frame exceeds RGB synchronization tolerance")
        a,b,weight=_bracket(pose_times,timestamp,pose_gap,"Pose")
        position=positions[a]*(1-weight)+positions[b]*weight
        rotation=Rotation.from_quat(quaternions[a]) if a==b else Slerp(pose_times[[a,b]],Rotation.from_quat(quaternions[[a,b]]))([timestamp])[0]
        pose=np.eye(4); pose[:3,:3]=rotation.as_matrix(); pose[:3,3]=position
        frame={"rgb":rgb[index]["rgb"],"depth":depth[closest]["depth"],"timestamp_s":float(timestamp),
               "depth_timestamp_s":float(depth_times[closest]),"depth_delta_s":delta,"camera_to_world":pose.tolist(),
               "pose_bracket_s":[float(pose_times[a]),float(pose_times[b])]}
        if imu:
            a,b,weight=_bracket(imu_times,timestamp,imu_gap,"IMU")
            frame["imu"]={"angular_velocity_rad_s":(gyro[a]*(1-weight)+gyro[b]*weight).tolist(),
                          "linear_acceleration_m_s2":(acceleration[a]*(1-weight)+acceleration[b]*weight).tolist(),
                          "sample_bracket_s":[float(imu_times[a]),float(imu_times[b])]}
        frames.append(frame); deltas.append(abs(delta))
    result={**manifest,"schema":"spatialmind-rgbd/v1","source_schema":"spatialmind-rgbd/v2","frames":frames,
            "sync_evidence":{"frames":len(frames),"max_depth_delta_s":max(deltas),"mean_depth_delta_s":float(np.mean(deltas)),
                             "pose_method":"tracked translation interpolation + quaternion SLERP","imu_present":bool(imu),
                             "clock_offsets_s":offset_values,"policy":{"max_depth_delta_s":depth_tolerance,"max_pose_gap_s":pose_gap,"max_imu_gap_s":imu_gap},
                             "limitations":"Nearest-time depth is not temporal image warping. Poses are externally tracked; IMU is not integrated into invented position."}}
    return result

# Registered RGB-D package

Upload a ZIP to `/workflow/capture/rgbd` containing `manifest.json` and its
referenced registered RGB/depth files. The importer accepts recorded tracking
data. Browser capture does not invent phone LiDAR, IMU or camera poses.

```json
{
  "schema": "spatialmind-rgbd/v1",
  "world_axes": "Y-up",
  "pose_source": "ARKit",
  "intrinsics": { "fx": 500, "fy": 500, "cx": 320, "cy": 240 },
  "depth_unit_m": 0.001,
  "frames": [
    { "rgb": "rgb/0000.png", "depth": "depth/0000.png", "timestamp_s": 0.0,
      "camera_to_world": [[1,0,0,0],[0,-1,0,1.5],[0,0,-1,0],[0,0,0,1]] },
    { "rgb": "rgb/0001.png", "depth": "depth/0001.png", "timestamp_s": 0.1,
      "camera_to_world": [[1,0,0,0.1],[0,-1,0,1.5],[0,0,-1,0],[0,0,0,1]] }
  ]
}
```

These numbers illustrate the format, not a real capture. Poses must come from
a device or measured tracker. Camera axes are x-right/y-down/z-forward; world
axes are Y-up in meters. RGB and uint16 depth PNGs must already be registered
at identical dimensions; zero depth is invalid. Each camera-to-world pose is a
rigid optical-to-world transform. Timestamps must be strictly increasing.
Declared pose sources: ARKit, ARCore, Record3D, measured.

Limits: 2–120 frames, 500 MB compressed, 1 GB expanded. Observed depth-grid
triangles omit invalid ranges and discontinuities. The importer does not fill
holes or build a watertight structural volume. SDK accuracy is an external
assumption. Native phone SDK export and inertial/visual state estimation remain
separate from importing recorded poses.

## Independent recorded streams (v2)

Use `schema: spatialmind-rgbd/v2` with the same intrinsics, depth units, axes and
pose source. Replace `frames` with these arrays:

- `rgb_frames`: `{rgb, timestamp_s}` records.
- `depth_frames`: `{depth, timestamp_s}` records, already pixel-registered to RGB.
- `poses`: `{timestamp_s, position_m: [x,y,z], orientation_xyzw: [x,y,z,w]}`
  from a tracker, in the optical-camera-to-world convention.
- Optional `imu_samples`: `{timestamp_s, angular_velocity_rad_s: [x,y,z],
  linear_acceleration_m_s2: [x,y,z]}`. Declare the boolean
  `imu_acceleration_includes_gravity` when supplying IMU.

Optional `clock_offsets_s` maps `rgb`, `depth`, `poses` and `imu` to explicit
recorded clock corrections. No clock offset is guessed. `synchronization` sets
`max_depth_delta_s` (default 0.033), `max_pose_gap_s` (default 0.2) and
`max_imu_gap_s` (default 0.1). Depth is associated by closest timestamp. Tracked
translation is interpolated linearly; quaternion orientation uses SLERP. IMU
rates/acceleration are interpolated independently. Pose/IMU extrapolation and
excessive gaps are rejected. Normalized frames and original streams remain
in `capture.json`, together with measured synchronization evidence.

This associates recorded streams; it does not invent missing IMU or integrate
accelerometer readings into a presumed position. Nearest-time depth is not
temporal image warping, so fast motion requires tighter capture timing.

Optional `intrinsics.distortion_coeffs` contains OpenCV `[k1,k2,p1,p2,k3]`.
Registered RGB and depth are optically corrected with the same map, using
bilinear color and nearest measured depth samples. Saved inference views and
normalized pinhole calibration stay consistent. Source optical parameters
remain in provenance.

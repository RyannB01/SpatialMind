# Architecture

SpatialMind separates captured evidence, fitted structure, semantic predictions and scenario assumptions. The same saved geometry and provenance travel through inspection, export and simulation.

## Pipeline

```text
Phone video / registered RGB-D package
  -> local FastAPI upload and durable task registry
  -> frame selection, camera registration and observed geometry
  -> visible material segmentation and object instance projection
  -> multi-view fusion, geometric refinement and defined room assemblies
  -> browser inspection, measured-reference calibration and versioning
  -> earthquake / component-fire / flood reference computation
  -> geometry, labels and Gazebo export
  -> recorded hazard replay, then restored aftermath collisions
  -> live robot navigation, package pickup and return
```

## Application services

Next.js proxies same-origin API requests to FastAPI. SQLite/WAL stores projects, tasks, versions and access metadata. Videos, masks, meshes, model checkpoints and simulation histories are local files. Heavy reconstruction, inference and physics jobs share a bounded worker to limit resource contention.

## Geometry and recognition

COLMAP provides camera registration and reconstruction for overlapping RGB images. Registered RGB-D inputs provide a separate route using recorded depth and tracked poses; the program does not synthesize missing sensor measurements. See the [RGB-D contract](rgbd-package.md).

SegFormer predicts visible materials. YOLO segmentation predicts object instances. Calibrated projection and visibility tests associate those predictions with observed surfaces. Multi-view fusion retains uncertainty; surface finishes do not establish hidden wall construction.

Automatic structure fitting uses available geometry, outlines, dimensions and surface relationships. Estimated categories fill otherwise unclassified objects without replacing established identities. Reviewed reference proxies remain separately identified and are not presented as recovered measurements.

Recorded-view textures can be retained as evidence, while defined structures use neutral geometry for inspection and scenarios. Original observations and fitted representations have distinct roles and provenance.

## Scenario computation

The rigid-object path uses Rapier compound colliders, contact friction, gravity and reference hazard forces. Component material labels and explicit scenario priors guide heating, fuel consumption, softening, buoyancy and failure. [Object behavior](object-behavior.md), [material fire](material-fire.md) and [wall cracking](wall-cracking.md) describe the assumptions.

The reduced surface solver and optional [tetrahedral solid solver](solid-domain.md) produce separate field histories. The solid solver supports linear elasticity, Newmark dynamics, thermal conduction/expansion and hydrostatic loads. It does not infer hidden structure, solve fracture or provide building-safety validation.

## Gazebo integration

Mission builders consume a full structured export or a saved model folder. Geometry is converted to Gazebo coordinates, collision assets are generated, and horizontal scaling is applied only when requested. Both intact and damaged environments retain source provenance.

The event stage replays recorded hazard poses with the robot parked. Afterwards, damaged collision geometry is restored. The live robot controller builds a clearance map from known geometry, plans with eight-neighbour A*, follows waypoints using simulator pose feedback, and confirms pickup, return and package release. Loaded return planning accounts for the carrying envelope.

This architecture separates hazard replay from robot navigation. It does not implement native Gazebo fire/fluid physics, onboard SLAM or robot survivability during falling debris.

## Configuration and data boundaries

The backend reads `backend/.env`; the website reads `frontend/.env.local`. Safe examples are versioned, while credentials and machine-specific paths remain local. The capture gateway exposes a restricted, expiring upload flow rather than the desktop library. Temporary HTTPS tunnelling is optional, and its provider carries the uploaded video to the PC.

See [implementation status](implementation-phases.md) for verification boundaries and remaining limitations.

# SpatialMind architecture

```text
Phone RGB capture / recorded registered RGB-D package
  → bounded PC FastAPI upload and durable task registry
  → COLMAP calibrated cameras + depth fusion + Poisson mesh
    OR observed RGB-D grids with externally tracked metric poses
  → calibrated recorded-view texture atlas (uncovered faces retain observed colors)
  → pinned learned material segmentation on calibrated pixels
  → first-hit visibility rays and multi-view confidence voting
  → semantic mesh artifacts, unknown faces retained
  → optional instance-mask projection, supported planar junctions and camera turns
  → optional separately labeled, editable video-reviewed room proxy for reference scenarios
  → measured-reference scale and explicit scenario assumptions
  → reduced surface solver OR explicit metric tetrahedral domain + linear solid FEM
    OR named proxy objects + Rapier compound colliders and rigid-body hazard forces
  → cached fields and histories, material viewer and time playback
  → geometry/semantic bundle and static Gazebo SDF
```

Next.js same-origin routes proxy to a private PC FastAPI service. Large images,
meshes, masks and simulation fields remain local files. SQLite/WAL stores jobs,
projects, roles, account sessions and version metadata. Heavy reconstruction,
inference and simulation share one bounded worker to avoid competing for memory.
Materials and simulation artifacts carry their geometry, checkpoint and parameters.

Existing YOLO image-space detection and Ollama/Qwen chat remain separate from
material segmentation. The newer YOLO11s-seg path projects instance masks onto
visible surfaces and merges only through shared mesh support; its bounds are
partial observations. Camera-up resolves the display vertical sign. Planar
junctions are not automatically classified as structural walls or room counts.

For the reviewed WhatsApp room clip, a separate CAD-like proxy can supply closed
components and regular surfaces for exploratory scenarios. Its dimensions,
relative placement and surface materials are editable assumptions, not a repaired
photogrammetric measurement. The original scan and separate point regions remain
available. Cutaway walls are hidden only in the viewer, and geometry/material/entity
identities are retained in export and simulation artifacts.

The lab requires matching mesh fingerprints and calibrated scale. It never
maps visible paint/plaster to hidden drywall. The initial physics uses editable
illustrative priors and a reduced surface network, not validated structural FEM
or volumetric fire/flood CFD. See [phase acceptance](implementation-phases.md)
and [RGB-D contract](rgbd-package.md).

An optional [solid domain](solid-domain.md) supports genuine linear tetrahedral
elasticity, Newmark dynamics, thermal conduction/expansion and integrated static
water pressure. Domains are explicitly imported or generated from assigned proxy
wall/floor boxes, with immutable geometry and scale identities. This does not infer
hidden structure or validate building materials/joints. Full field histories remain
separate from surface-network caches; no fracture, collapse or CFD is implemented.

Material fire in object mode uses current part labels, a reduced two-capacity heat
model, finite fuel and thermal damage coupled to reference assembly release and
plastic collider compression. Fixed surfaces also heat. See material-fire.md for
priors, energy accounting and limits; the qualitative smoke layer is not CFD.

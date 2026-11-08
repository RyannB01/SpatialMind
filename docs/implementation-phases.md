# Implementation status and verification

This document records implemented capabilities, verification evidence and remaining limitations for reconstruction, semantic modelling, hazard scenarios and robotics.

| Phase | Deliverable | Acceptance evidence |
| --- | --- | --- |
| 1 | Current reconstruction, durable tasks, versions and local projects | Restart retains task/result metadata; upstream capture tests pass |
| 2 | Measured-reference scale and genuine RGB/depth/pose package ingestion | No synthetic sensors; invalid registration/scale rejected |
| 2.0 | Recorded-stream synchronization and optical preprocessing | Known translation/rotation/IMU interpolation, clock offsets, gap rejection, paired correction and saved provenance |
| 2.1 | Recorded-view UV texture atlas | Perspective sampling, occlusion rejection, face-order identity, embedded GLB texture and real-scan artifact inspection |
| 3 | Pinned SegFormer material inference, mask artifacts and offline training/evaluation | Run actual local image inference; held-out metrics for a custom model |
| 4 | Camera-aware visible-face projection, confidence-weighted multi-view fusion | Occluded surfaces rejected; conflicting and unsupported faces unknown |
| 5 | Calibrated surface-network fire, earthquake and flood scenarios | Analytical/invariant tests, repeatable cached outputs, explicit assumptions |
| 5.1 | Explicit tetrahedral solid reference scenarios | Analytic elastic bar, rigid modes, heat and oscillator energy, exact buoyancy, all three API hazards and stale-scale rejection |
| 5.2 | Named object motion, contacts and reference buoyancy | Actual Rapier contact, zero forcing, shaking, density-dependent float/sink, heat conservation and proxy API playback |
| 5.3 | Anchored cupboard and contact-triggered assembly breakage | Fixed anchoring, active fragment registry, mass/momentum conservation, optional intact comparison and event playback |
| 5.4 | Reference wall-surface crack playback | Zero/below-threshold rejection, constant-strain membrane patch, opening stress concentration, deterministic diagonal supported paths, irreversible growth and local earthquake API |
| 5.5 | Material-aware reduced component fire | Finite fuel, energy ledger, zero/unknown/noncombustible rejection, wall occlusion, material snapshot identity, plastic collider deformation and local fire API |
| 6 | Material viewer, interactive calibration, simulation playback and engine bundle | Frontend build, API integration test, browser inspection |

## Current evidence

- 78 automated checks pass across upstream capture motion, visibility/material
  fusion, calibration, all three reduced hazards, cached API results, session/role
  enforcement, export contents and registered RGB-D ingestion.
  Additional equation checks cover rho-g-h pressure, bounded supplied heat energy,
  zero ground acceleration and immutable queued scale inputs.
  Recorded-stream synchronization, optical correction and recorded-image texture
  projection are covered by explicit mathematical and geometry checks.
- Instance projection preserves exact face identity and separates same-class
  objects. Camera-up sign repair retains semantic indices and geometry backups.
  Observed junction tests reject intersections outside supported patches.
- The reviewed-video room proxy has closed regular components, exact entity and
  material maps, immutable rebuilds, reference dimensions and explicit scenario
  assumptions. It is a separate inferred model, not a claim of scan completeness.
  Flood checks reference depth to its floor, and edits preserve attached objects.
- Production frontend build passes. Browser checks reached material visibility,
  queued earthquake scenarios, time playback and computed displacement fields.
- Real scan: 26,303 / 71,001 faces labeled from four calibrated views (37.05%
  coverage, not measured classification accuracy).
- Real recorded-view texture: 86.89% of those 71,001 faces received camera RGB
  texture in a 4096 Ã— 4096 atlas. Uncovered faces retain observed vertex colors.
- Bounded-memory CPU BVH queries reproduce the prior exact source-camera map
  for every face across all four real views (zero mismatches). A warm run took
  3.77 seconds for view selection; this is not the entire reconstruction time.
- Public DMS-v2 validation: first five lossless image/mask pairs at threshold 0.6,
  supported-class mean IoU 0.4721, pixel accuracy 0.7726, prediction coverage
  0.8762. This is a small subset of the model's public validation dataset, not an
  independent building or drywall benchmark.
- Known-scale reference-room API jobs completed for fire, earthquake and flood;
  source geometry and labels are explicitly synthetic/manual ground truth.
- The reviewed room proxy's assigned walls/floor have a 2,332-node, 8,076-element
  solid domain. Local API ground-motion, heating and hydrostatic scenarios completed
  with finite stress/strain/displacement/temperature fields and full histories.
  This verifies execution and numerical benchmarks, not actual room structure.

The operational MVP spans all six phases. The full research architecture remains
subject to the gates below; they are not claimed complete by the MVP.

## Limits that remain acceptance gates

- A surface model cannot infer reinforcement, joints, load-bearing membership or hidden materials. The surface solver remains reduced; the optional solid FEM uses explicitly assigned volumes and reference properties. Neither is validated building mechanics, combustion/smoke CFD or flood flow. Continuum fracture and building collapse remain unimplemented; named rigid-object collisions and reference assembly release are implemented.
- The pinned DMS model recognizes wood/glass/concrete/metal and paint/plaster, but **does not distinguish drywall**. Paint/plaster is kept separate. Five-class drywall training needs representative labeled images and masks; only a held-out evaluation can establish its performance.
- Web camera capture provides RGB. Real phone depth and device poses require a recorded ARKit/ARCore/Record3D-style package; no native mobile depth SDK has been fabricated.
- Reference calibration establishes a user-supplied scale, not measurement accuracy. Thickness, supports and material properties are explicit scenario assumptions.
- Robot and engine exports package geometry and semantic labels; compatibility remains subject to each engine's importer. The Gazebo mission tooling adds a wheeled robot, known-geometry A* navigation and package retrieval. Hazard motion is recorded replay with the robot parked, followed by live collision-aware aftermath navigation; this is not onboard SLAM or a test of robot survival during collapse.
- The first implementation targets this single PC and its 4 GB GPU. Distributed workers are a later deployment stage, not claimed complete.

## Model provenance

Default: `AllanK24/segformer-b5-finetuned-apple-dms-v2-run1`, revision
`668c2c1931a7b039f447e85bfb03d51af948f142`. Model card reports mean IoU 0.5006
on its own evaluation split; this is not an evaluation of the user's building.
Source: https://huggingface.co/AllanK24/segformer-b5-finetuned-apple-dms-v2-run1
The model's license is `other`; inspect its upstream terms before redistribution.
Weights are downloaded locally and excluded from Git.

Material fire now provides component skin/core heating, finite fuel, ignition and
reference thermal mechanical response. Smoke is qualitative. This does not close
the combustion CFD, measured-material or validated structural-fire acceptance gates.

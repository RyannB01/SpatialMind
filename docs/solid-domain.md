# Explicit solid domains

The lab offers **Exploratory surfaces** and **Solid finite elements**. The latter
requires a calibrated, explicitly authored volume; visible pixels cannot establish
concealed wall composition, member thickness or joints. For the reviewed room proxy,
**Prepare solid domain** meshes only its assigned floor and wall boxes. Furniture
remains in the viewer and exports but does not participate in this solid calculation.
The initial 0.4 m grid produces 2,332 nodes and 8,076 tetrahedra. Coincident grid
nodes are perfectly bonded; floor supports, material priors and dimensions are
reference assumptions. Changing scale requires rebuilding the domain.

## API and import

- `POST /workflow/models/<id>/solid-domain` with `{"cell_size_m":0.4}` queues
  meshing of explicit proxy boxes. Supported spacing: 0.1–1 m, subject to budgets.
- `POST /workflow/models/<id>/solid-domain/import` accepts a multipart `file`
  containing exactly `nodes_m`, `tets`, `labels` arrays in a non-pickle NPZ.
  Nodes are finite metric XYZ coordinates registered inside the calibrated surface
  envelope; integer tetrahedra reference four distinct nodes. Canonical material
  IDs use the material manifest's class order. At least one material must be known.
  Limits: 4,000 nodes, 15,000 elements, 2 MB compressed and expanded. Duplicate,
  unused-node, degenerate and non-manifold connectivity is rejected. Importers must
  supply a conforming, non-overlapping domain; general geometric overlap detection
  is not implemented.
- `POST /workflow/models/<id>/simulations` with `"solver":"solid-fem"` uses
  the immutable domain and matching scale. Domain arrays, calibration, surface
  identity, material priors, parameters and solver version participate in caching.
  Export includes the active domain manifest and its immutable NPZ.

## Mechanics and verification

Four-node tetrahedra use engineering strain and isotropic Hooke elasticity.
The dynamic solver uses Newmark beta=1/4, gamma=1/2 with mass-proportional damping.
Heat conduction uses backward Euler and lumped heat capacity; thermal expansion
loads a quasistatic elasticity solve. Flood pressure is integrated over clipped wet
boundary triangles, including buoyancy, and solved quasistatically. Static domains
must have enough explicitly fixed nodes to remove rigid motion in each component.

Method references: [NGSolve linear elasticity](https://docu.ngsolve.org/ngs24/SaS/linearelasticity.html)
and [OpenSees Newmark](https://opensees.github.io/OpenSeesDocumentation/user/manual/analysis/integrator/Newmark.html).
Tests cover affine strain, stiffness symmetry and rigid modes, uniaxial stress with
Poisson contraction, undamped oscillator energy, heat-energy conservation, exact
partial-submersion buoyancy, immutable scale identity, and all three API scenarios.

Outputs retain every recorded step in float64: nodal displacement and temperature;
element six-component stress and engineering strain, water pressure and threshold
response. Playback samples at most 3,000 element centers. Threshold exceedance does
not remove stiffness or simulate fracture; strains above 5% flag the approximation.
No combustion, smoke transport, flowing water, contact, collapse, plasticity,
anisotropy or engineering assessment of the real room is implemented.

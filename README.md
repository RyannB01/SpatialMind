# SpatialMind

## Environment configuration and repository contents

Copy `backend/.env.example` to `backend/.env` and
`frontend/.env.local.example` to `frontend/.env.local` before local startup.
The backend launcher loads `backend/.env`; Next.js loads the frontend file.
Keep API keys and machine-specific paths only in those ignored local files.
The examples contain no credentials. COLMAP defaults to this checkout's `tools/`
folder; optional absolute paths can be configured in the backend environment.

Git contains the application, simulation/controller code, tests, setup scripts
and documentation. Local videos, room models, exported missions, generated
submissions, downloaded weights/tools, Python/Node environments and account data
are excluded. A source clone therefore needs dependency/model installation and
its own scan/export; the prepared hostel mission is supplied in the separate
runtime archive described below, not in Git.

## Website-to-Gazebo earthquake demonstration

Run `powershell -ExecutionPolicy Bypass -File .\RUN_EARTHQUAKE_DEMO.ps1`
from the project folder. It opens the SpatialMind model named by the existing
earthquake mission's source, waits while the presenter shows the room, then runs
the robot directly in its saved earthquake aftermath. This reuses the existing
geometry, obstacle map and controller; it does not rebuild the room or change the
`all`, `normal`, `disaster` and `rescue` modes. Close an earlier Gazebo window
before pressing Enter. `-SkipWebsite` launches only the rescue stage.
For the root launcher use `-RobotOnly` to skip the website. Its default presentation
mission is `exports/missions/hostel-presentation/earthquake`, prepared automatically
by `scripts/prepare-earthquake-demo.py` if absent. This keeps the original room,
earthquake meshes and debris unchanged and selects a rescue package approximately
one metre farther from the base using collision-free pickup and loaded-return
checks. The original `hostel-enhanced` suite remains available. `-Mode disaster`
on the old suite intentionally stops after the event and does not drive the robot.
The prepared presentation target is 2.33 m from the base (previously 1.34 m).
An isolated headless Gazebo rescue run completed pickup, loaded return and package
release successfully; its trace is saved in
`data/verification/earthquake-farther-goal-check.json`. The aftermath SDF and every
collision mesh were checked byte-for-byte against the original mission.

The prepared hostel mission derives from model
`721058fc-4830-4a8e-ae67-97fc254ffada`, an explicitly video-reviewed room proxy,
and retains the previously requested 2x horizontal enlargement with unchanged
height and furniture sizes. It is not the latest automatically reconstructed
phone scan or an exact measured replica. The demonstration shows live robot
navigation through saved aftermath collisions; it does not animate an earthquake
while the robot is driving. A different room requires building its own mission
from that room's full structured export.

## IR runnable project archive

`scripts/package-ir-project.py` creates `output/ir-project/SpatialMind_IR_Project.zip`
with runtime source, Python/npm manifests, the cached YOLO/SegFormer weights,
COLMAP distributions, one saved hostel structure and the three enhanced Gazebo
missions. Its generated `START_HERE.txt`, `SETUP.ps1` and `START.ps1` explain fresh
installation and startup without requiring the local Ollama executable. Internet
is required for dependency installation; Python/Node, WSL Ubuntu 24.04/Gazebo,
and optional Cloudflare/Ollama remain separate system installations. The archive
excludes recordings, account/session databases, environment secrets, caches,
installed dependencies, old results and academic authoring outputs. The included
demo cannot be reconstructed from its omitted original video/camera run; new scans
use the normal pipeline. The archive builder checks static Gazebo mesh references,
replay bundle integrity, ZIP CRCs and per-file SHA-256 hashes. The generated setup
has not been exercised as a clean installation on another PC.

## IR IA3 assessment documents

The 28 October 2026 (FN) Intelligent Robotics deliverables are in
`output/ir-ia3/`: four individual PDF reports, their ZIP bundle, and the shared
14-slide `SpatialMind_Gazebo_IR_IA3.pptx`. The uploaded institutional template
prints course code **24AI2003**; that code is retained despite the source filename.
The reports preserve its cover/title/evaluation layouts and original institutional
fonts, remove the three yellow highlight fills, and fill student identity fields.
Report body text is 12-point Times New Roman with justified prose; titles, lists,
code excerpts and tables use their appropriate alignment. The user-supplied
seven-chapter outline replaces the shorter template content outline. Code occupies
two pages and output screenshots four pages, within its stated limits. Marks and
the faculty signature remain blank. Reports identify the assigned individual role
without claiming additional authorship. No CV course certificate is reused for IR.

`scripts/build-ir-ia3-reports.py` builds the 25-page reports and preserves the
source template. `scripts/build-ir-ia3-presentation.mjs` creates the editable deck
in the exact requested 14-topic order, with native tables and a chart. The deck
uses presentation-sized Times New Roman; the PDF's 12-point prose rule applies
to the report. Faculty is Ms. Mary Shreya, and the user-confirmed IR video is
`https://youtu.be/xi9esgrVOmI`. Both documents distinguish the automatic CV example
from the video-reviewed hostel proxy, and recorded hazard replay from live
Gazebo aftermath navigation. Metrics come from the saved enhanced-suite audit,
not a new run or a claim of generalised rescue accuracy.

SpatialMind turns a phone video of a room into a private, PC-hosted digital twin. The phone is used for capture; the original video, reconstruction files, and full 3D model remain on the PC that processes the scan.

For copyable, step-by-step instructions on this PC, see
[the complete text user guide](HOW_TO_USE_SPATIALMIND.txt). It covers startup,
private Cloudflare phone capture, structures and browser scenarios, full exports,
Gazebo viewing, all three disaster playbacks, robot missions, new-room suite
builds, results and troubleshooting. The quick launcher uses port 3000; the
phone relay should target that port and Cloudflare should target relay port 3002.
The launcher now points to these private-capture instructions instead of
suggesting a tunnel to the unrestricted desktop application.

## Material and hazard architecture — October 2026 implementation

This checkout adds a phased material/simulation workflow to upstream SpatialMind.
The former local demo is preserved in `.local-backups/prototype-20261012`.
See [phase acceptance and remaining gates](docs/implementation-phases.md).

The hazard lab now renders fire with three crossed, soft-edged animated flame
sheets per source, updated on the browser render clock. This is a visual effect;
fuel consumption and heat release still come from the recorded component fields.
Earthquake wall cracks have enlarged dark cores and chipped borders. Assigned
surface materials select illustrative stiffness/tensile strength: plaster
2 GPa/0.5 MPa, drywall 2 GPa/0.35 MPa, concrete 25 GPa/2 MPa, wood
8 GPa/8 MPa and glass 70 GPa/30 MPa. The plaster reference strength control
scales these thresholds. Metal, unknown and mixed wall facades receive no
brittle wall marks. The solver still treats only walls aligned with the imposed
in-plane shaking; it does not resolve out-of-plane wall deformation or concealed layers.
The separate panel release model described below adds reference out-of-plane bending failure and moving debris. Widths and chipped borders are display exaggerations, not displaced geometry.
Both crack cores and borders follow the wall cutaway and material visibility filters.

Under **Earthquake strength control**, choose **Richter / magnitude reference**
for a magnitude slider from 3 to 9, or retain direct acceleration in g. Magnitude
presets map M3/4/5/6/7/8/9 to 0.01/0.03/0.1/0.3/0.6/1/1.5 g with logarithmic
interpolation. The API accepts `earthquake_input: "magnitude"` and `magnitude`;
it derives and saves `acceleration_g`, which drives all selected solvers. These
are illustrative teaching presets, not a calibrated magnitude-to-local-shaking
model: distance, depth and site conditions are absent. Existing saved scenarios
retain their original fields; run a new scenario for material-aware crack fields.

- **Learned materials:** pinned SegFormer DMS pixel segmentation, confidence masks,
  visibility rays and multi-view voting. At least two views and 65% agreement
  are required; unknown faces remain unknown. Material runs retain immutable
  artifacts and model provenance. Paint/plaster is not inferred drywall.
- **Observed objects and separations:** YOLO11s-seg instance masks project only
  onto visible mesh faces; shared surface support merges instances across views,
  with at least two views per assigned face. Object bounds cover observed surfaces,
  not complete solids. Single-view classes remain raw detection evidence and are
  excluded from the repeated-image inventory. COCO classes omit doors, windows,
  cupboards and many small items. A neutral gray mesh retains material labels as
  metadata. Planar patch fitting finds observed junctions only where both patches
  support the edge; camera direction changes are distinct from room corners.
  These are predictions, not verified building structure or object/material truth.
- **Orientation:** registered camera image-up resolves the otherwise ambiguous
  sign of the camera-path vertical axis. `scripts/correct-scan-upright.py` can
  repair an uncalibrated saved scan, preserving an original geometry backup and
  semantic face order while rebuilding active labels, bounds and junctions.
  It does not claim measured gravity. Calibrated/textured/simulated scans need a
  separate migration and are rejected by this repair helper.
- **Recorded image textures:** calibrated RGB views create a UV atlas and embedded
  textured GLB. Centroid visibility rejects hidden faces, and the largest projected
  visible triangle selects the source view. Perspective-correct samples preserve
  original mesh face order. Faces without a usable view retain observed vertex
  colors; no missing image content is generated. UV seam vertices are duplicated
  without changing geometry. The lab can switch among vertex, photo and semantic
  colors; exports include the atlas, textured model and source-camera face map.
- **Capture and scale:** real registered RGB/depth/pose ZIP ingestion ([contract](docs/rgbd-package.md));
  v2 packages synchronize independent recorded depth, tracked poses and IMU
  streams using explicit clock offsets and bounded interpolation. Recorded pose
  rotation uses SLERP; missing sensors remain missing. RGB and registered depth
  share an optical correction map when distortion parameters are supplied.
  No synthesized sensors. Click two observed points and enter their measured
  distance to calibrate an RGB-only scan. Physics requires matching mesh identities.
- **Hazards:** implicit earthquake spring-network response, heat diffusion and
  hydrostatic flood exposure; time histories, threshold sequence, final
  stress/strain/displacement/temperature/pressure and full NPZ files. This is an
  exploratory surface model, **not validated building FEM, smoke CFD, flood
  flow or life-safety prediction**. Thickness, supports and properties are assumptions.
- **Solid finite elements:** an optional linear tetrahedral solver accepts explicitly
  authored, metric solid domains, or meshes the reviewed proxy's assumed floor and
  wall volumes. It solves small-strain isotropic elasticity, lumped-mass Newmark
  ground-motion response, implicit heat conduction/thermal expansion and integrated
  hydrostatic boundary traction. Complete nodal displacement/temperature and element
  stress/strain/pressure histories are downloadable. Furniture is excluded from the
  proxy solid domain. Numerical checks cover rigid modes, an analytic elastic bar,
  heat-energy conservation, oscillator energy and partially submerged buoyancy;
  these checks do not validate the real room's structure. See [domain contract and
  assumptions](docs/solid-domain.md). Unknown-only nodes are fixed and receive no
  heat or inertial loads in the surface solver (cache version v5).
- **Object behavior:** the lab defaults to rigid-body motion for named room proxies.
  Rapier 3D 0.21.0 solves gravity, compound-part collisions, friction and rotation.
  Earthquake forces act in room coordinates; rising still water adds assumed
  buoyancy and drag through 27 volume cells per component across three vertical layers. Bottles and slippers move independently. The cupboard is floor-supported and secured to an assumed wall attachment; shelf, mirror and
  towel rail are explicitly assumed wall-mounted. Each is linked to the nearest modeled wall patch and becomes a free body if that patch fails during an earthquake. Heating-only mode changes lumped object temperatures; material-fire mode adds
  the reference thermal damage behavior described below. Mass, contact friction, mounting and effective displaced
  water volume are illustrative priors, not learned measurements. Node.js and
  `npm.cmd ci` in `frontend/` are required for this backend scenario option.
  Saved trajectories include metric positions, quaternions and temperatures;
  playback moves the named neutral meshes and fills a visible water volume from
  floor to prescribed level, with submerged fractions and buoyancy metrics.
  Immersion is clipped above the floor so time zero starts dry despite small
  contact tolerances. These are prescribed-water reference scenarios, not flowing-water CFD.
  Flood runs now assume closed toiletries bottles with full outer-hull displacement,
  a backpack with 6 L temporary trapped air (90 s leakage) and up to 1.5 kg water
  uptake (45 s wetting), and separate towel cloth from its metal rail. The 0.3 kg
  cloth can wash off its assumed 1 N hold; its 2 L trapped air leaks over 12 s and
  water uptake reaches up to 0.9 kg over a 20 s time constant. It can float briefly
  then sink. The rigid cloth surrogate can remain caught on its rail or pinned
  under debris; it does not resolve folding or cloth slipping around a bar.
  These sealing/content values are unmeasured, explicit assumptions.
  Playback reports wet mass and remaining air; API object overrides can change them.
  Flood controls now include outside depth (default dry), current speed (default
  zero), direction, wall failure and reference strength. Inside/outside hydrostatic
  pressure differences and normal current drag load simply supported vertical wall
  strips. Sufficient bending demand releases existing brittle wall prisms and
  upper sections after all their adjoining lower supports fail. Doors and windows
  also lose their assumed supports, with solid material displacement after release.
  Mounted furniture follows its wall; equal levels with no current cause no pressure-driven failure.
  Released wall pieces receive pressure only while near their original boundary.
  Water/current remain prescribed after collapse; drainage, waves, erosion,
  reinforcement, resolved fabric and calibrated fastener failure are not modeled.
  Flood buoyancy and drag now use the inside level within the original floor
  footprint and the outside level beyond it, sampled at each immersion cell.
  Surrounding ground extends at least 50 m, or current speed × duration + 20 m,
  even when wall failure is disabled. This avoids the former artificial 50 m cliff
  in longer/faster transport runs. The flat surroundings remain assumed, not scanned.
  Playback reports how many moving objects/pieces left the room and their distance.
  **Show transported objects** fits the room and full recorded transport bounds,
  raises the camera range and removes room-distance fog; the room controls restore
  the close view. **Inspect carried objects** frames the farthest transported group
  at the selected time for a closer inspection. An outlined footprint identifies the original room. Outside
  water and reference ground are shown along the transport area at their own depth.
  Rerun old saved floods to use this behavior.
  Surface/solid previews now show hazard-specific temperature, displacement or
  pressure fields with a run-relative legend; legacy damage-only previews remain
  readable and require a new run for these fields. See [object behavior](docs/object-behavior.md).
- **Refined object buoyancy:** displacement follows mattress, frame and individual
  panel locations rather than empty object bounding space. Reference bed mass is
  65 kg with 65% effective retained mattress air; the desk reference is 12 kg and
  20 L displacement; open cupboard panels use an assumed 600 kg/m3 bulk density
  with no sealed cupboard-box air. None are measured properties or waterlogging
  predictions. Playback exposes assumed mass and fully submerged support.
  The default chair moves 16 cm forward to avoid intersecting the cupboard; existing
  models remain unchanged and require a new proxy version to receive this placement.
- **Earthquake playback:** rigid-body object poses remain relative to the room, while
  the viewer also shows a harmonic ground translation consistent with the prescribed
  acceleration/frequency. The static external grid supplies a reference. Actual-scale
  shaking is the default. Earthquake results start playback automatically, and new
  UI earthquake runs request 120 output steps to better resolve shaking; optional 5×/10× display magnification is labeled and changes
  neither forces nor object trajectories. A 0.3 g run with friction 0.4 may correctly
  leave most objects resting; stronger forcing is a separate reference scenario.
- **Object material assignments:** the lab lists current materials for every named
  object and its components, shared directly with fire-property assignment.
  Bed rails/legs and window bars are metal; coverings and pillows are fabric;
  uncertain covered legs, laptop casing and footwear stay unknown. The geometry
  bundle includes `object-materials.json`. Default material-fire playback shows
  burning and char only; temperature colours are a separate opt-in display and
  do not indicate ignition. Hovering a visible object part (or tapping on touch)
  shows its object name, assigned material and combustible/unknown status above
  the hit surface; material labels can be toggled. Hidden walls and fire overlays
  do not intercept labels, and picking scale/source points retains priority.
  Metal, glass, tile and plaster have no assigned fuel.
- **Material fire:** object-mode Fire now offers ignition and spread in addition to
  legacy heating-only runs. Current semantic face labels map each named part to
  explicit reference thermal/fuel priors; unknown or mixed parts receive no guessed
  fuel. Fixed walls, floor and mounted objects heat as well as loose furniture.
  The default is a 600 kW total, 180 s imposed fire base across the entire floor,
  sampled 2 cm above its top. Patch footprints tile the floor and share total power
  equally; power is not multiplied per patch. Floor heat visibility refreshes at
  2 Hz to bound processing cost, while thermal integration and contacts run more
  frequently. Rapidly changing exposure is approximated between refreshes. A
  localized point remains optional. Reduced
  radiation and upward plume exposure respect component box occlusion;
  occlusion follows moving components. A single room-air reservoir now receives
  80% of heat left after direct exposure and exchanges heat with all surfaces,
  so shielding no longer leaves components permanently at ambient temperature.
  Its assumed air mass, emissivity and air replacement are reference inputs,
  not a resolved hot layer or airflow prediction. The ledger includes stored air heat.
  In an explicit room, furniture exchanges heat with that reservoir; direct
  ambient radiation and the additional heat-loss coefficient apply only to the
  tagged room envelope (walls, floor, door and windows). Mounted furniture is
  still interior furniture. This avoids a fictitious cold outdoor sink on every
  cupboard panel and allows neighboring wood panels to ignite as they heat.
  apparent radiation angles are bounded so large nearby floors cannot capture
  arbitrary shares, and plume exposure travels upward. Total absorbed power is
  bounded by source power. Two thermal capacities represent
  a 3 mm surface layer and the remaining bulk. Ignited fabric, wood and plastic
  consume finite fuel and supply additional heat, capped by an explicit 300 kW
  reference ventilation limit. These values are illustrative, not measured.
  Thermal strength loss can release existing free assembly joints; plastic bodies
  soften through an assumed vertical compression shared by their colliders and
  rendered geometry. Plastic softening progresses from the 100 °C reference onset
  to full compression at 220 °C, separately from the 350 °C ignition threshold;
  the component table identifies softening even before combustion. This is not
  liquid melting or measured polymer behavior. Wood still requires 320 °C to
  ignite; combustible does not mean every component burns within a given run.
  Existing saved scenarios retain their old results; rerun to use these changes.
  Saved fire scenario choices show their source power and duration for comparison.
  Fuel loss reduces rigid mass with a 10% residue floor.
  Floor and component flames share three instanced layers to limit draw calls.
  Tall wooden parts now use up to six vertical thermal regions, rather than one
  averaged temperature across the entire panel. Regions partition the original
  mass, external area and finite fuel; they do not duplicate those quantities or
  change saved geometry/material labels. Local heating can ignite a lower edge
  while the upper panel is still cool. The viewer shades each region from its
  computed char and temperature-dependent scorch history, and places flames at
  burning regions. Scorch below ignition is an illustrative surface mark, not
  burned fuel or a validated pyrolysis calculation. Strength loss is averaged
  within each panel so a single hot region does not fail the whole assembly.
  Restarted/rewound playback restores the neutral appearance. Existing results
  remain saved; run a new scenario for the vertical thermal calculation.
  Visible flames rise from component lower faces and the floor burner; cumulative skin charring and soot darkening and a qualitative
  ceiling smoke layer accompany component temperature/fuel tables and event times.
  JSON exports contain all component histories and an energy ledger; NPZ includes
  thermal damage, deformation and effective body mass. Current mounts remain fixed.
  This is not combustion CFD, smoke/toxicity prediction, polymer chemistry, glass
  shattering or building collapse. See [fire assumptions](docs/material-fire.md).
- **Impact assembly breakage:** movable fan, desk, laptop and bed assemblies
  can release their named components after contact impulse exceeds an explicit
  reference joint threshold. The molded plastic chair stays intact by default and can slide or tip;
  a breakable chair requires an explicit joint-threshold override. Pieces keep mass and inherit translational/angular
  velocity without an artificial explosion. The cupboard stays secured while its modeled wall support remains intact,
  including during floods; previous free-cupboard runs are
  retained and labeled legacy. Breakage is optional. Event time, contact impulse,
  threshold and released parts are shown in playback. NPZ uses an `active` mask to
  distinguish intact objects from released pieces on a fixed registry axis.
  This is assembly joint failure, not glass shattering, continuum fracture, or
  measured material/joint strength. New UI earthquake runs default to a clearly
  exploratory 0.6 g reference; old scenarios preserve their original parameters.
- **Reference wall cracking:** object-mode earthquake runs can overlay growing dark
  cracks on explicit wall surfaces. A linear 2D plane-stress triangular finite-element
  model keeps window/door openings empty and calculates local principal stresses.
  Traces start at opening corners, branch under reversing loads and follow stress
  directions; connected growth stops below the tensile threshold. A prescribed
  story response uses an assumed 0.1 s period and 8% damping, not measured building
  dynamics. Modulus and strength follow assigned surface material priors (plaster
  defaults to 2 GPa and 0.5 MPa); Poisson ratio 0.2 is a reference choice.
  The lab lets users change the strength and story period, disable calculation or hide the marks.
  Crack marks use visibility-enlarged widths (minimum 12 mm graphic width),
  distinct from recorded estimated opening. Detached assembly pieces receive dark
  outlines and per-assembly piece-count labels, so gray floor-level debris stays
  visible; these can be disabled without changing trajectories.
  Crack paths are deterministic and confined to named wall panels, with progressive
  length and visibility-enlarged width. Peak demand, irreversible growth and event
  times are exported. With **Wall sections can break and fall** enabled (default
  for new object-mode earthquake runs), explicit homogeneous brittle panels can
  detach: in-plane demand must exceed 1.8 times the material tensile prior with
  connected crack growth, or fixed-end out-of-plane strip bending must exceed
  that prior. Original panel colliders are removed and exact-volume triangular
  prisms fall under gravity and shaking, collide with furniture and accumulate
  on the floor. An explicit reference ground ring extends at least 50 m beyond the room
  at floor height for debris contacts; the surroundings are assumed, not scanned.
  Window assemblies detach when their surrounding wall releases; glass remains
  intact within the released assembly rather than being simulated as shards.
  Cupboard, shelf, mirror and towel rail have explicit assumed nearest-wall
  support dependencies. When their linked patch fails, the fixed collider is
  replaced by the intact assembly as a dynamic body, preserving its mass and
  shape. The cupboard stays on the floor and can slide or tip; hanging objects
  fall. No launch impulse is added. Reference masses are 35/4/5/1.5 kg respectively,
  with mass overrides supported. Support links and loss events are saved; playback
  distinguishes secured from released objects. Independent fastener pullout,
  floor-anchor resistance, glass shards and flexible towel motion are unmodeled.
  Rerun old saved scenarios to use these support dependencies.
  After support loss the cupboard's wooden cabinet joints can also detach on
  impacts above an illustrative 20 N·s threshold (editable through the existing
  `cupboard` break-impulse override). Its nine named wood panels become separate
  bodies with conserved mass and inherited rigid-body velocity. Impact assembly
  breakage can be disabled independently; an unanchored cupboard may slide while
  staying upright. The viewer labels an intact released cupboard **unanchored**,
  then labels detached panels as pieces. Release status persists after joint
  failure, and exports contain one registry entry per part. Old saved scenarios
  retain their original behavior; run again for cabinet joint failure.
  Contact solves involving released wall assemblies have a bounded six-minute
  execution budget (other object runs retain three minutes). Dense debris can
  take several minutes on this PC; this limit changes no physics parameters.
  No explosive launch velocity is added. Material density sets
  debris mass; metal, wood, unknown and mixed facades remain fixed in this model.
  Geometry, active fragments, failure times, demand and limits are saved for
  replay/export. Cutaway hides matching wall debris too. Old scenarios preserve
  their original fields; rerun to see wall release. The API flag is `wall_failure`.
  This assumes unreinforced, homogeneous panels of the proxy thickness; surface
  plaster does not prove that construction. There is no progressive nonlinear
  structural solver, rebar, roof/floor collapse, measured fastener strength
  or safety assessment. Up to 400 wall pieces are allowed; wall contacts can
  substantially increase run time. See [wall cracking](docs/wall-cracking.md).
- **Viewer/export:** `/lab/<model-id>` provides flat material colors that match the
  legend without lighting washout, per-material
  visibility, reference picking, jobs, saved scenarios and time playback. ZIP
  export includes GLB/OBJ/PLY, labels, calibration, property priors and static Gazebo SDF.
- **Services:** SQLite/WAL persists jobs, projects, owner/editor/viewer roles,
  account sessions and version metadata. Simulation caches include scenario,
  scale, material and solver version. Object-run cache keys also fingerprint the
  wall calculation sources, preventing stale cracks after a wall-model change. Restarted active tasks become interrupted.
- **Offline learning:** real image/mask fine-tuning and held-out per-class IoU;
  overlapping image paths and identical train/validation content are rejected.

The default model recognizes glass, concrete, wood, metal and paint/plaster.
It does **not distinguish drywall**. The canonical class set supports drywall
for a suitably trained custom model or explicitly assigned reference ground
truth. Public defect/taping models are not reliable substrate classifiers.

### Optional Gazebo desktop simulator on Windows

Gazebo Jetty can run in a separate **Ubuntu-24.04 / WSL 2** environment with
WSLg desktop graphics. The installer uses the
[official Gazebo Ubuntu packages](https://gazebosim.org/docs/jetty/install_ubuntu/).
This PC has Gazebo Sim 10.5.0 installed; the included shapes world passed a
200-step headless physics run. The launcher defaults to the Ogre 1 compatibility
renderer because Ogre 2 produced graphics errors on this WSL setup.
After repairing the WSLg shared-memory mount and restarting WSL once, the
Gazebo desktop and shapes scene were visually verified with COPY MODE cleared.
Gazebo is optional; SpatialMind's browser scenarios continue to use their existing
solvers. Installing Gazebo does not connect those scenarios to a Gazebo world.
The current Gazebo SDF export is static geometry, not a working disaster solver.

To install on another Windows PC with WSL 2 already enabled:

```powershell
wsl --install -d Ubuntu-24.04
wsl -d Ubuntu-24.04 -u root -- bash /mnt/d/SpatialMind/scripts/install-gazebo-wsl.sh
```

Complete the Ubuntu account setup before running the second command. On this
PC, the regular `ryann` Linux account has already been created and selected as
the default for Ubuntu-24.04. Launch the included shapes example from PowerShell:

```powershell
cd D:\SpatialMind
.\scripts\start-gazebo.ps1
```

Press Play in Gazebo to run the example. Pass `-World 'D:\path\world.sdf'` to
open a local SDF world; keep its referenced mesh files beside the extracted
export. The launcher converts Windows file paths to WSL paths and uses Qt's X11
backend for WSLg. It restores a missing `/mnt/shared_memory` mount before launch
and records that mount in this distribution's `/etc/fstab`, addressing the
[WSLg blank-window / WARN:COPY MODE issue](https://github.com/microsoft/wslg/issues/1456).
The launcher does not restart WSL. If an already-running WSLg session remains in
COPY MODE after the mount repair, close Linux applications and run
`wsl --shutdown` once before reopening Gazebo; this stops all WSL distributions
and any Docker workloads hosted there. A Linux file lock prevents duplicate project
launches, and the dedicated `spatialmind-gazebo` transport partition separates
the example from unrelated Gazebo worlds. If graphics fail, try
`-SoftwareRendering`; this can be slower. `-RenderEngine ogre2` explicitly selects
the advanced renderer if supported by a different PC's graphics stack.
To open **Export geometry, labels & Gazebo asset**, extract the entire downloaded
ZIP, keeping the entire extracted folder together. Close any existing project-launched
Gazebo window, then run:

```powershell
powershell -ExecutionPolicy Bypass -File D:\SpatialMind\scripts\start-gazebo.ps1 -World 'D:\SpatialMind\exports\room\world.sdf'
```

Replace the example SDF path with the extracted file's actual path. Use the SDF
world, not Gazebo's **Load configuration** dialog (which expects GUI `.config`
files). New exports contain `world.sdf` (lit interior cutaway), `world-full.sdf`
(all walls), and `model.sdf` (complete model asset). Named binary STL meshes retain
the saved scene's component geometry and transforms, with neutral materials,
Y-up to Z-up conversion, and calibration scale applied once. The camera is fitted
to the room bounds. A dedicated GUI policy prevents the default camera from
overriding that view. Structured scenes use their existing cutaway metadata;
raw scans get no guessed cutaway. Both worlds retain the complete original
collision mesh, including visually hidden walls. Nothing is removed from the
source scan. `gazebo/manifest.json` records the hidden surfaces and scale.
Binary STL avoids an OBJ rendering failure observed with this Gazebo installation;
neutral surface appearance comes from explicit SDF materials. The original OBJ is
retained as the complete collision mesh and as an unchanged source export.

The worlds select Bullet Featherstone because the installed DART/ODE collision
implementation crashed on the original room mesh. The asset can also be opened
with `-PhysicsEngine bullet`. Exported components remain static: they do not
acquire independent motion or SpatialMind disaster behavior. Fidelity is to the
saved reconstruction, whose unmeasured dimensions and estimated objects retain
their original uncertainty; export does not make them measured ground truth.
The Linux packages and settings live inside Ubuntu-24.04, separate from the
existing Ubuntu distribution and the SpatialMind Python environment.

### Gazebo-only robot rescue mission

The complete mission passed in the visible Gazebo window with accurate wall
outlines: the original driven route intersects a simulated fallen right-wall
slab, and the robot takes a different route to collect and deliver the marked
package. The final audit checked 1,460 actual pose samples, continuous path
clearance, retracted cargo, confirmed release, and all 98 retained collidable
parts, including 34 wall fragments. Earlier rectangular-map delivery tests are
superseded. Evidence is saved in `data/verification/gazebo-rescue-audit.json`,
with the route comparison in `data/verification/gazebo-rescue-route-check.png`.

The robot is a separate Gazebo mission, not part of SpatialMind's browser viewer.
The mission builder reads a saved structured room and creates an independent mission
copy. New rooms retain their saved dimensions by default (`--horizontal-factor 1`).
The existing hostel demo explicitly uses twice the width and length (**6.4 × 7.2 × 2.75 m**),
with height, wall thickness and furniture sizes retained. Floor/wall/opening spans expand
horizontally; furniture assemblies move as units. Geometric support overlap keeps
supported items with their supports. Source scans and their labels are unchanged.

Build the room and a reference earthquake aftermath on Windows:

```powershell
cd D:\SpatialMind
backend/.venv/Scripts/python.exe scripts/build-gazebo-mission.py --source backend/models/721058fc-4830-4a8e-ae67-97fc254ffada --output exports/robot-mission --horizontal-factor 2 --acceleration-g 1.1 --require-wall-detour
```

This runs the existing Rapier object/wall-failure solver for an 8-second reference
scenario: 2 seconds of 0.5 Hz ground shaking followed by 6 seconds of settling.
The optional API parameter `earthquake_motion_duration_s` stops shaking early;
its default `null` keeps shaking for the full scenario as before.
The Gazebo challenge uses `--wall-debris-span-m 2.8` to retain large
triangular wall slabs; this is a disclosed fracture-size assumption, not an
observed fracture pattern. The browser/API default remains 0.85 m. Both sizes
partition the same panel volume and retain its material and mass.
`--aftermath exports/robot-mission/earthquake-slabs` reuses a matching saved
aftermath on rebuild; mismatched geometry is rejected. The terminal rigid-body
poses and released wall meshes become a frozen, collidable Gazebo aftermath,
not a new Gazebo structural simulation or a validated earthquake prediction.

Install the official Gazebo Python bindings in Ubuntu-24.04 once:

```powershell
wsl -d Ubuntu-24.04 -u root -- apt-get install -y python3-gz-transport15 python3-gz-msgs12
```

After a successful build, open the mission (it starts running automatically):

```powershell
powershell -ExecutionPolicy Bypass -File D:\SpatialMind\scripts\start-gazebo-mission.ps1
```

The robot patrols to the marked package and returns, loads the earthquake
aftermath, replans to the package, and attaches with a range-gated magnetic coupler.
It lifts the package above the chassis and retracts the carriage to carry the
package over its platform. At the return area it extends, lowers and releases
the package. Attachment, lift/retraction clearance, and final release require Gazebo
feedback. The coupling system is loaded only after the robot reaches the
package, so it cannot carry the package during the initial patrol. The amber
package has a white cross; a green floor marker identifies the return area.
Close Gazebo before starting a new
run. `-Headless` runs the same mission without its desktop window. Results and
command/position traces are saved to `exports/robot-mission/mission-result.json`;
Gazebo diagnostics are in `gazebo.log`. Failure, stale feedback, blocked goals,
unsafe ground contact, and timeouts stop the wheel commands and record a failed
mission instead of reporting success or teleporting the robot.

Navigation uses A* with no diagonal corner cutting, smoothed clear segments,
bounded speed/turn commands, and checked forward motion. Geometry is sampled
over the full robot height using clipped convex mesh outlines rather than filled
axis-aligned bounding rectangles. Both unloaded and retracted-cargo footprints
use a conservative 0.35 m radius. Loaded checks cover 0.60 m height rather than
the unloaded 0.38 m; the controller also verifies the actual cargo stays within
the checked envelope. A larger 0.52 m clear area allows extension at the base.
Planning adds a 0.05 m steering margin. Motion checks use continuous distance to
the actual outlines rather than treating every position in a grid cell alike.
Obstacle extraction starts 2 mm above the reference floor, so thin fallen panels
below 2.5 cm are still avoided instead of being mistaken for traversable ground.
Planning updates from the intact map to the actual exported aftermath
map. The circular footprint is conservative; it does not model wheel climbing,
deformable debris, or manipulation planning. Ground-truth Gazebo poses and known
geometry supply localization and obstacles: this is **not onboard lidar, SLAM,
or real-world autonomous rescue**. Spherical wheel contacts and a low-friction
front and rear support balls approximate a small differential-drive platform. Pickup uses a
Gazebo detachable fixed joint, vertical lift and horizontal carriage joints, not an articulated
grasping arm or person lifting.

With `--require-wall-detour`, the builder requires fallen wall debris to block the original unloaded
route's centreline to cross an actual wall-fragment outline and force at least
a 0.25 m detour with the **same unloaded footprint**.
It also checks that a loaded return path exists. It selects test endpoints but
never relocates debris or removes an obstruction to make a route succeed. If
the saved aftermath has no such challenge, the build fails. All simulated
aftermath meshes remain collidable, including fragments outside the room.
`mission.json` records both routes, their lengths, the wall-debris obstacle
bounds/outlines and all exported part names under `avoidance_evidence`. The path follower
retains tight corner waypoints until the next segment is clear, keeping each
scene's route stable while checking commanded motion. A failed or incomplete
build blocks launch, so an older clear-path export is not silently replayed.
Visible playback can run slower than real time; the verified run on this PC
took about three minutes for the complete patrol and rescue sequence.

### Other exported rooms, fire and flood missions

**Provenance:** the original hostel room (`721058fc-4830-4a8e-ae67-97fc254ffada`)
is an earlier video-reviewed, approximate reference proxy, with assumed dimensions
and editable furniture templates. It was not a fully automatic recovery of exact
room geometry. The Gazebo conversion, resizing, simulation and robot routes are
generated by the program. Newer rooms whose layout records `automatic-structure-*`
are program-generated fitted structures; their inferred geometry, labels and materials
still carry uncertainty. Each mission records that provenance in `mission.json`.

A static Gazebo export preserves saved named mesh surfaces, scene transforms and
calibrated scale (Y-up is converted to Gazebo Z-up). At factor 1 the mission builder
also retains every named mesh's vertices and triangles before applying a disaster;
an incomplete entity map is rejected instead of silently dropping geometry. Gazebo
uses neutral STL surfaces and can hide walls for an interior cutaway, while keeping
their collisions. Textures, raw observed-detail overlays and browser effects are not
identical. Export fidelity is fidelity to the **saved structure**, not proof that the
reconstruction or its dimensions exactly match the real room.

Store downloaded **full SpatialMind export ZIPs** under `D:\SpatialMind\exports\imports\`
(create the folder once). Keep each ZIP or its extracted contents together. A lone
GLB, OBJ or `model.sdf` can be viewed as a static asset but lacks the structure,
calibration and material data required for these missions. Export the generated
structure, rather than its original raw scan. Material artifact paths in new full
exports are made portable; re-export older bundles if they reference missing job folders.

Build missions for any suitable exported room from PowerShell:

```powershell
cd D:\SpatialMind
New-Item -ItemType Directory -Force .\exports\imports
# Save the downloaded full export here as bedroom.zip first.
.\scripts\new-gazebo-mission.ps1 -Source .\exports\imports\bedroom.zip -Name bedroom -Hazard earthquake
.\scripts\new-gazebo-mission.ps1 -Source .\exports\imports\bedroom.zip -Name bedroom -Hazard fire
.\scripts\new-gazebo-mission.ps1 -Source .\exports\imports\bedroom.zip -Name bedroom -Hazard flood
```

`-Source` also accepts an extracted full export or a saved `backend\models\<id>`
structured model folder. `-HorizontalFactor 2` optionally enlarges a new mission;
the default is 1. Generated folders are `exports\missions\<Name>\<Hazard>\`.
The helper refuses to overwrite an existing mission: choose a new name to rebuild,
or use the lower-level builder with a new `--output`. Do not rename individual
mesh files or move files out of a mission folder. The whole generated folder can
be moved on this PC; SDF mesh references remain relative.

Run any generated mission, choosing its folder and mode:

```powershell
$mission='D:\SpatialMind\exports\missions\bedroom\fire'
.\scripts\start-gazebo-mission.ps1 -Folder $mission -Mode normal
.\scripts\start-gazebo-mission.ps1 -Folder $mission -Mode aftermath
.\scripts\start-gazebo-mission.ps1 -Folder $mission -Mode rescue
.\scripts\start-gazebo-mission.ps1 -Folder $mission -Mode all
```

Close the previous window between modes. `normal` patrols and returns in the intact
room; `aftermath` loads the saved damaged scene without driving the robot;
`rescue` loads that scene and retrieves the package; `all` performs the complete
normal-patrol → aftermath → retrieval sequence. Each launch starts a fresh world,
not a continuation of the preceding mode. `-Headless` enables the same controller
without a desktop window. Each mission has an isolated Gazebo Transport partition,
recorded in `transport-partition.txt`, so separate rooms do not share robot commands.
Results and traces are in that folder's `mission-result.json`; the stage is recorded
explicitly. A completed controller run is also saved as `mission-result-<mode>.json`,
so inspecting the aftermath does not erase the last complete retrieval trace.
The robot exists only in the Gazebo mission.

Fire uses the existing material-fire solver with an entire-floor heat source,
finite combustible fuel, wood scorching/charring, plastic softening, and computed
assembly failure where thresholds are reached. Noncombustible materials do not
gain invented fuel. Exported aftermath collision meshes include the computed
plastic deformation; charred surfaces are darkened. The Gazebo builder defaults to
a disclosed severe entire-floor reference fire of 300 s at 1 MW; browser/API defaults
remain separate. This does not guarantee ignition of every wooden object. Exposure
is configurable with `--duration-s` and `--heat-power-w` on `build-gazebo-mission.py`.
Flood defaults to 20 s, 1 m prescribed inside/outside water and 0.6 m/s current;
buoyancy, water uptake, drag and supported-object release use the existing solver.
Use `--water-level-m`, `--outside-water-level-m`, `--flow-speed-m-s` and
`--flow-direction-deg` to change the reference flood. Unequal water levels can
apply differential pressure; sufficiently large demands can release wall fragments
under the existing reference strength model. Failure is not forced for every flood.

These are **aftermath missions**: heat/water forces are switched off after the
hazard run, terminal poses restart at rest, and a separate Rapier gravity/contact
pass lets loose items land before exporting a dry, extinguished scene. It retains
wet effective mass and thermal deformation. `settling.json` records the pass;
`--settle-s` controls its duration and a moving terminal state fails the build.
This is an abrupt environmental removal assumption, not a simulation of drainage,
firefighting or cooling. Active flames, smoke and flowing water are not simulated
by Gazebo, and the robot is not rated for entering them. All remaining damaged
meshes, including displaced furniture, are retained as static collision geometry;
there is no native Gazebo combustion, flooding or live wall-collapse solver.

Goals are selected from geometry with an intact route, an aftermath approach and a
loaded return route. General rooms do not need artificial wall destruction to
qualify. If a flood or fire leaves the original route clear, the program reports
that fact and may use the same route. It never deletes or moves an obstacle to
manufacture a successful mission. Rooms too small or blocked for this robot fail
with a reason rather than receiving a fabricated route. These remain illustrative
reference scenarios with assumed material properties and known-map navigation.

#### Thermal weakening and structural fire aftermath

Component-fire v6 / object solver v15 applies irreversible reference residual
capacity curves for wood, plastic, metal, plaster/drywall, concrete and glass.
They combine exposed-face and cooler core temperatures, exposure dose and actual
fuel loss; plastic softening also reduces capacity. Metal can lose strength without
burning. A merely black surface is not treated as a consumed structural section.
Free and fixed assemblies with available component joints can fail when capacity
falls below assumed cold gravity utilization (`fire_cold_utilization`, default .25).

Walls compare reduced tensile capacity against restrained thermal-gradient demand
plus gravity acting on a reference thermal bow. `fire_restraint_ratio` defaults to
.1. These are explicit scenario assumptions, not inferred boundary conditions or
measured fastener/building loads. Failed panels release volume-preserving triangular
prisms with a temperature-derived initial bow and zero invented throwing velocity.
Attachments/windows release when their wall support fails. Upper wall patches
release when all modeled adjoining lower supports fail. The floor slab has no
invented roof/column load or automatic thermal collapse rule.

Room envelope heating uses the interior face area. Its hot inner skin exchanges
heat with the room and core; outdoor losses act on the exterior/core reservoir,
instead of cooling the inner skin directly through the wall. The heat ledger remains
conservative. `preview.json` records per-part `thermal_structure` capacity histories;
`summary.json` records structural events with temperatures, stress, capacity ratio
and assumed demand, and `mission.json` includes terminal states and failure events.
All future material-fire runs use these rules; existing saved runs need rebuilding.

The physical mechanisms follow the distinction between temperature-dependent
strength/stiffness, thermal expansion and construction-specific damage discussed in
[NIST's structural fire design guidance](https://www.nist.gov/publications/best-practice-guidelines-structural-fire-resistance-design-concrete-and-steel-buildings).
The numerical curves and restraint/load assumptions here are simplified demonstration
priors, not a reproduction of a structural design standard. A plaster surface label
does not prove a homogeneous plaster wall: the existing panel thickness/material
scenario remains an assumption. Reinforcement, concealed supports, concrete spalling,
resolved sagging, roof loads and building-scale progressive collapse are not modeled.
Cooler or unrestrained surfaces are not forced to collapse.

The rebuilt hostel thermal-fire mission is in `exports\missions\hostel\fire-structure`:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-mission.ps1 -Folder .\exports\missions\hostel\fire-structure -Mode all
```

Use `-Mode aftermath` to inspect its saved damage immediately, or `-Mode rescue`
to start retrieval without the intact-room patrol. The older `fire` and `fire-severe`
folders retain earlier reference snapshots; they do not acquire new structural
failures without rebuilding. The rebuilt fire mission passed a complete native
Gazebo patrol and retrieval: seven thermal wall-capacity failures, eight support
failures, 94 retained collidable parts (26 wall fragments), and 908 audited actual
robot poses with continuous clearance checks. The package was released 0.197 m
from base. Evidence: `data/verification/gazebo-structural-fire-audit.json`.

#### Flood structural damage and wet materials

Flood reference v2 / object solver v16 adds immersion-duration-based capacity
loss for homogeneous reference drywall and plaster panels. Wet exposure is
integrated from the prescribed inside/outside levels; saturation follows a
600 s reference time constant (`flood_wetting_time_s`, configurable from 30 s).
The illustrative fully saturated strength floors are 20% for drywall and 40%
for plaster. `flood_wet_strength=false` disables this reduction. These coefficients
are scenario assumptions, not manufacturer measurements. Concrete, metal and
unknown materials do not acquire this gypsum strength loss or instant corrosion.
Surface plaster is not evidence that an unseen structural substrate is plaster.

Wall demand includes differential hydrostatic pressure and normal current drag.
When demand exceeds the remaining capacity, panels release collidable prisms;
attached cupboards, windows, doors and fixtures lose their failed wall supports.
Upper wall patches release after all adjoining lower supports fail. Object
collisions can break named furniture assemblies under the existing impulse rules.
The material-specific bottle, backpack and towel buoyancy/uptake models remain.
Wooden component fractions also receive a disclosed reference uptake of up to
20% dry wood mass over 1800 s, affecting weight and buoyancy. Observed material
assignments retain precedence over separately disclosed category assumptions.
There is no instant wood rot or rust, nor simulated foundation scour, waves or
flow redistribution after a wall breaches.

The qualitative distinction between pressure, current and buoyancy follows
[FEMA's flood-load guidance](https://www.fema.gov/sites/default/files/documents/fema_technical-bulletin-3_1-2021.pdf).
Gypsum vulnerability to water exposure is described by the
[Gypsum Association](https://gypsum.org/2019/05/moisture-in-gypsum-panel-products/);
the numerical wet-strength/time coefficients above are independent demonstration
priors. Equal water levels and mild current need not cause a wall collapse.
The original `exports\missions\hostel\flood` is such a mild saved example.

The stronger reference case is built programmatically at
`exports\missions\hostel\flood-structure`, using a 30 s rise to 1 m inside,
2 m outside and 0.8 m/s current. It retains the actual simulated fragments;
objects displaced outside the room are not deleted. Flood contact integration
uses 240 Hz, 20 solver iterations, four CCD substeps and 2 cm speculative contact
prediction to improve small-fragment/large-slab contact. Runs with a body passing
entirely below the assumed ground are rejected, and unsettled terminal states
also block mission launch. A failed build is not a completed export.

`summary.json` and `mission.json` record `flood_structure`: per-panel wet exposure,
saturation, residual strength ratio and structural failure events. Robot missions
still enter only after the prescribed water is removed and loose items settle
under gravity. This does not simulate drainage or rate the robot for active flooding.

Open the stronger saved flood aftermath or run its robot mission:

```powershell
cd D:\SpatialMind
powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-mission.ps1 -Folder .\exports\missions\hostel\flood-structure -Mode aftermath
# Close that window before running the complete normal patrol and retrieval:
powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-mission.ps1 -Folder .\exports\missions\hostel\flood-structure -Mode all
```

To build the same reference flood for a different exported structure, pass its
folder or full ZIP to `scripts/build-gazebo-mission.py`, with a separate `--output`,
`--hazard flood --duration-s 30 --water-level-m 1 --outside-water-level-m 2
--flow-speed-m-s 0.8 --settle-s 30`. These loads are scenario choices; the actual
failures and trajectories are computed from that room's geometry and material
assignments. The builder does not manually recreate the room or place rubble.

The stronger flood mission passed its complete Gazebo patrol and package retrieval.
The audit checked 2,226 actual robot poses and continuous route clearance, confirmed
12 failed wall panels and 8 other support releases, and retained all 98 collidable
parts, including 34 wall fragments. The released package finished 0.201 m from
base. No simulated body passed below the reference ground. Evidence is saved in
`data/verification/gazebo-structural-flood-audit.json`; the complete trace remains
in that mission's `mission-result-all.json` when the aftermath-only view is opened.

### Enhanced Gazebo earthquake, fire and flood suite

New missions include **recorded disaster playback** between the normal patrol and
retrieval, rather than jumping directly to a terminal snapshot. The Rapier run
records adaptive motion samples around real computed failure events. Gazebo
interpolates position and shortest-arc orientation, replaces intact assemblies
with their recorded fragments at failure boundaries, and shows recorded plastic
compression and material-dependent charring. Earthquake playback also grows the
solver's stress-guided cracks. Fire shows curved, emissive plumes with a bright
core and smooth qualitative flicker only for
the external source and burning components, plus a qualitative smoke layer.
Flood shows the prescribed rising inside water level and outside level bands
while the recorded objects move. Effects do not change confirmed material labels.
Water and smoke use one SDF transparency setting with opaque material alpha;
opacity is not multiplied twice.

All three cases now use improved contact resolution (20 solver iterations, four
CCD substeps and 2 cm speculative prediction). Flood wall-failure runs use 240 Hz;
other hazard runs use at least 120 Hz. Every enhanced mission records a separate
post-event gravity/contact settling stage, including earthquakes. This pass restarts
terminal poses at rest after hazard forces are removed; it is not a drainage or
cooling solver. Recorded motion and fracture receive more viewing time than quiet
heating; the model clock and viewing clock are separate. The default overview lasts
40 s (`--playback-seconds`), without changing forces or solver duration. Asset
loading is additional: the intact room stays visible while replay variants load.
The generated `playback-assets.zip` is unpacked into temporary Ubuntu storage to
avoid repeatedly reading hundreds of small files across the Windows/WSL boundary.

**Execution boundary:** the disaster stage is visual replay of the saved Rapier
solution, with no event-time collision coupling to the Gazebo robot. The parked
robot retains a floor collider. All actual aftermath collision meshes replace the
replay before the robot moves, and leftover replay entities are checked and removed.
This is not native Gazebo combustion, fluid CFD, live structural simulation or a
robot survivability experiment. The artificial package is a retrieval target, not
evidence that a real object would survive a disaster. Ground-truth localization and
known geometry remain the navigation inputs.

Goal selection now prefers a reachable route that genuinely crosses fallen wall
geometry before the disaster and detours around it afterwards. It uses a bounded
256-candidate challenge search; when that search finds none, it selects another
reachable retrieval target and records whether a wall detour was demonstrated.
Debris is never moved or omitted to produce a route. Some scenarios naturally
leave the original route open; a successful retrieval alone does not demonstrate
wall avoidance. The same selection logic applies to future exported rooms.

Build all three hazards from any suitable full export or saved generated structure:

```powershell
cd D:\SpatialMind
powershell -ExecutionPolicy Bypass -File .\scripts\new-gazebo-mission.ps1 -Source .\exports\imports\bedroom.zip -Name bedroom-enhanced -Severity strong
```

The helper now defaults to `-Hazard all`. Single-hazard builds remain available
with `-Hazard earthquake`, `fire` or `flood`. Scale defaults to 1; use
`-HorizontalFactor 2` only when deliberate enlargement is wanted. Choose a new
name to rebuild an existing suite. Individual hazards retain their own build
status; `suite.json` is ready only if every requested hazard built successfully.
The standalone builder also accepts `--severity`; explicit numeric inputs take
precedence over preset values.

| Reference severity | Earthquake acceleration | External floor fire | Flood inside / outside / current |
| --- | --- | --- | --- |
| mild | 0.2 g | 150 kW, 60 s | 0.3 / 0.3 m, 0.2 m/s, 20 s |
| moderate | 0.6 g | 500 kW, 180 s | 1 / 1.5 m, 0.6 m/s, 30 s |
| strong | 1.1 g | 1 MW, 300 s | 1 / 2 m, 0.8 m/s, 30 s |

These are teaching inputs, not magnitude-to-site ground-motion predictions,
weather forecasts, measured fire loads or guaranteed amounts of damage. Materials,
supports and actual geometry determine which reference thresholds are crossed.
The original hostel example remains a video-reviewed proxy; automatic-room
conversions retain their own provenance and uncertainty. No room or rubble is
manually recreated by the suite builder.

Run a hazard and select the stage:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Folder .\exports\missions\bedroom-enhanced -Hazard earthquake -Mode all
powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Folder .\exports\missions\bedroom-enhanced -Hazard fire -Mode disaster
powershell -ExecutionPolicy Bypass -File .\scripts\start-gazebo-suite.ps1 -Folder .\exports\missions\bedroom-enhanced -Hazard flood -Mode rescue
```

`all` performs normal patrol → recorded disaster → settling → package retrieval.
`disaster` plays the hazard and settling, then leaves the collidable aftermath open.
`normal`, `aftermath` and `rescue` retain their separate-stage meanings. Close a
window before relaunching the same hazard. Older saved missions still support their
snapshot workflow, but need rebuilding for disaster playback. The suite launcher
defaults to `exports\missions\hostel-enhanced` on this PC and accepts `-Headless`.

`playback.json` contains model/viewing times, geometry/material metadata and recorded
poses. `playback-status.json` reports progress; `playback-result.json` records sent
samples, actual Gazebo pose checks and collision-restoration results. A separate
transport process drives the replay to avoid blocking the robot's pose callbacks.
The complete robot trace is preserved in `mission-result-all.json` even when the
aftermath-only view is opened later. Build/physics time depends on fire duration,
mesh complexity and debris contacts; detailed suite builds can take several minutes.

The strong `hostel-enhanced` suite was exercised in Gazebo on this PC through
normal patrol, disaster playback, settling and package delivery. The final audit
checked 5,758 actual robot poses and their connecting navigation segments, plus
60 live replay pose checks. All three packages were delivered within 0.21 m of
their bases. Earthquake retained 98 collision parts (34 wall debris parts), fire
94 (26), and flood 98 (34). The earthquake target demonstrates a real wall-slab
detour; the selected fire/flood routes do not demonstrate a wall detour. No debris
was removed or repositioned for navigation. Results and execution limits are in
`data/verification/gazebo-enhanced-suite-audit.json`. Fire rendering was also
checked in the live Gazebo window. These results validate this reference suite,
not every possible future room or the accuracy of real disaster predictions.

### Run the reconstruction workflow

```powershell
cd D:\SpatialMind
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements-materials.txt
backend/.venv/Scripts/python.exe scripts/create-reference-scene.py
cd frontend
npm.cmd ci
npm.cmd run build
```

Use the local launcher, which now loads `backend/.env` and keeps the backend on
loopback. Open `/lab/reference-room` for the clearly marked synthetic 6 x 4 x 3 m
scene; its labels are manually assigned ground truth, not CV predictions. Open
a real scan's lab from the library for learned labels and measured calibration.

This installation's `.venv` uses the scientific packages preserved locally in
`D:\SpatialMind\backend\vendor\scientific-runtime` through an untracked `.pth`.
Additional vision/test dependencies remain in `backend/.venv`. COLMAP's CPU and
CUDA builds are stored in `D:\SpatialMind\tools`, and `backend/.env` points there.
The older Documents checkout is no longer required. Fresh machines should install
the requirements normally instead of copying this machine's Python environment.

```powershell
backend/.venv/Scripts/python.exe -m pytest tests/test_architecture.py tests/test_workflow_api.py tests/test_capture_motion.py -q
backend/.venv/Scripts/python.exe scripts/train-materials.py data/materials/dataset.json backend/checkpoints/custom-materials --epochs 10
backend/.venv/Scripts/python.exe scripts/manage-users.py my-user --local-role owner
```

The complete suite is `backend/.venv/Scripts/python.exe -m pytest tests -q`;
Checks cover analytic pressure and heat-energy bounds, recorded-stream
synchronization, perspective texture mapping, instance separation, supported
corners and upright orientation with unchanged semantic face identities.
Mixed GLBs containing a mesh plus supporting scan points retain their mesh quality
status, rather than being incorrectly reported as points-only previews.

Visibility queries use a bounded-memory, four-thread CPU triangle BVH when
Numba is installed, with the existing exact Trimesh implementation as fallback.
On the real 71,001-face scan, all four views reproduced the saved source-camera
selection with zero mismatches; a warm accelerated selection took 3.77 seconds.
`scripts/benchmark-visibility.py <model-id>` writes reproducible comparison evidence.
Compiled ray kernels are process-local; disk caches are disabled because test and
service import paths differ. Mesh acceleration structures are still cached in memory.

The latest 31-second, 478 × 850 WhatsApp room clip produced a partial 28-view
connected model from 63 selected views: 317,849 dense points and 49,982 mesh faces.
Two additional tracked regions retain 114,844 and 18,447 dense points separately;
their surfaces did not support meshing. The regions are **not aligned into one
complete room**. The main preview has four planar patches and two supported
junctions. Its 95.9% labeled-face coverage measures prediction coverage, not
accuracy; a laptop's projected surface can still be incorrectly labeled fabric.
No scale, complete floor plan, hidden materials or hazard-ready room is established.
The lab shows the coverage limitation and defaults to neutral geometry when object
artifacts are available. Private videos, masks, previews and trained weights stay
in ignored local runtime folders.

For rapid turns, Detailed extraction can be configured with
`SPATIALMIND_DETAILED_VIEW_SPACING_S` (0.25–5 seconds) and
`SPATIALMIND_DETAILED_FRAME_LIMIT` (24–120, default 42). The latest retry used
0.5 seconds and a limit of 72; denser sampling did not connect all room areas.
`scripts/reconstruct-regions.py <scan-id>` preserves other verified components
as separate neutral surfaces or point previews, rather than inventing an alignment.

For the supplied room video, a separate **editable room proxy** provides a usable
reference-scenario geometry when the recovered scan is too fragmented. A reviewed
`room-review.json` enables `POST /workflow/models/<id>/room-proxy`; this does not
automatically infer a layout for arbitrary videos. The proxy contains closed,
separately named walls with door/window openings, a floor, bed/frame/bedding,
cupboard, chair, shelf/mirror, towel, covered desk, fan, laptop, toiletries,
backpack, laundry basket and shoes. It uses neutral gray surfaces, preserves
semantic face/entity maps, and defaults to an interior cutaway. Hidden display
walls remain in simulation/export geometry.

The initial 3.2 × 3.6 × 2.75 m dimensions and relative placement are **reference
assumptions**, not measurements recovered from the video. The lab edits dimensions
and object offsets by creating new models; attached pillow/laptop positions follow
the bed, and off-room or floating floor-standing placements are rejected.
Surface appearance labels are explicitly assigned assumptions; hidden wall
composition and actual load paths remain unknown. Export includes the layout and
entity map. A matching assumed-scale calibration permits exploratory scenarios,
with fixed floor-contact assumptions. Proxy flood depth is referenced to floor
Y=0, rather than the underside of its floor slab. This is not a validated
structural, smoke or fluid simulator of the real room.

Enable `SPATIALMIND_AUTH_REQUIRED=1` after creating accounts, then visit `/sign-in`.
The `/projects` API manages projects and roles. Passwords are entered interactively
and stored as salted scrypt digests; session tokens are stored as hashes. The
default local-owner mode is for a trusted private PC installation.

### Validation evidence

Actual SegFormer inference on a copied real scan used four calibrated views and
71,001 faces: 26,303 faces (37.05%) received material labels; the remainder stayed
unknown. This measures coverage, **not classification accuracy**. No independent
room material ground truth or newly trained drywall accuracy is claimed.
The default model reports 0.5006 mean IoU on its own evaluation split; see
[model provenance](docs/implementation-phases.md#model-provenance).

A local check of the first five images in the public DMS-v2 validation shard,
using its original lossless masks and the 0.6 confidence threshold, obtained
0.4721 mean IoU over supported material classes, 77.26% pixel accuracy and
87.62% prediction coverage. Unsupported truth classes were excluded, and
low-confidence predictions counted as unknown. This small validation subset is
not a test of room reconstruction or drywall detection. The result and image/mask
identities are saved locally in `data/materials/public-validation/evaluation.json`.
Use `scripts/evaluate-public-materials.py` with `backend/requirements-evaluation.txt`
to reproduce it. Web-preview JPEG masks are explicitly rejected as ground truth.

Remaining research/deployment gates include native depth/IMU acquisition,
independently validated drywall training, structural topology
and loading, combustion/fluid solvers, engine import verification and distributed workers.

## Purpose

Many scanning tools stop after creating a model. SpatialMind is built to make a scan useful: inspect its geometry, see which objects were actually detected, review a schematic floor footprint, export files, create a report, and ask questions grounded in saved scan data.

The application does not present estimates as verified facts. Without a known-size reference, depth sensor, or LiDAR, dimensions remain **reconstruction units**, not metres. Floor-plan and summary dimensions visibly retain that reconstruction-unit label so they do not imply a real-world scale.

## What works now

| Feature | Use and purpose | Where it runs |
| --- | --- | --- |
| Phone camera capture | Records a room walk-through in a mobile browser. | Phone |
| Live capture pace cue | Samples the local camera preview while recording and prompts the user to move a little when nearly still or slow down when the scene changes abruptly. It is guidance only; COLMAP still validates the real camera path later. | Phone |
| Existing video upload | Streams a saved MP4, MOV, M4V, WebM, AVI, or MKV to the PC in 1 MB chunks, then uses the same reconstruction path (up to 500 MB). This avoids loading a whole phone video into backend memory. | Phone or PC |
| Quick Preview | Selects 18-28 sharp, spread-out views and uses lower-cost dense processing for a fast scan attempt. | PC |
| Single phone scan | The phone has one Start scan flow. Recording and saved-video uploads always request the detailed pipeline: 24-42 sharp views, extra bridge views at weak-overlap turns, guided matching and automatic neutral structure generation when capture coverage passes. | Phone + PC |
| Frame filtering | Selects sharp frames across the entire video, then adaptively adds up to four midpoint frames where adjacent selected views lack enough visual overlap. This helps preserve a continuous camera path through rapid turns without exhausting the 28/42-view performance budget. | PC |
| Frame clarification and registration audit | Before COLMAP, every selected frame receives local luminance contrast correction and gentle edge clarification for camera matching. The source is retained whenever it has more trackable features, so this step never creates or guesses image content. A paired untouched phone frame with the same pixels and dimensions is kept for dense depth and colour, preventing registration preparation from washing out the final model. Each completed scan records the source/clarified feature counts and whether COLMAP actually registered that frame. | PC |
| Weak-scan recovery | A Detailed scan below 70% camera registration receives one bounded all-pairs matching and remapping retry. It can reconnect a room loop or corner revisit, but it never invents unseen geometry. | PC |
| Static-capture check | Stops a mostly fixed camera recording before COLMAP starts. A door, bed, or wall held from one position has no parallax, so no trustworthy 3D model is presented. | PC |
| Camera-baseline check | Rejects a rotate-in-place 360-degree pan after COLMAP tracks the cameras. Image rotation alone is not enough to triangulate room depth. | PC |
| Real 3D reconstruction | Uses camera tracking and multi-view dense geometry. Detailed scans retain points supported by at least two calibrated depth maps (Quick uses four), then remove isolated floaters. The more inclusive Detailed setting preserves surfaces a short room walk observes only twice; it does not estimate or invent unseen room geometry. After Poisson meshing, SpatialMind removes surface patches that are not supported by nearby observed depth points, reducing false bridges across object gaps or occlusions. When meshing succeeds, the browser asset includes that observed surface plus its supporting dense points. A valid but unmeshable result remains an explicitly labelled colored point cloud. | PC |
| 3D exports | Saves GLB and PLY assets; successful surface scans also provide mesh PLY and OBJ. | PC |
| Desktop 3D viewer | Opens the saved GLB with orbit, zoom, perspective/front/top views, reset, and mesh wireframe. When a scan contains both a surface mesh and supporting dense points, it shows the clean surface first and provides an **Observed detail** toggle for the real points, preventing dense observations from visually obscuring room structure. Imported photogrammetry meshes are rendered double-sided with their saved vertex colours; this affects only browser presentation, never the saved geometry. Point clouds are clearly labelled and do not pretend to be surfaces. | PC browser |
| Observed coverage estimate | For any sufficiently tracked scan, the desktop viewer can optionally draw a conservative bounding box around observed COLMAP points. It is clearly labelled as an estimate, not walls or verified dimensions. | PC browser |
| Scan library | Keeps completed scan folders on the PC and lets the user reopen them. | PC browser |
| Local object detection | Runs YOLO on selected scan frames. Objects appear only when they are actually detected. | PC |
| Schematic floor plan | Shows a room footprint. It intentionally does not claim furniture positions until object localisation is available. | Phone and PC |
| PDF report | Creates a downloadable summary of the scan, measurements, detected objects, and limitations. | PC |
| Local spatial assistant | Uses Qwen2.5 3B through Ollama, with saved scene facts as context and no OpenAI API key. | PC |
| Mobile companion view | Keeps the phone light by showing status, reports, floor plan, facts, and chat while the full GLB stays on the PC. | Phone |
| Warm interface | Uses a calm cocoa, sand, rose, and lavender visual system rather than a harsh black/neon scan dashboard. | Phone and PC |

## Reconstruction honesty

SpatialMind has four distinct result states:

- **Surface mesh**: the reconstruction produced connected surface geometry. It can be viewed in wireframe and exported as OBJ/mesh PLY.
- **Point cloud**: the scan produced real colored 3D points but not a trustworthy closed surface. It is useful for checking captured coverage, but not a finished room shell.
- **Sparse point-cloud preview**: camera tracking found at least 12 observed points but dense depth could not produce a fuller result. SpatialMind saves real observed points rather than discarding them or inventing surfaces. Previews with 100 or more points can be opened to inspect coverage; they are explicitly low quality and must not be used for measurements or floor-layout conclusions.
- **Needs rescan**: the scan lacks enough overlap, texture, sharpness, or geometry. SpatialMind preserves the files and explains the problem instead of fabricating a room.

Some GLB readers represent exported points as geometry with zero faces rather than a dedicated point-cloud type. SpatialMind detects both forms so a saved sparse preview is labelled honestly in the library instead of being mistaken for a broken mesh.

If meshing cannot produce a valid surface, SpatialMind discards that failed mesh attempt and exports only the verified point cloud. When Poisson produces a mesh, a support pass removes faces that stray beyond a radius derived from the scan's own dense-point spacing. It never fills an unseen area or offers an invalid mesh as a downloadable room model.

COLMAP can form more than one disconnected camera-tracking component from a room video. SpatialMind records each component's registered-view and sparse-point counts in `reconstruction.json`, then carries the component with the most registered views forward into dense reconstruction (using sparse-point count only to break a tie). It never assumes folder `0` is the best room model, and it never fills unobserved walls or furniture with guessed geometry.

Detailed scans first prepare each selected view for feature tracking using local CLAHE luminance contrast and a gentle unsharp mask. The prepared image is retained only when its ORB trackability score is at least as high as the original; it does not deblur motion blur, create missing room detail, or change geometry. The matching copy and its untouched source copy have the same filename and dimensions: COLMAP uses the clarified copy for feature matching, then the untouched colour source for undistortion, dense depth, and vertex colour. After COLMAP, `frame-registration.json` records exactly which prepared frame files registered. Detailed matching then uses a fast guided sequential matcher. If fewer than 70% of selected views register, SpatialMind adds the remaining non-temporal image pairs and runs the mapper once more, retaining the retry only when it registers more cameras. This recovery pass can reconnect a true room loop that briefly changes direction or revisits an early doorway. It cannot recover a blank, blurred, or never-observed surface, and it is deliberately skipped for a healthy first pass so normal scans stay fast.

Every reconstruction also records **capture evidence**: selected frames, registered camera views, registration ratio, sparse-point count, and disconnected components. SpatialMind only generates room analysis, a floor plan, report, and grounded chat when there are at least 16 registered views, 70% registered coverage, and 1,000 sparse points. A partial point cloud remains viewable, but it cannot be promoted into room facts merely because it has many dense points.

Before COLMAP runs, SpatialMind also checks whether the selected video views contain real camera movement. A mostly fixed recording is stopped with a clear capture message rather than spending several minutes creating a misleading dot cloud. After COLMAP tracks the cameras, a second scale-independent baseline check catches a 360-degree pan taken from one spot. Recording for longer or turning in place does not add the parallax needed for 3D geometry.

Older saved artifacts created before this check are kept locally, but scans with fewer than four registered camera views are labelled **Needs rescan** in the PC library and open rescan guidance instead of the 3D viewer.

For a scan with at least 12 registered views and 1,000 sparse points, the desktop viewer may offer an optional **observed coverage estimate**. It uses robust 2nd-98th percentile bounds of real COLMAP points and is deliberately separate from the model. It does not guess wall positions, does not create a mesh, has no real-world scale, and is never used for analysis, measurements, or reports.

For accepted walk-throughs, SpatialMind also derives a relative Y-up coordinate frame from the camera path before packaging the point cloud. This makes the desktop grid horizontal with the observed camera motion and places the lower observed point percentile on that grid. The grid is a viewing aid, not a measured floor plan or a metre scale. Detailed fusion retains depth points seen in at least two calibrated views, while Quick retains four; dense point clouds are additionally filtered only for isolated depth-map floaters. No points are added and no missing wall is guessed.

The latest detailed validation used 38 selected views from the supplied moving phone capture, tracked 35 camera views (92%), and produced 366,539 filtered dense reconstruction points plus a 38,917-vertex, 71,001-face surface mesh. It passed the coverage gate and received the relative camera-path grid frame. The inclusive two-view Detailed fusion recovered substantially more observed detail than the older three-view setting; the Quick path stays stricter to limit noise. This full quality rebuild took about 12 minutes on the local PC, so Detailed scan is quality-first rather than a fixed-duration guarantee and currently exceeds the five-minute target for this scan. Final quality still depends on real camera movement, coverage, light, texture, and GPU workload. A close-up, blurry, low-overlap, fixed, or rotate-in-place video can correctly fail even if it is long.

## Architecture

```text
Phone browser
  -> records or selects a video
  -> reaches the PC frontend through a development HTTPS tunnel

PC: Next.js frontend
  -> forwards browser requests to the private FastAPI service
  -> provides phone capture UI, desktop library, and Three.js viewer

PC: FastAPI backend
  -> stores source video and reconstruction assets
  -> extracts and filters frames
  -> inserts bounded bridge views at low-overlap turns
  -> rejects mostly fixed recordings before reconstruction
  -> runs COLMAP, with one bounded detailed-scan recovery retry when registration is weak
  -> validates camera baseline and aligns accepted geometry to a relative horizontal frame
  -> runs local YOLO detection
  -> creates scene facts, floor plan, and PDF report
  -> asks the local Ollama model from saved scene facts

PC storage: backend/uploads/<scan-id>.<video-extension>
  -> original captured video

PC working data: backend/runs/<scan-id>/images/
  -> selected clarified frames, frame-preparation.json, and reconstruction intermediates

PC working data: backend/runs/<scan-id>/source-images/
  -> untouched paired phone frames used for dense depth and model colour

PC completed scan: backend/models/<scan-id>/
  -> point-cloud.ply
  -> mesh.ply and mesh.obj when a real surface mesh exists
  -> model.glb
  -> reconstruction.json (model type, selected COLMAP component, capture evidence, and an optional coverage estimate)
  -> frame-registration.json (per-frame preparation facts and final COLMAP registration results)
  -> analysis.json, floor-plan.svg, and spatialmind-report.pdf only when capture evidence supports room analysis
```

The phone does not load the full GLB, point cloud, mesh, or original video. It receives the lightweight companion data and can request the generated floor plan or report when the user chooses to view them.

## See a reconstruction on the PC

Open the app on the processing computer:

```text
http://localhost:3000/library
```

Select a completed scan and choose **Open 3D viewer**. Surface meshes offer orbit, zoom, front/top/perspective presets, and wireframe. The mesh view hides supporting dense points by default so the reconstructed structure is readable; use **Observed detail** to inspect the real points behind it. A point cloud is still real reconstruction output, but it is not a closed surface, so wireframe is deliberately unavailable.

When a scan has sufficient tracking evidence, the desktop viewer can offer a collapsed **Coverage estimate** toggle. The amber box is fitted around observed point-cloud extent only. It is not a room shell or a metre measurement. If the camera path supports it, the grid is aligned to the relative camera-motion plane; it is still not a metre scale.

The phone result view is intentionally lightweight. It contains the scan status plus floor plan, report, detected objects, and local assistant only when the capture evidence supports them. Use the PC library to see the full 3D model. A nearly still recording is instead shown as a rescan prompt; it is not treated as a 3D room.

## Run SpatialMind locally

### Easiest local start

From the project root, this starts any missing local services without touching saved scans:

```powershell
cd D:\SpatialMind
powershell -ExecutionPolicy Bypass -File .\scripts\start-local.ps1
```

The launcher handles Windows paths such as `C:\Program Files\nodejs\npm.cmd`, builds the frontend when needed, and serves the verified production frontend rather than a changing development asset. This keeps phone tunnel CSS and JavaScript URLs stable. The same command starts both the API and frontend without manually opening extra terminals.

It starts Ollama with models in `D:\SpatialMind\models`, FastAPI on port 8000, and Next.js on port 3000. It prints the PC application and library URLs. If a service is already listening, the script leaves it alone.

### Separate terminal tabs

Use these only when you want to start services manually.

1. Local AI (only when Ollama is not already running):

```powershell
$env:OLLAMA_MODELS = "D:\SpatialMind\models"
& "D:\SpatialMind\Ollama\ollama.exe" serve
```

2. Backend:

```powershell
cd D:\SpatialMind\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

3. Frontend development server (use this only while actively editing the frontend):

```powershell
cd D:\SpatialMind\frontend
npm.cmd run dev
```

For the stable local server used by the launcher, first run `npm.cmd run build` after frontend edits, then run `npm.cmd run start`.

### Automatic neutral structure and scenarios

Eligible new video surface reconstructions now run an additional automatic
structure stage by default (`SPATIALMIND_AUTO_STRUCTURE=1`). It fits a robust
floor and dominant wall directions, aligns a single-room enclosure, projects
YOLO instance masks through the tracked cameras, and fuses agreeing observations
on both the surface mesh and denser stereo points. Separate furniture assemblies
are completed with neutral class templates. Compact unclassified interior
clusters without a usable category estimate become fixed reference obstacles;
usable estimates receive the scenario assumptions described below. Agreed upholstery predictions refine
seating bounds; conflicting obstacle completions are rejected, and known object
bounds are carved out of remaining obstacles to avoid initial interpenetration.
These cavities are geometry assumptions, not recovered cabinet construction.
No hostel-room coordinates or saved
furniture arrangement are reused for new captures.

The resulting child model has separate closed panels, named objects, material
metadata, calibration provenance and explicit physical priors, so the existing
fire, earthquake and flood scenario controls can run. The desktop opens this
structural version automatically; a child is published only after generation
finishes. **Original observed scan** preserves access to
the raw reconstruction. Older eligible scans have **Generate structure for
scenarios** in the hazard lab, backed by
`POST /workflow/models/{id}/auto-structure`. Regeneration creates a new version.

The **Rebuild as new version** action runs the same reusable
`automatic-structure-v4` pipeline. Its refinement pass removes isolated points,
fits a horizontal object orientation when the observed footprint supports it,
and retains the prior footprint when coverage or boundary clearance is weak.
A separate detector pass at a 0.25 score threshold retains weaker evidence in a
private versioned artifact; it does not overwrite the strong observed-object
manifest. In v4, weaker detections score already fitted unclassified shapes;
they do not create an additional set of overlapping detector boxes.

Object identities are shown as **Supported detection**, **Tentative estimate**
or **Unclassified**, with alternative categories, evidence scores and reasons.
Scores combine detector agreement with explicit shape/context rules; they are
not calibrated probabilities or a newly trained recognition model. Unclassified
seating geometry can receive a broad seating estimate, and a cabinet-like panel can retain
both storage and panel alternatives. Usable tentative categories now receive
**scenario-only behaviour assumptions** at simulation time, including for saved
scans: reference mass, free movement, displacement and heat capacity. For example,
estimated suitcases/backpacks have temporary trapped air and water uptake; books
have a paper/waterlogging reference. Objects with no usable estimate remain fixed
reference obstacles. Existing detected and confirmed furniture retains its physics.
The estimate does not rewrite the saved identity, geometry or observed materials.

`estimated-behavior-v1` uses only the selected tentative category, never a competing
alternative or an object-name suffix. It assigns an explicit material fallback to
unknown parts of some estimates (paper for books, plastic for suitcases, fabric for
bags/upholstery, wood for table/storage estimates). This fallback is a disclosed
scenario assumption, not a new CV observation. Known materials always win: a metal
part does not burn because its object resembles a book or cabinet. Mixed electronics
have no guessed fuel. The inspector separates the observed material from this
assumption, and estimated-object details disclose mass and free-mount assumptions.
Shaking/current can move these bodies, flood displacement and wetting control lift
or sinking, and material fire can char/burn or soften the corresponding parts.
Breakage can release existing assembly parts only; it does not invent internal
fractures for a single partial surface. Hidden mounts, contents and actual mass
remain unknown. Existing scenario results are preserved; run a new scenario to use
the updated assumptions. New scans use this same program path automatically.
The default display remains neutral gray. The extra weak pass processes up to
24 tracked views plus up to 16 supplementary frames on first use; supplementary
image-only detections cannot create positioned objects. Its cache is reused while the source geometry
and detector weights match. Failed extra inference falls back to the existing
observations and displays a notice.
Estimated storage leaves an aperture through its depth at an observed display,
so a completed front panel cannot hide the detected TV. This is a visibility
constraint on the reference geometry, not recovered internal cabinetry.

The `object-refinement-v3` pass protects established detector identities and
explicitly confirmed object records. Rebuilding, including from an older browser
tab, carries these from the latest published automatic version of the same scan.
Estimates cannot change their identity, material, bounds/orientation, parts, stable
object key or reference physics. Competing weak volumes are rejected, and estimated
panels are cut around existing objects. The saved coordinate frame is retained;
a changed source mesh or calibration stops the rebuild for placement review.
Supported means agreement under the detector checks, not verified ground truth.
There is currently no separate human-confirmation editor.

The v3 geometry fitter tracks **individual image-mask instances** through
calibrated dense points. Two beds visible separately in one view cannot be
merged into one class-wide cluster; repeated co-visible masks also reject points
assigned to the other bed. Horizontal surface and side-plane observations fit
each footprint separately. Partial fabric predictions cannot shrink a full bed
into an upholstery strip. Observed object extents can expand the inferred room
envelope instead of being silently clipped by texture-biased bounds.

The structural panel keeps **Show all walls / Cutaway interior** and
**Original observed scan**, followed by **Rebuild as new version**. Geometry
refinement, evidence-based repair and estimation are automatic stages of that
rebuild, rather than separate user actions. The rebuild calls
`POST /workflow/models/{id}/auto-structure` with `{"repair_geometry":true}`.
It creates a separate child version and can replace an established object's shape only
with a valid new multi-view fit. Its class, stable key, material and reference
physics remain preserved. API clients that omit `repair_geometry` still lock
previously established geometry.
This is geometry fitting, not a new semantic estimate for an already labelled
object. All generation and repair paths use the reusable algorithm, without
room-specific dimensions or furniture coordinates.

The v4 **geometry-first completion** stage (`outline-structure-v1`) converts
remaining dense observations into defined structures before estimating labels.
It balances occupied 35 mm voxels, removes isolated points and protected object
volumes, fits horizontal/upright planes, splits disconnected outlines, merges
repeated near-coplanar observations, and joins supported surface junctions.
Touching low furniture can be separated at distinct horizontal surface heights.
Each retained shape becomes oriented solid panels, a bounded compact solid, or
a hollow enclosure when a broad upright outline and observed depth support one.
Horizontal surfaces can receive estimated floor supports. Enclosures preserve
internal space instead of becoming one filled furniture bounding box.

Only after fitting does the semantic pass use shape proportions, surface/back
relationships and available multi-view detector evidence to estimate a category.
Small elevated solids next to a room boundary can receive a broad fixture
estimate; these use an assumed nearest-wall attachment that releases on modeled
support loss, rather than free container movement. This is not detected fastening.
Established objects keep their saved geometry, identity, materials and physics.
The 35 mm panel thickness, 45 mm support width, enclosure closure and missing
supports are completion assumptions, not measured construction. Sparse isolated
observations may be omitted; this does not recover every real object, opening,
mirror or concealed layer. Unknown materials stay unknown; category-based fire
assumptions remain separate from observed material labels.

New structural artifacts contain **regularized solids only**, without raw scan
triangles or a point-cloud overlay. **Original observed scan** opens the preserved
capture separately. Saved v3 versions may still contain their old observed-detail
layer; **Rebuild as new version** creates a new
v4 child without editing the old geometry. This same path runs for future scans;
there are no room-specific coordinates or manually assigned furniture placements.

The lab and object-simulation API check labelled bed footprints before enabling
object scenarios. Thin or implausible fragments show **Geometry needs repair**
and receive HTTP 409 from the object solver. Passing this check only validates
the stated geometric conditions; it does not establish complete room recovery,
real-world scale, structural safety, or physical prediction accuracy.

Object detection and estimation are separate records throughout the automatic
pipeline. Each strong detector observation keeps its original class, confidence,
views and source instance in `detected_identity`; room entities expose `detection`
and an independent optional `estimation`. **Estimation runs only on unlabelled
or unclassified objects.** Established detector labels and explicit confirmations
are skipped, including their geometry and physics, and receive no alternative
interpretations. A previously detected bed or couch keeps its original identity.
The lab lists **Confirmed & detected objects**, **Estimated objects**, and
**Unclassified objects** in separate groups. Detector observations remain distinct
from human confirmation. The same naming is used by material hover labels and scenario
playback. Existing scans receive this presentation when read, without editing
their saved geometry or metadata; future generated versions persist the fields.

New estimates require repeated point-level evidence, plausible room bounds and
sufficient category support. Weak scores and close competing identities are left
unclassified or given a broad family label, with alternatives retained. Shape
alone cannot confirm identity or infer a material. These conservative checks can
omit a real object when observations overlap or are incomplete; they do not
guarantee correct recognition.

This requires the local `yolo11s-seg.pt` checkpoint and the object/material
runtime dependencies described above. The cached material model labels visible
surfaces independently of display colour. If material inference is unavailable,
geometry generation continues with unknown labels and records the error. Missing
object weights or an implausible fit leave the observed model available and show
the structure-stage error. The extra CV stage adds processing time, especially
on CPU; it shares the existing single-worker queue.

This is a **single-room, wall-aligned abstraction**, not complete building
recovery. Missing wall extents are completed; doors, windows, adjoining rooms and
concealed structure are not automatically resolved. Furniture classes can be
wrong and their templates do not recover exact construction. A floor-contact
completion requires multiple tracked views and a camera baseline. Without an
existing calibration the scale assumes a camera height of 1.55 m; it is not a
measured real-world scale. Mass, mounting, stiffness and displaced volume remain
explicit reference priors. Unknown objects without a usable material assumption receive no fuel. Unclassified wall
surfaces retain unknown labels, while cracking/collapse uses a disclosed
plaster-like brittle-panel reference rather than claiming a detected substrate.

### Connect a phone

For direct browser recording, use a phone-trusted HTTPS connection. A temporary
capture-only relay is available without exposing the desktop library:

```powershell
.\backend\.venv\Scripts\python.exe -m backend.app.phone_gateway --upstream http://127.0.0.1:3000 --port 3002
```

It binds loopback and writes a random token and expiry to the ignored
`data/phone/capture-connection.json`. It accepts only the scan page/assets,
three video-upload attempts, reconstruction requests and progress for uploads
created through that connection. Existing scans, library, exports and lab APIs
remain blocked. Its secure cookie and link expire after one hour. The phone's
completion page directs the user to inspect the result on the PC.
The phone page has one scan option, with a 35-second recording minimum and a
60-second target. The capture relay also forces detailed reconstruction for older
cached phone pages that still request Quick mode. Quick reconstruction remains a
legacy API option; it is not a phone choice. Detailed processing still requires
enough tracked cameras and observed geometry before CV-based structure generation;
an insufficient capture stays an explicitly labelled preview rather than being
presented as a completed structural model.
The relay uses the declared `httpx` dependency. When explicitly approved, a
Cloudflare HTTPS tunnel can target this loopback relay on port 3002. The private
phone URL is the tunnel hostname plus `/scan?key=<token>`; keep it private.
Video passes through Cloudflare in transit, while saved scans remain on the PC.
Stop the relay and tunnel when capture is finished. Do not tunnel the unrestricted
desktop app when sign-in is disabled. This relay does not enable phone LiDAR/IMU.

Leave the backend and desktop frontend private. After approving video transit
through Cloudflare, tunnel the capture relay only:

```powershell
cloudflared tunnel --protocol http2 --url http://127.0.0.1:3002 --no-autoupdate
```

Append `/scan?key=<token>` to the generated `https://...trycloudflare.com`
hostname, using the token from `data/phone/capture-connection.json`, and open
that private link on the phone. A quick tunnel URL changes each time Cloudflare
Tunnel restarts. Anyone with this link can use its remaining capture attempts
until expiry; do not share it publicly.

The phone only calls the frontend's same-origin `/api` routes; those routes forward to the private API on the PC. `frontend/.env.local` therefore uses `SPATIALMIND_API_URL=http://127.0.0.1:8000`. Do not put a temporary `trycloudflare.com` address in `NEXT_PUBLIC_API_URL`: it is not needed and becomes stale whenever the tunnel restarts. The HTTPS tunnel is important for phone camera permission; a phone browser will not normally allow camera capture from a plain `http://` local-network address.

### If Next.js looks unstyled or shows a bootstrap error

Stop the SpatialMind frontend terminal, then run:

```powershell
cd D:\SpatialMind\frontend
Remove-Item -Recurse -Force .next
npm.cmd run dev
```

Reload the same phone tunnel URL after the frontend says it is ready. This clears generated Next.js files only; it does not delete source files or scans.

### Publishing the source safely

The repository's `.gitignore` intentionally excludes local environment files, uploaded room videos, completed scans, generated reports, local databases, downloaded model weights, Python/Node dependencies, and COLMAP binaries. This keeps private capture data and machine-specific secrets out of version control. A fresh clone uses the setup instructions above to install dependencies and create its own local runtime data.

## Local AI and data safety

SpatialMind uses **Qwen2.5 3B** with Ollama:

```text
D:\SpatialMind\Ollama
D:\SpatialMind\models
```

It costs nothing to use locally and keeps chat context on the PC. The assistant receives saved scene facts rather than an invented room description. A response guard keeps uncalibrated measurements in reconstruction units, so the local model cannot silently convert them into metres.

## Verification

Run the frontend production build after frontend changes:

```powershell
cd D:\SpatialMind\frontend
npm.cmd run build
```

The frontend currently uses Next.js 15.5.19 with React 18.2. The 3D viewer uses Three.js directly rather than a React renderer bridge, avoiding a browser-runtime compatibility issue and removing 66 unused transitive packages. The final dependency audit has no high or critical production advisories. It still reports a moderate advisory in the PostCSS copy bundled inside Next.js; npm reports no compatible automatic fix for it. Keep Next.js patched, and do not use untrusted CSS as application input.

With the backend and frontend running, perform the integrated smoke test:

```powershell
cd D:\SpatialMind
.\backend\.venv\Scripts\python.exe tests\smoke_test.py --frontend --model audit-current-full --include-chat
```

The smoke test checks health, library/model metadata, the saved GLB, scene facts, object list, SVG floor plan, PDF report, frontend proxy routes, and a local AI response. It also rejects metric-unit output for an uncalibrated scan.

## How the technology is used

| Software or method | Why it is used |
| --- | --- |
| React 18.2, Next.js 15.5.19, TypeScript | A maintainable responsive UI for desktop and phone browsers. React 18.2 and its matching type packages keep the UI under strict TypeScript checks. |
| Tailwind CSS | Consistent layout and the calm glass-card visual design. |
| FastAPI and Python | Typed upload, job, model, report, and chat APIs. |
| OpenCV | Video decoding, WebM timestamp probing, sharp-frame selection, local contrast clarification, feature-readiness comparison, and capture checks. |
| COLMAP | Camera tracking, sparse geometry, dense depth, and surface reconstruction. |
| NVIDIA CUDA | Accelerates feature matching and dense reconstruction on the RTX 2050. |
| Three.js, GLTFLoader, and OrbitControls | Renders the saved GLB directly in the desktop browser with orbit, zoom, pan, viewpoint, wireframe, and an optional clearly labelled coverage-estimate overlay. It avoids a React renderer bridge, making the viewer smaller and more stable. |
| trimesh and NumPy | Validate and export point clouds and meshes, convert GLB assets, and fit the optional robust observed-point coverage envelope. |
| YOLO11n through Ultralytics | Local object detection from scan imagery. Its cache is kept under `backend/.ultralytics/`. |
| Ollama and Qwen2.5 3B | Free local spatial assistant with no cloud API key required. |
| ReportLab | Generates PDF room reports. |
| Cloudflare Tunnel | Gives a phone HTTPS access to the local frontend during development. |
| Blender (optional) | Can be used for visual inspection or post-processing of a surface mesh. |

## Capture guidance

1. Choose **Quick Preview** for the fastest 18-28-view attempt, or **Detailed** for the 24-42-view attempt.
2. Record one slow loop of the whole room, aiming for 60 seconds. Phone capture uses a single detailed pipeline.
3. Start from a doorway or corner, then keep moving steadily.
4. Keep walls, corners, doors, windows, and textured furniture in view.
5. Preserve around 50 percent overlap from one viewpoint to the next.
6. Avoid filming one small object, blank walls, dark areas, reflections, abrupt turns, and motion blur.
7. Do not stay in one spot. Even a long, sharp video of one door or part of a bed cannot be reconstructed into room depth.
8. Do not simply turn 360 degrees in place. Walk a small loop or step between viewpoints so the same door, wall, and furniture are seen from different positions.

Long recordings do not automatically improve results. Overlapping views of textured room features are what let camera tracking and 3D geometry work.

## Current limits

- A normal phone video has no absolute scale by itself. Add a known-size marker, phone depth sensor, or LiDAR before treating measurements as real-world metres.
- Quick Preview is optimized for speed, not a guarantee. Weak footage may correctly fail sparse camera tracking.
- A mostly stationary recording is rejected before COLMAP. It needs physical camera movement plus overlapping room views; duration alone does not create 3D information.
- A rotate-in-place 360-degree pan can pass the image-motion check but still has no useful camera baseline. SpatialMind rejects it after camera tracking rather than presenting a collapsed dot cloud as a room.
- Detailed mode uses guided sequential matching over a bounded 12-view temporal window, plus bounded bridge-frame selection, to stay practical on the local 4 GB RTX 2050. Only a weak first pass can trigger one all-pairs recovery retry, so those difficult scans may take longer than a normal Detailed scan. It cannot guarantee one exact completion time for every room.
- A real point cloud is not a watertight room mesh. The optional observed coverage estimate is a visual aid only, not an inferred room shell or a verified measurement.
- The app withholds floor plans, reports, object-based room conclusions, and grounded chat when camera-registration evidence is weak, even if a GLB exists. That prevents a disconnected hallway or close-up from being described as a complete room.
- The current floor plan is a footprint schematic. Furniture locations are not yet mapped into it.
- YOLO only reports classes it recognizes at sufficient confidence. It can miss objects, especially in dim or occluded footage.
- Older saved artifacts without current capture-evidence metadata are explicitly view-only in the library. They remain available for inspection or export, but cannot unlock scene facts, plans, reports, or chat.
- Microsoft Store Blender may block unattended headless usage. A portable or standard Blender installation is safer if automated post-processing is required.

## Product direction

SpatialMind is intended to grow into a **private spatial intelligence platform**, not merely a 3D viewer. These are planned directions, not current claims:

- calibrated measurements using a reference marker, phone depth, or LiDAR;
- incremental reconstruction that shows a coarse model before refinement finishes;
- object localization and object-aware floor plans;
- export workflows for Blender, Unity, Unreal, and game-development pipelines;
- account-backed projects, named scans, history, sharing controls, quotas, encrypted backups, and LAN/private-PC modes.

## Project structure

```text
SpatialMind/
  frontend/         Next.js UI, phone capture, desktop viewer, API proxy
  backend/          FastAPI, reconstruction, local AI, detection, reports
  ai/               Local AI guidance
  reconstruction/   Reconstruction notes and tooling
  vision/           Vision notes and tooling
  database/         Reserved persistent-data layer
  docs/             Product and engineering documentation
  scripts/          Local startup helper
  tests/            Automated smoke test
  tools/            COLMAP distributions and supporting tools
```

## How Codex & GPT-5.6 were used

This project was developed using Codex powered by GPT-5.6 Terra as an AI software engineering partner throughout the entire development process. Rather than using AI only for code generation, I relied on Codex to accelerate the full software development lifecycle—from planning and architecture to implementation, debugging, testing, and refinement.

GPT-5.6 Terra was used within Codex to break down the project into manageable development tasks, generate project scaffolding, implement core modules, integrate different components, and rapidly prototype new features. It also helped troubleshoot runtime errors, suggest optimizations, refactor code for maintainability, and identify edge cases that improved the robustness of the application.

Beyond implementation, Codex assisted with architectural decisions, evaluating different approaches for real-time 3D reconstruction, reviewing code quality, generating documentation, and creating a structured development workflow. By iterating with GPT-5.6 Terra inside Codex, I was able to experiment with multiple implementation strategies, compare trade-offs, and converge on a cleaner, more scalable solution.

The final application is the result of an AI-assisted engineering workflow where Codex, powered by GPT-5.6 Terra, accelerated development while I directed the product vision, validated design decisions, integrated components, tested functionality, and iteratively refined the system into a complete working solution.

## Documentation rule

Whenever a feature, dependency, command, architecture choice, limitation, or user-visible behavior changes, update this README in the same change. Keep the present capabilities and limits factual; do not describe future work as complete.

## Computer vision submission materials

The CV assessment PowerPoint is `output/presentations/SpatialMind_CV_Assessment.pptx`.
Its 30 editable slides cover the required academic sections, six related works,
actual input/output and disaster screenshots, team contributions, four supplied
certificates, and the video/repository links. `scripts/build-cv-presentation.mjs`
builds it using the bundled Artifact Tool runtime. Evaluation slides derive pixel
accuracy and macro precision, recall, F1 and IoU from the saved five-image public
validation confusion matrix. An always-plaster reference uses the majority class
of that same subset; it is a descriptive baseline, not a separately trained model.
These results do not measure room reconstruction or object recognition accuracy.

The four individual skill-based evaluation reports are in
`output/pdf/skill-based-reports/`, with a four-PDF bundle at
`output/SpatialMind_Individual_Skill_Reports.zip`. They use the supplied
institutional PDF as the base, retaining its front-matter logos, typography,
placement and assessment table. The cover lists all four team members; its course
lines move down to accommodate the names. The blank page before the certificate
is removed, and the certificate heading is centred. Chapters I-VII each start on a
separate page using the template's chapter-start position and 14-point Times New
Roman bold headings. Body text is 12-point Times New Roman with 18-point leading.
The faculty-revised reports have 24 pages, with updated contents and consecutive
page numbers from the abstract onward. The printed
course is 24AI2002 Foundations of Computer Vision, as in the template itself.
Each report retains its individual certificate/signature and lists all four
members in the team fields. The faculty revision removes the former team-role
and individual-contribution sections. Joshua's confirmed registration number
is URK24CS5059. `scripts/build-individual-skill-reports.py` creates the original
template-based reports; `scripts/revise-skill-reports.py` revises their body and
contents using PDFium, pypdf and ReportLab without changing the source template.
The revision follows the supplied seven-chapter outline, including explicit
objectives, Functional and Non-Functional Requirements, and the supplied proposed
architecture image alongside a readable implemented-pipeline block diagram.
The diagram is labelled as a proposal; implementation limits remain explicit.
Each report contains its owner's supplied course certificate and signature.
Signatures use the images explicitly supplied for Joel, Ryann, Karthick and
Joshua, replacing the earlier incorrect signature source for Ryann. No extra
printed name/registration line is added below the signature. Appendix C now
contains the GitHub link and Appendix D contains the video link, as requested
in the revised outline. The assessment date
is 27 October 2026, as supplied by the user; teacher signatures and marks remain
blank. Appendix D includes the user-supplied
clickable demonstration link, `https://youtu.be/jq_Uv_gbA5M`, in all four reports.
The current four-report bundle is also available as
`output/SpatialMind_Individual_Skill_Reports_Faculty_Revised.zip`.

The Classroom upload files in `output/cv-submission/` are
`SpatialMind_CV_Report.pdf` (ten pages of achieved-output screenshots, all three
pseudocode algorithms and implementation notes) and the separate 5:55
`SpatialMind_CV_Explanation.mp4`. Attach both files to the same assignment.
`output/SpatialMind_CV_Submission.zip` contains those same two files for local
transfer; upload the individual PDF and MP4 for direct preview in Classroom.
The earlier all-in-one PDF is preserved under `output/cv-authoring/` and
`output/pdf/` for offline readers, but embedded PDF videos are not the Classroom
delivery format: the uploaded preview did not expose the video attachment.
The video explains the computer vision pipeline and shows
SpatialMind fire, earthquake and flood playback on the automatically defined
structure. Raw scan model views and Gazebo are excluded. Original scan artifacts
remain stored as internal evidence and are not deleted by presentation packaging.

Internal plans, narration, source captures and the original composition are kept
outside the submission folder, in `output/cv-authoring/` and
`tmp/cv-simulations/`. The prior three separate deliverables are preserved in
`output/cv-authoring/delivered-components/`. `scripts/build-cv-submission.py` builds the original CV
section into the authoring folder; `scripts/revise-cv-submission.py` appends actual
recorded disaster outputs and writes the component document and pseudocode.
`scripts/merge-cv-submission.py build_classroom` creates the combined written
report with instructions for the separate video; `deliver_classroom` packages
the PDF and byte-for-byte verified MP4. Its older `build` and `deliver` stages
produce the offline PDF with an embedded attachment, not the Classroom version.
These are presentation tools, not reconstruction steps.
The original section uses Hyperframes 0.8.196, GSAP 3.14.2 and FFmpeg; disaster
captures are edited with FFmpeg. Brag storyboard guidance was adapted, but its
complete workflow was not run. Local Kokoro narration is synthetic. These are
optional authoring dependencies, not requirements for running SpatialMind.

The disaster examples use saved reference scenarios: a 180 s floor-exposure fire,
a 12 s earthquake preset, and two 30 s flood cases. Playback is retimed for the
narration; sampled states are saved solver outputs, not manually posed objects.
Observed labels remain distinct from scenario material assumptions. Dimensions,
masses, connections and hazard inputs are not measured or validated; these
illustrative rigid-body responses are not CFD, a disaster forecast or structural
safety analysis. A magnitude preset alone cannot determine local shaking.
Detector predictions are not human confirmations, heuristic scores are not
calibrated probabilities, and reference dimensions are not measured room dimensions.

The texture/export integration check allows up to 120 seconds for its first cold
geometry-accelerator compilation on this PC; that wait is not reconstruction time
or a performance guarantee. Completion and exported artifact checks still apply.

## Full Intelligent Robotics submission

The IR submission covers SpatialMind **and** Gazebo: perception and defined room
geometry, material-aware earthquake/fire/flood reference scenarios, robot route
planning, feedback control, package pickup and delivery. Its two upload files
are in `output/ir-submission/`:

- `SpatialMind_IR_Report.pdf`: a 20-page combined report in the CV submission
  format, with a contents page, twelve output-screenshot pages, seven pseudocode
  algorithms, continuous page numbers and navigation bookmarks. Route diagrams
  and saved audit summaries are explicitly labelled.
- `SpatialMind_IR_Explanation.mp4`: the existing CV explanation followed by a
  narrated Gazebo section, subtitles and chapter markers.

`output/SpatialMind_IR_Submission.zip` packages the report and video, covering all
three required components (pseudocode, screenshots and explanation). These are
local submission files; creating them does not upload them to a course portal.
The original CV MP4 and its submission folder are preserved. Verification compares
the original video packets against the opening section of the extended film.

`scripts/capture-ir-gazebo.py` runs under Ubuntu/WSL and captures the real Gazebo
viewport through its screenshot service, approximately once per second. It uses
isolated copies of the saved enhanced missions in `tmp/ir-gazebo/`, preserving the
original mission results. The `earthquake-close` argument captures a closer rescue
view after the main capture has prepared its working mission. Footage is sampled
and condensed to narration length; it is not a continuous real-time screen recording.
`scripts/build-ir-submission.py` provides `voice`, `documents`, `combine`, `video`,
`verify` and `package` stages. Run `documents` then `combine` to rebuild the written
report; `package` includes only the combined report and separate MP4. Standalone
PDF components are kept under `output/ir-authoring/`, outside the upload folder.
Voice generation uses the existing local Kokoro model and
Python 3.14 packages in `tmp/cv-tools`; PDF/media stages use the bundled workspace
Python with Pillow, ReportLab, pypdf and pypdfium2, plus the existing FFmpeg tools.
Intermediate media, source references and checks stay in `tmp/ir-authoring/`.

The Gazebo recordings use the earlier video-reviewed hostel proxy, not the exact
automatically reconstructed CV example in the first video section. Hazard motion
is recorded physics playback; native Gazebo collision navigation operates in the
restored settled aftermath. Known geometry and simulator pose feedback drive A*;
this is not onboard SLAM. The prior full-suite audit reports three successful
deliveries and a wall-slab detour only for the earthquake target. Fresh disaster
captures do not replace those earlier full-mission audits. Dimensions, materials,
connections and hazards remain reference assumptions, not validated forecasts.

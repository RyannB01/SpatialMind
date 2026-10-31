# Object behavior scenarios

Choose **Object behavior / collisions** in the lab, then run a scenario. This mode
requires a calibrated, named room proxy. It uses the actual neutral object meshes
for compound convex-part colliders and moves their displayed parts with recorded
positions and rotations. Door/window openings remain represented by separate wall
parts. Bottles and slippers get individual rigid bodies. Cupboard, shelf, mirror and towel
rail are secured to assumed wall supports until those supports fail; their authored positions are editable.

Rapier 3D 0.21.0 runs locally through `frontend/scripts/object-simulation.mjs`, invoked
by the backend using Node.js. Install frontend dependencies with `npm.cmd ci`.
Official engine documentation: [rigid bodies](https://rapier.rs/docs/user_guides/javascript/rigid_bodies/)
and [colliders](https://www.rapier.rs/docs/user_guides/javascript/colliders/).

## Forces and assumptions

- Gravity, contact friction, restitution and angular response are solved by Rapier.
  Bodies settle for three seconds before hazard time starts. Residual settling
  can remain, especially for rounded objects; displacement is relative to the
  settled starting pose. Thin parts use continuous collision detection. A convex
  hull per named part approximates curved/concave geometry; it is not a whole-object
  bounding box. Open baskets and fan guards lose small holes in their collision hulls.
- Earthquakes apply `-mass * ground_acceleration` in room coordinates. Envelope
  contacts stay fixed in this translating frame. The room is not a collapsing FEM
  structure, and ground rotation is not implemented.
- Floods prescribe rising inside/outside levels and an optional uniform current. Effective displaced volume is an
  explicit per-object prior, distinct from hollow object's bounding volume. Twenty-seven
  body-space volume cells per named component, across three vertical layers, approximate submerged
  volume and buoyancy torque; quadratic velocity
  drag relative to the imposed current and angular drag act on wet bodies.
  Drag impulses are bounded to avoid overshooting water velocity in one step.
  Closed bottles displace their convex outer hull. The backpack reference has
  0.3 L solid volume plus 6 L trapped air, a 90 s leak time and up to 1.5 kg
  absorbed water with a 45 s time constant. Contact-weighted wet time controls
  leakage and uptake. A flood separates the 0.3 kg towel cloth from the 1.2 kg
  metal rail: upward buoyancy or current load exceeding its 1 N reference hold
  releases the cloth. Its 2 L air leaks over 12 s and up to 0.9 kg water is
  absorbed over 20 s, so it can float temporarily and then sink. These are assumed
  contents/sealing, not material recognition or measured fabric properties.
  Cloth is still one rigid convex proxy: contacts can snag it on the rail or
  pin it below debris. Folding and slipping around the rail are not resolved.
  No fluid solver, wave propagation or resolved cloth is included.
- Heating-only mode allocates the total prescribed heat power among bodies by initial source
  proximity and mass, then integrates lumped heat capacity and ambient cooling.
  It retains the original no-combustion comparison. Material-fire mode separately
  adds finite fuel, component heating, thermal strength loss and reference plastic
  compression coupled to colliders. See [fire model](material-fire.md) for assumptions.

## API, data and display

`POST /workflow/models/<id>/simulations` accepts `"solver":"rigid-objects"`, the
usual hazard inputs, `object_friction` (default 0.4), and optional `object_overrides`:
keys match the saved body's key, values can supply `mass_kg`, `friction` and
`displaced_volume_m3`. Unknown keys, non-finite values and volume above the object's
bounding volume are rejected. Priors and mounting status are saved with each run.
Calibration, geometry, complete collider inputs, parameters and solver version
participate in the cache identity; changed queued inputs are rejected.

Flood parameters add `flood_outside_level_m` (0), `flood_flow_speed_m_s` (0)
and `flood_flow_direction_deg` (0 = +X, 90 = +Z). Both inside and outside
depths ramp over the run. Flood object overrides additionally accept
`trapped_air_m3`, `air_leak_time_s`, `water_absorption_kg`, `wetting_time_s`,
and `attachment_force_n` (cloth). A displacement override requests constant
effective volume with no leakage or uptake. Wet mass and air are exported in preview
poses. Towel body keys in flood runs are `towel.cloth` and `towel.rail`.

With wall failure enabled, differential hydrostatic pressure plus a reference
drag coefficient of 1 on the normal current component loads each rectangular
patch as a simply supported vertical strip. Reactions and bending moments are
integrated over 64 vertical intervals; bending stress is 6 M / thickness².
120 Hz demand crossing the material tensile prior releases the existing
triangular prisms. There is no pressure failure for equal levels and zero current.
Flood v2 reduces homogeneous reference gypsum/plaster tensile capacity according
to integrated immersion time (`flood_wet_strength=true`,
`flood_wetting_time_s=600`); the fully wet floors are illustrative 20% drywall and
40% plaster strength. Other materials do not inherit gypsum weakening. Wooden
object fractions receive separately disclosed reference water uptake, including
scenario-only estimated wood where no observed material is available; material
labels are preserved. Flood contacts with wall failure use 240 Hz and additional
solver/CCD work. Any body passing entirely below the assumed ground invalidates
the run rather than becoming an apparently valid vanished-object result.
An upper section also releases when every touching lower side support has failed;
this explicit dependency prevents unsupported lintels from hovering over openings.
Door and window frames lose their wall supports and use solid-volume buoyancy.
Once pieces clear their original plane, differential pressure is removed; current,
buoyancy and collisions continue. Water does not drain after opening a wall.
Each immersion cell selects the inside water level within the original floor
footprint and the outside level beyond it. Outside dry ground therefore receives
no phantom indoor buoyancy or water drag. The flat ground ring is present for
floods with or without wall failure and extends max(50 m, current speed × duration
+ 20 m) beyond the room. It remains a reference plane, not reconstructed terrain.
The preview exports both water levels, the environment extent and the union of
recorded body bounds. Show transported objects fits those bounds without
room-distance fog or the former camera zoom limit; room views restore the usual
camera. An outside-object count/distance and original-floor outline provide
context. The outside water ring uses the same outside depth as the solver.
Surface plaster does not establish actual wall construction; reinforcement and
roof loads remain unknown. The pressure/buoyancy distinction follows
[FEMA's Coastal Construction Manual, chapter 8](https://www.fema.gov/sites/default/files/2020-08/fema55_volii_combined_rev.pdf);
the strip failure and object wetting assumptions here are illustrative, not that
manual's validated building design procedure.

`fields.npz` stores times, object keys, metric positions, XYZW quaternions and object
temperatures at every output step. `preview.json` retains individual trajectories,
speeds and displacements; the lab shows these in a table. Pausing and moving the
time slider selects computed poses; switching runs restores all original transforms.
Water is a translucent volume extending from the floor to the prescribed level.
Per-object submerged fraction, three layer fractions and buoyancy forces are saved
and shown during flood playback. Heat tint represents relative temperature
within the run, with numeric temperatures available. **Geometry only** removes tint.
Surface and solid modes use separate physical temperature, pressure and displacement
palettes with a whole-run relative scale, rather than rounding small damage responses
to identical green dots. Older previews remain readable as explicitly legacy damage.

Actual engine tests cover rest/contact, zero acceleration, shaking response, floating
versus sinking and supplied heat energy without artificial movement. These numerical
checks do not establish the room's measured object masses, joints or hazard safety.

## Refinement of the reviewed room

The default chair placement clears the cupboard by more than 4 cm, moving 16 cm
forward. Rebuilding creates a separate model and preserves older geometry/runs.
Buoyancy is distributed over named component bounds; effective displacement is
allocated to the mattress/frame or wood panels, not empty shelf or leg spaces.
Bed mass remains a 65 kg reference; foam retains 65% effective displaced air
volume with no time-dependent waterlogging. The desk uses a 12 kg, 20 L wooden
reference. The cupboard is now fixed as the user confirmed. Its material metadata still uses
600 kg/m3 panel displacement, but it receives no free-body buoyancy motion; its interior is not a sealed float. These are testable reference choices,
not observations of foam porosity, timber density or hidden contents. Component
layers shown in playback are displaced-volume-weighted lower/middle/upper
fractions, not fixed room elevations. Custom displacement overrides rescale the
component allocations.

## Assembly failure and anchoring

The cupboard is floor-supported and secured while its assumed wall attachment
has support. It is no longer permanently fixed after that wall fails. Each mounted
cupboard, shelf, mirror and towel rail stores `wall_support` metadata naming the
nearest modeled wall rectangle. The cupboard uses an upper anchor reference; other
objects use their centers. These are assumed support locations, not detected
fasteners. A failed linked patch releases the original compound collider as an
intact dynamic assembly (`released_from` identifies its former fixed body). The
reference masses are 35, 4, 5 and 1.5 kg, with overrides accepted. Gravity, shaking
and contacts then determine motion; no kick or prescribed tipping animation is
added. Floor contact continues to support the cupboard. Objects attached to an
intact wall remain secured, including when an unrelated wall fails. Fire
runs retain mounting because they do not currently calculate wall support failure.
Support links, loss times, wall patch and released poses are exported and shown
in playback. Existing saved runs keep their old behavior until rerun.

With `enable_breakage:true` (default), movable compound assemblies release named
components when Rapier contact force integrated over the solver step exceeds a
reference impulse limit: fan 1.5, desk 12, laptop 3 and bed 40 N·s. The molded plastic chair is one intact rigid body by default; only an explicit chair joint-threshold override enables assembly release.
`object_overrides` can set `break_impulse_ns` (0 disables release for that object).
Breakage is disabled during initial settling. Gravity supports are tested to stay
intact; actual collision impulses trigger events during the hazard calculation.
Pieces use their original compound convex shapes, proportional component mass,
parent orientation and rigid-body velocity at each piece's center of mass. No extra
scatter impulse is introduced. Tests check released mass and linear momentum.

This models failed assembly joints, not arbitrary splitting of material, glass
shards, plastic tearing or continuum crack propagation. Limits are reference
assumptions, not properties inferred from appearance. Mounted assemblies release after modeled wall support loss. The cupboard can then lose its cabinet joints at a reference 20 N·s contact impulse; shelf, mirror and towel rail remain intact assemblies. The cupboard has nine named wood panel fragments, with mass and velocity inherited from the released cabinet. No magnitude-triggered launch or forced tipping is imposed. A sliding cabinet can stay mostly upright. Per-event object, time, impulse, threshold and
released keys are retained and displayed. NPZ arrays include every possible original
body/fragment on a fixed axis; `active[time,body]` determines which exist at that
step. Inactive positions are zero and quaternions identity; they must not be treated
as physical objects. Playback uses only active bodies and moves the existing named
meshes into their computed released poses.

Detached mesh parts retain their computed poses and geometry. Playback outlines
them in dark lines and labels each released assembly with its active piece count,
so floor-level pieces do not visually disappear into neutral gray floor surfaces.
The outline/label control affects presentation only; no debris is removed or raised.

# Material fire reference model

Select Object behavior then Fire, and choose Material fire. The UI defaults to a
600 kW total imposed fire base for 180 s across the entire floor. Source patches
are 2 cm above the authored floor top, with centers and footprints tiling the full
floor bounds. Patch counts follow approximately 0.6 m spacing, capped at 8 by 8;
the requested total power is divided across them rather than duplicated. Floor
visibility/exposure is refreshed at 2 Hz and held between updates; thermal
integration remains at about 10 Hz and contacts at 120 Hz or finer. This bounds
processing cost but approximates exposure during rapid object motion. UI source
options retain localized ignition for comparisons. The floor base is an external
exposure, not a claim that tile becomes combustible.

API clients opt in with fire_mode=material-fire and fire_source=floor. API defaults
remain heating and point, preserving earlier clients. Saved previews export
source_kind and source_patches with per-patch power and footprint, which the viewer
uses for the same distributed base; older previews fall back to their point source.

Current semantic face IDs retained by the labeled proxy GLB select each part's
majority material at 65% agreement. An estimated object category can supply a
separately disclosed scenario material for unknown parts; observed materials win.
Other mixed/unmapped parts get no fuel. Material mesh fingerprints and label content participate in cache inputs.
A material name does not establish hidden construction or an actual fire response.
No foam chemistry, coatings or batteries are inferred. The mattress is a fabric
reference because that is its saved label, not a verified mattress composition.

Each component has a 3 mm reference skin capacity and remaining bulk capacity.
Tall wooden furniture panels are divided into at most six vertical thermal
regions (about 0.4 m high). Original mass, skin mass, area and fuel are partitioned
between regions, without creating additional physical faces or rigid parts.
Each region has its own skin/core temperature and ignition check. Occlusion uses
the original panel bounds, so artificial region boundaries do not shield heat.
Heat-exposure scorch above the reference degradation temperature is a visual
mark, separate from burned fuel. The viewer interpolates regional scorch/char
over the original panel vertices and places flames only at burning regions.
Regional temperatures feed a separately recorded residual-capacity check before joint release.
Exported component records remain stable and carry optional nested `zones`.
This is a coarse local heating approximation, not resolved pyrolysis or fracture.
Exact two-capacity conduction exchanges equal heat between skin and core. Radiation
and upward plume kernels distribute burner and burning-fuel heat, with box segment
visibility against all proxy components, excluding the emitter and receiver.
Openings remain empty; furniture can shield upper components. Apparent radiative
solid angles are capped at half a sphere and plume capture uses bounded horizontal
area with upward-only exposure. A large nearby floor cannot dominate by its area.
Dynamic component bounds follow rotation and plastic compression.
Direct exposure absorbs at most 80% of each emitter's power. For explicit rooms,
80% of the remaining power enters one well-mixed air reservoir (1.2 kg/m3,
1005 J/kg/K); the rest escapes. Room volume is floor footprint times modeled height.
Air exchanges heat with every surface through an 8 W/m2/K convective coefficient
and 0.2 effective radiative emissivity, with equal and opposite energy changes.
Exact pairwise exchange prevents overshoot. Reference air replacement removes
excess air heat at 0.02/s. Tagged room-envelope components use interior face area,
with outside ambient losses applied to their core/exterior reservoir after conduction.
The heated inner face does not radiate through the solid wall to 20 C. Interior furniture,
including wall-mounted cupboards, exchanges heat with the air reservoir instead
of receiving an additional fictitious 20 C sink. In standalone component fixtures
without room volume, the original ambient cooling remains. This approximates indirect heating around
occluders; it cannot resolve stratification, ventilation openings or gas flow.
Occluding boxes now follow actual component positions instead of their rest centers.
The exported ledger includes gas_stored_j in stored_j and satisfies stored heat
plus cooling equals absorbed energy. This is a reduced
component model, not a resolved gas flow or surface flame-spread calculation.

Illustrative fuels (ignition C, heat of combustion MJ/kg, nominal surface HRR kW/m2,
fuel mass fraction): wood 320,16,120,0.85; fabric 260,18,160,0.9; plastic 350,25,200,0.9.
Only a quarter of authored surface area contributes to the reference burning area.
Fuel depletion bounds generated energy. Burning parts retain 20% of their own emitted heat; at most another 60% is
absorbed by other components. This prevents the normalization over large nearby
surfaces from removing all heat feedback to the burning component.
A reference ventilation cap limits total
fuel HRR to 300 kW; zero prevents ignition. This cap does not solve oxygen transport.
Ignited fuel burns until depletion under the cap; suppression is not implemented.
All priors are explicit engineering demonstration choices, not measured specimens.

Damage retains peak temperature-based strength loss. Component-fire v6 / object
solver v15 also preserves irreversible residual capacity based on face/core
temperatures, exposure time and consumed fuel. Free assembly joints can release
when capacity falls below the assumed cold load ratio (default .25), inheriting
velocities and reduced mass. Fixed assemblies can release under the same demand
or when their assumed wall support fails. Wall panels compare restrained thermal
gradient and gravity/bow demand against reduced reference tensile capacity;
failure releases exact-volume triangular prisms with a thermal bow, not artificial
explosive velocity. All-lower-support loss also releases upper patches. These are
reference wall/support models, not inferred concealed construction or design checks.
Plastic compression varies from 1 to 0.35 in body Y about its base;
its irreversible softening fraction rises from the reference degradation onset
(100 C for plastic) to onset plus 120 C, separately from ignition at 350 C.
Rapier hulls and visible geometry use the same factor. This is an assumed softening
surrogate, not viscoelastic deformation, liquid flow or polymer-specific melting.
The component table reports softening independently of burning. Wood still must
reach its ignition threshold; fuel labels alone do not cause ignition.
Burned fuel reduces mass with a 10% rigid
residue floor. Burnt geometry remains as residue; no ablation or glass shards.

Flames start at the floor burner and lower component faces and rise upward; they
indicate source HRR, not solved flame geometry. An irreversible char fraction
reflects consumed fuel relative to a tenth of the skin mass, rather than requiring
the entire solid fuel mass to disappear before showing a charred surface. Soot uses an assumed 8% fuel
mass yield; its accumulated mass drives a qualitative descending ceiling layer
using 15 m3/kg. No gas concentration, visibility, toxicity, ventilation flow or
escape-time claim can be made from that layer. Computed thermal wall failures
replace intact colliders with contacting debris; mounted objects depend on those
supports. Concrete spalling, reinforcement, roof loading and full building collapse
are not modeled. See README's thermal weakening section for assumptions and sources.

preview.json includes fire parts on each frame. fire-fields.json exports all
component temperatures, fuel, damage, HRR, smoke and energy histories. Summary
contains events and assumptions. fields.npz adds effective_mass_kg, deformation_y
and thermal_damage on the body registry. The timeline restores earlier state on
scrubbing, and Geometry only removes effects without changing computed results.

Tests cover zero input, noncombustible/unknown exclusion, finite fuel, heat ledger,
whole-floor coverage and power conservation, component segment occlusion, lower-to-upper ignition, progressive charring, oxygen-cap shutdown and changed-label snapshot invalidation.
Physical accuracy requires measured fuel data and independent validation. For
high-fidelity research, NIST FDS provides a separate CFD framework:
https://pages.nist.gov/fds-smv/ . This implementation does not run or claim FDS.

The 180 s reference scenario on model 936ea1f6 used 36 floor patches at 600 kW
total. A local API run completed in about 63 s on this PC after the 2 Hz exposure
optimization; this excludes reconstruction and is not a general timing guarantee.
Stored heat plus cooling matched absorbed energy across the exported history.

The lab exposes object and component material assignments from the same face-label
reader used by fire calculations. Exports include object-materials.json. Default
fire display applies char only to combustible parts; temperature colouring is
opt-in and is labeled as heat only. Noncombustible components retain their base
appearance in the default display and never receive flame emitters from temperature
alone. The imposed whole-floor base may surround metal, but is a separate source.

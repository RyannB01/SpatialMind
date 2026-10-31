# Reference membrane wall cracking

Object earthquake runs use actual named proxy wall rectangles assembled into a
2D wall mesh. Shared triangular nodes surround empty window and door openings.
Constant-strain plane-stress elements use assigned surface material priors and
Poisson ratio 0.2. Plaster uses E=2 GPa / tensile strength 0.5 MPa; drywall
2 GPa / 0.35 MPa, concrete 25 GPa / 2 MPa, wood 8 GPa / 8 MPa, glass
70 GPa / 30 MPa. These are illustrative, not measured properties. Unknown and
mixed facades are omitted; ductile metal receives no brittle crack marks. The bottom
is fixed; the top receives prescribed horizontal interstory displacement. An
assumed single-degree story response solves mass-normalized earthquake loading
with Newmark integration at 120 Hz, 8% damping and `wall_story_period_s` (default
0.1 s). X excitation loads parallel facades in plane. Out-of-plane wall failure
is not resolved by this membrane calculation; the separate panel release check below uses a fixed-end bending reference. Building period, restraint and actual wall construction are
unverified reference inputs.

Principal tensile stress determines activation above the material threshold,
scaled by `wall_tensile_strength_pa / 500000` (default multiplier 1).
Opening corners seed traces perpendicular to the tensile
direction. Reversing loading creates differently oriented branches. Traces cross
adjacent elements and stop at an opening or wall boundary. Continuous growth from
the seed stops at the first subthreshold segment. Positive and negative peak
response is retained irreversibly. There is no random horizontal jitter or
assumed opening stress multiplier. Crack display grows from its seed; minimum
6 mm dark core plus a wider chipped border is enlarged for visibility, not a
measured opening. Brittle/seam surface styles have chipped borders; wood splits
use a dark core. Opening estimates use the corresponding material modulus.

Preview exports paths and per-frame progress, peak local stress and reference
opening. NPZ contains wall_crack_ids, wall_stress_pa and wall_crack_growth. Summary
records first threshold exceedance and solver assumptions. Old saved strip-model
runs retain their original results; run a new scenario for the membrane model.

With `wall_failure: true`, new object runs additionally use explicit reference
panel release. In-plane release requires peak stress above 1.8 times the material
tensile prior and connected crack progress above 0.15. Out-of-plane release uses
a fixed-end strip: tensile demand = 0.5 × density × acceleration × height² /
thickness, tested at 120 Hz. This assumes the whole proxy panel is homogeneous;
plaster appearance does not identify actual construction. Metal, wood, mixed and
unknown facades remain fixed. Each released rectangular panel is partitioned
into alternating triangular prisms on a maximum 0.85 m grid. Exact volume and
assumed density preserve mass. The static collider is removed; initially resting
pieces fall under gravity and subsequent earthquake forces with real contacts.
No random kick or prescribed debris trajectory is used. An assumed surrounding ground ring (50 m outside the floor footprint at floor
height) keep debris contacts defined beyond the room; this ground is not observed.
Failed panel names and fragment poses are exported; the viewer hides those panel meshes and renders
debris. Crack marks on released facades are hidden. Cutaway applies to debris.
The wall release toggle is separate from furniture impact breakage. Existing
saved results are unchanged and need rerunning. Cupboard, shelf, mirror and towel rail release intact when their assumed linked wall patch fails; floor contact continues to support the cupboard.

This still lacks continuous stiffness degradation, reinforcement, roof loads and
validated connection properties. It is not a coupled nonlinear building fracture
calculation or structural safety assessment. Tests
check the constant-strain patch, stress concentration around the empty opening,
zero and subthreshold loading, irreversible growth, diagonal supported paths,
unit conversion and deterministic results.

# Physical geometry contract

The shared Python transform is `backend/app/geometry/transforms.py`; the
TypeScript counterpart is `frontend/src/components/threeD/orientedGeometry.ts`.
Coordinates are enclosure millimetres. The stored component position is its
unrotated lower corner. Rotation uses the XY centre of its catalog envelope;
local Z starts at the mounting face. Plate offsets are already included in
the stored position and must not be added again.

The mathematical transform accepts exactly −90°, 0°, 90° and 180° about Z.
Other values, including full turns, are rejected. Mathematical support does
not grant catalog permission for an orientation. Bounds are the extrema of
the eight transformed corners. Catalog terminal coordinates remain local;
their physical anchors use the same transform as CAD primitive positions.

The synthetic shared fixture in
`backend/tests/fixtures/geometry_transforms/orthogonal-v1.json` declares an
absolute comparison tolerance of **0.000001 mm**. It includes asymmetric
dimensions, nonzero enclosure offsets, four orientations, exact corners and
a noncentral terminal anchor. These are software fixtures, not approved
manufacturer or independent electrical reference cases.

Backend validation is authoritative. It checks oriented XY containment in
both the enclosure and mounting plate, overlap and saved-policy clearance,
then depth independently. Exact face contact has zero overlap area but still
violates a positive clearance requirement. The existing 0.01 mm² overlap
classification threshold and 5 mm front cavity reserve are retained.

Optional `mounting_constraint` records supply a local mounting datum and
explicit support offsets. DIN mounting currently supports a horizontal rail:
only the existing 35/7.5 mm profile is supported by these checks.
the transformed datum must lie within its longitudinal extent, at rail Y
plus the supplied Y offset, and at rail Z plus profile depth plus the supplied
Z offset. Plate mounting must have no rail reference and must meet plate Z
plus its supplied surface offset. A missing/unsupported declared support
produces a critical mounting violation.

Optional `access_envelopes` define local service volumes. They rotate with the
device and must fit inside the cavity without positive-volume intersection
with another device or a duct. Exact contact is permitted by this volume
check; component clearances are separate. Browser warnings mirror these
checks for the current draft, using saved plate offsets and policy.

Absent mounting/access records are omitted from serialization to preserve
historical snapshot hashes. Their absence establishes no reviewed mounting
or access suitability. Existing nominal catalogs are not promoted to reviewed
data by this change. Real catalog datums, service volumes, orientation
permissions and engineering applicability require separately attributable
data and human review.

## Rotation and draft operations

`RotateComponent` uses absolute degrees and exact server-loaded catalog
versions. A nonzero orientation requires reviewed mounting/orientation
permissions, reviewed local terminal coordinates and matching mounting/access
geometry. Nonzero rotation is enabled for qualified plate-mounted devices;
rotated DIN clip axes remain unsupported even if a global catalog angle is
listed. The inspector lists the supported permitted angles. An unsupported
angle, a changed source contract or mismatched dimensions cannot authorize a
rotation. Validated zero on a zero layout remains a no-op.
An explicitly reviewed exclusion of zero cannot be overridden by the nominal
zero-orientation assumption. Reviewed/rotated route endpoints retain their exact
terminal transforms and use a 0.000001 mm validation tolerance, including
fractional anchors that are not aligned with the routing grid.

Apply edits the working PDM and invalidates routes, validation and CAD. It does
not route inside a database write transaction. Explicit Recompute rebuilds the
entire connected network through `DuctRouter`, including transformed terminal
exits, obstacle footprints and swept-wire envelopes. Catalog-local terminal
dictionaries are retained; translating them during Add/Move would apply the
position twice. Newly added components now retain local coordinates as well.
Historical snapshots are not repaired or rewritten when opened.

`ModifyDINRail` and `ModifyCableDuct` edit the position and longitudinal cut
length of existing structures. Horizontal DIN rail and horizontal/vertical
duct edits are supported. Profile, cross section and catalog identity remain
server owned. A moved rail requires explicit dependent-device relocations.
Declared mounting datums are checked independently; nominal devices preserve
their previous support offsets. Rail-owned hardware translates atomically;
relative device/hardware relocation and unsupported hardware overhang fail
explicitly. Creating arbitrary new infrastructure profiles is outside these
bounded operations.

The 2D rail/duct selection opens the shared inspector. Its relocation checkbox
and coordinates make dependent relocations explicit. Infrastructure edits keep
stale routes for draft inspection and mark routing unresolved. Draft Save
retains that state; dirty outputs cannot Publish. Undo/redo restores whole
document snapshots, including infrastructure, references and locks.

`SetPlacementLock` explicitly locks/unlocks a component. Move, rotation and
dependent infrastructure relocation reject changes to an explicitly locked
pose. The document generation intent retains hard optimization lock IDs.
Lock changes invalidate placement evidence and its dependent outputs; they do
not implicitly run placement or routing.

## Explicit bounded optimization

`OptimizePlacement` is available from the catalog detail of the working
enclosure. It requires a matching reviewed enclosure version and plate frame,
and exact server-owned device geometry/mounting evidence. A server preview
explains the objective; Apply must carry its exact candidate snapshot hash.
A changed solution requires another preview. Preview does not mutate a
project or publish a revision.

`CPSATPlacementOptimizer.solve_existing` optimizes X/Y at 0.001 mm resolution
inside the current cabinet. It preserves component IDs, infrastructure,
orientation and Z. Functional zones, plate boundaries, DIN datums, depth,
saved clearances, duct exclusions, access volumes and hard locks determine
feasibility. Weighted Manhattan connection distance and heat-height penalty
rank feasible solutions. The wire score uses component centres as a proxy,
not measured routed-wire lengths. Unknown evidence returns UNRESOLVED; contradictory
locks return INFEASIBLE, and failed independent validation rejects a solution.
Solver time/budget limits may also leave feasibility unresolved.

This is an explicit operation over an existing assembly. It does not silently
replace the established nominal generation path or convert its height
preferences into reviewed functional zoning. Real reviewed cabinet datasets
are still required before qualifying the engineering workflow.

## Data-backed routing

The active router switches to `duct-Manhattan-A*/data-v1` when any connection
has a `conductor_catalog` reference, any duct has a `capacity_contract`, or the
saved construction explicitly sets `routing_policy` to `reviewed-v1`.
Explicit Recompute reroutes the full network.
Mixed complete/incomplete connection data fails; there is no diameter fallback
or fixed 56-conductor lane limit in this path.

Each connection must match its exact conductor version's reviewed outside
diameter, section, material, conductor class, insulation, bend limit and bend
conditions. Its declared current and termination must match an admissible
reviewed terminal configuration, including exact conductor count, section
range and aggregate clamp current. A virtual `PANEL_ROOT` earth point cannot
substitute for missing physical terminal/clamp data in this path.

Each duct carries an exact-version `capacity_contract`: source evidence,
reviewed interior width/depth, maximum fill, minimum wire separation and
permitted wire-class groups. These dimensions must fit its actual interior.
Capacity compares unrounded insulated-wire areas against the exact fill
limit. Shelf slots use actual diameters and a conservative whole-network
section; the path erosion also reserves bend and surface space. The swept
wire validator's 0.03 mm sampling allowance plus 0.001 mm waypoint-quantization
reserve are included in slot placement rather than waived at the boundary.
The actual data-backed bend radius is at least the physical tube radius plus
a 0.03 mm allowance, retaining a positive physical inner radius. A declared minimum is a lower bound, not an
instruction to create a self-overlapping tube.
This conservative strategy can reject networks that a future packing solver
could solve.

Source metadata is checked against materialized server catalog versions before
runtime recomputation. The independent physical validator rechecks dimensions,
capacity, segregation, routing method and conductor version references.
Disconnected/obstructed trunks and infeasible bend envelopes fail explicitly;
there is no free-air trunk fallback. Route, connection and terminal IDs survive
rerouting.

The nominal preview path retains its existing assumptions and unresolved
engineering checks. Even data-backed routes retain UNRESOLVED status for
unqualified wire-to-wire fan-out/separation checks. Shelf assignment and
numeric clamp checks alone do not establish physical bundle qualification,
ampacity, standards conformity or manufacturing suitability. Qualified review
and actual reviewed device, conductor and cabinet data remain required.

## Reviewed import integration

The bounded reviewed catalog packet can declare an optional `runtime_role`
(`DEVICE`, `ENCLOSURE`, `HARDWARE` or `CONDUCTOR`). Its normalized record hash
includes this role, so a prior approval cannot silently authorize a new use.
Existing packets with no role retain their prior representation.

Optional engineering `enclosure` data supplies a reviewed plate frame, IP
rating, functional zones and prototype heat-dissipation limit. An enclosure role requires the
ENCLOSURE category, and its frame must fit inside its outer dimensions.
Zones must have positive extents within the mounting frame and enclosure depth.
Reviewed complete enclosure records enter the runtime enclosure catalog.

Optional engineering `duct` data supplies a reviewed section and wall thickness.
Complete WIRE_DUCT hardware records enter the hardware catalog with a derived
capacity contract bound to their newly imported exact version ID. Incomplete
records remain inspectable and cannot silently supply reviewed routing data.
Device/conductor roles enter the materialized engine catalog. These optional
contracts use existing immutable JSON columns; no database migration or
generated schema mapping change is required. The importer still requires
explicit, hash-bound source/engineering/data-rights evidence. Test packets
using synthetic review metadata establish software behavior only.

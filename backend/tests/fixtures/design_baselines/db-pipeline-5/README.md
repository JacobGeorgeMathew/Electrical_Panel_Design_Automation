# DB pipeline 5 observations

These new observations pin the bend-aware legacy routing and native feature
implementation introduced by P5-T00 attempt 02. The original v4 observations and
case definitions remain unchanged as historical evidence.

The new geometric bend floor can reject an enclosure that previously contained
only an invalid preview. In particular, DB-12 now selects the next feasible
enclosure. Expected identities, route inventories and empty physical violation
lists are still checked by the regression suite. These fixtures do not approve
unknown manufacturer bend limits or runtime engineering Publish obligations.

`pins.json` hashes the actual implementation, dependencies and catalog fixtures.
Regeneration prints an `apply_patch` proposal through the existing
`tests.design_baseline_support` tool; tests never rewrite expectations.

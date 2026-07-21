# SpatialMind repository guidance

## Documentation requirement

Update `README.md` in the same change whenever a meaningful feature, dependency, architecture decision, setup command, limitation, performance expectation, or user-visible behaviour changes. Keep the current capabilities and limitations factual; do not describe future work as completed.

## Verification

For frontend changes, run `npm.cmd run build` from `frontend/`. For backend changes, compile the modified Python modules and perform a relevant local API check when feasible.

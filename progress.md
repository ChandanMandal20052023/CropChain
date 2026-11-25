# CropChain Backend and Blockchain Progress

**Updated:** 2026-11-25  
**Review basis:** Static repository review. Tests, migrations, and a live Fabric network have not been run for the latest changes.

## Completed in code

### Backend

- Added normalized `Organization` and `OrganizationMembership` models and a migration that imports existing free-form organization labels as inactive memberships. An administrator must activate a membership before it grants tenant visibility.
- Updated farm, batch, and certificate read scoping to include users with active memberships in the same organization.
- Added an OpenAPI 3.1 contract at `backend/openapi.yaml`, served at `GET /api/v1/openapi.yaml`.
- Batch creation now creates a durable Fabric transaction intent and returns the separate ledger status with the batch representation.
- Milestone creation now records a durable transaction intent and submits `RecordMilestone`. Added a retry endpoint for events with no known transaction ID.
- Added a structured quality inspection model and API. Inspector submissions use chaincode `RecordInspection`; reports include an optional SHA-256 evidence hash and a Fabric status.
- Added an inspection submission retry endpoint and a management command, `reconcile_fabric_transactions`, for querying known transaction IDs and retrying safe intents without one.
- Added an authenticated internal Django endpoint for Gateway commit callbacks. It updates transaction, milestone, and inspection commit status.

### Blockchain and integration

- Added the Go chaincode `RecordMilestone` operation with a supported event-to-role map, immutable event writes, and idempotency handling.
- Added a Gateway chaincode-event listener. It persists observed commits and posts authenticated callbacks to Django. Fabric Gateway supports this through its Go `Network.ChaincodeEvents` API.
- Added a PowerShell Fabric bootstrap script for generating identities and channel configuration, starting the Fabric containers, joining the orderer and peers, and installing, approving, and committing chaincode.
- Changed Compose configuration to require a Gateway bearer token and CouchDB password instead of using the previous shared defaults.
- Updated the Fabric contract, setup instructions, root README, and `work_allocation.md` to reflect these changes and their current evidence status.

## Still open

- Run and review the new database migrations, Django checks, backend tests, Go tests, and OpenAPI validation.
- Run the bootstrap script from a clean setup and demonstrate healthy peers, channel membership, chaincode deployment, and Gateway connectivity. The script requires a provisioned orderer admin TLS client certificate/key and Fabric CLI tools.
- Provision per-user Fabric identities and server-side identity mapping. The current Gateway still uses one farmer enrollment identity, so multi-role application submissions are not ready for live use.
- Validate authorization and tenant boundaries with negative tests, including organization membership and non-custodian cases.
- Exercise commit callbacks, reconciliation, restart recovery, invalid transactions, and ledger-unavailable behavior against a live Fabric network.
- Complete the end-to-end API-to-ledger workflow and record reproducible evidence before marking allocation tasks Verified.

## Current evidence status

The implementation tracker records **0 verified backend or blockchain implementation tasks**. Code presence is recorded separately from acceptance evidence. No live Fabric or end-to-end result has been recorded for the latest changes.

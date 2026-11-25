# CropChain Backend and Blockchain Progress

**Updated:** 2026-11-26
**GitHub commit:** [`52a0a1c852ff887c1e24c7809862775cb6b64255`](https://github.com/ChandanMandal20052023/CropChain/commit/52a0a1c852ff887c1e24c7809862775cb6b64255) (`Implement backend and Fabric milestone integration`)
**Review basis:** Static repository review. The frontend/backend items under “Current workspace changes” are uncommitted and are not part of the linked commit. Tests, migrations, and a live Fabric network have not been run for the latest changes.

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

The completed backend and blockchain sections above describe code included in the linked GitHub commit. They record implementation status only; the commit does not include passing test, migration, bootstrap, or live-network evidence.

## Current workspace changes (not yet committed)

- Frontend login stores access and refresh tokens, refreshes expired access tokens once, handles logout, and redirects unauthenticated users from the dashboard.
- Added a sign-up page linked from sign-in. It loads self-assignable roles from the backend, submits to `/auth/register/`, validates password confirmation, stores the returned JWT pair, and reports when an operational account awaits administrator verification.
- Sign-in now rejects malformed success responses without an access token. The dashboard hides farmer-only creation tools for other roles and displays a pending-verification notice for unverified accounts.
- Registration account types now show only the requested stage labels: Farmer, Collection Center, Warehouse, Processing Unit, and Distribution. The options are present in the HTML immediately and refreshed from the API when JavaScript runs. Consumer and other roles are omitted from this dropdown; backend role keys remain unchanged.
- The dashboard now displays Fabric transaction status separately from business batch status, avoids submitting a duplicate batch anchor, and provides batch detail, milestone, inspection, history, and public QR views backed by existing APIs.
- Public passport rendering now handles the structured product, origin, and verification objects returned by the API. It includes the batch QR code and identifies ledger status from the transaction record.
- Backend now generates a public QR PNG for public batches at `/api/v1/public/track/{batch_code}/qr/`, using the configurable `CROPCHAIN_PUBLIC_TRACKING_URL`. Public event status recognizes committed Fabric records.
- OpenAPI, `.env.example`, and Compose configuration describe the QR endpoint and public tracking URL/MSP settings.
- These workspace changes have only had a whitespace diff check. No tests, migrations, frontend runtime verification, or live Fabric checks were run.

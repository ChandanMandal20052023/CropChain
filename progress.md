# CropChain Project Progress

**Updated:** 2026-11-27
**Review basis:** Static review of the current repository and the allocation tracker. No tests, migrations, browser checks, or live Fabric workflow were run for this update.

## Implementation present in the codebase

### Frontend

- Login/session handling includes access-token refresh and logout; registration supports the supply-chain account types and pending-verification messaging.
- Dashboard supports batch creation and details, milestone and inspection entry, ledger status/history display, and QR links.
- Public tracking renders product, origin, event, verification, and QR information.

### Backend

- Organization and membership models, migration/backfill, admin management, and membership-aware record visibility are present.
- OpenAPI documentation and batch, milestone, transaction, inspection, certificate, and public tracking/QR endpoints are present.
- Fabric transaction intents, status updates, retry/reconciliation paths, and an authenticated Gateway commit callback are implemented.

### Blockchain and integration

- Go chaincode includes milestone recording; the Gateway listens for chaincode commit events and reports them to Django.
- Fabric network configuration and a PowerShell bootstrap script are present. Contract and setup documentation describe prerequisites and current limits.

## Allocation and verification status

The tracker currently records **0 verified implementation tasks**. It lists backend as 5 in progress and 4 implemented, unverified; blockchain/integration as 5 in progress and 2 implemented, unverified. These are implementation statuses, not acceptance percentages.

The frontend tracker is stale against the current code: FE-04 (batch detail/history/status) and FE-05 (milestone/inspection forms) are marked not started, while corresponding UI code is present. FE-02, FE-03, and FE-06 also have additional implementation since the tracker evidence was written. Update `work_allocation.md` after reviewing each task against its acceptance criteria; none should be marked verified without recorded evidence.

## Remaining work and risks

- Run Django checks, migrations, backend tests, Go tests, and OpenAPI validation; record results.
- Exercise role and tenant boundaries, including negative authorization cases.
- Run the Fabric bootstrap from a clean environment and verify peer/channel/chaincode/Gateway health. The documented setup requires Fabric CLI tools and provisioned orderer admin TLS credentials.
- Validate Gateway identity mapping: the current integration still uses a single farmer enrollment identity, so per-role Fabric submissions are not demonstrated.
- Test commit callbacks, reconciliation, retries, restart recovery, invalid transactions, and ledger outages against a live network.
- Complete and record browser/API-to-Fabric end-to-end evidence before marking implementation tasks verified.

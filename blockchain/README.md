# Fabric development setup

The repository contains a Fabric 3.1 development topology, Go chaincode, and
the Gateway bridge. The topology is a local development network, not production
HA. It uses one orderer and currently configures one farmer Gateway identity.
Network bootstrap is scripted; multi-user identity provisioning and live
integration still require configuration and review.

## Prerequisites

- Docker Engine with Docker Compose v2
- Fabric 3.1.5 binaries: `cryptogen`, `configtxgen`, and `peer`
- `osnadmin`, OpenSSL, and a client TLS certificate/key trusted by the orderer admin endpoint
- Go 1.22 or newer for chaincode/Gateway development
- Backend environment configured from the root `.env.example`

Copy `.env.example` to `.env` at the repository root and set a non-empty,
random `FABRIC_GATEWAY_TOKEN` and `COUCHDB_PASSWORD`. Keep
`FABRIC_MODE=disabled` while generating and starting the network.

## Generate local identities and channel configuration

The PowerShell bootstrap script generates identities and the channel block,
starts the network, joins the orderer and peers, and packages, installs,
approves, and commits the chaincode. Provision a unique admin client TLS
certificate/key trusted by the orderer admin endpoint and set
`FABRIC_ADMIN_TLS_CERT` and `FABRIC_ADMIN_TLS_KEY`. Also set
`FABRIC_CORE_CFG_PATH` to the Fabric binaries configuration directory that
contains `core.yaml`.

```powershell
Set-Location blockchain/network
./bootstrap.ps1
```

Keep `crypto-config/` and generated channel artifacts out of source control.
The Gateway expects the `User1` farmer enrollment produced by `cryptogen`.

## Start the local containers

The root Compose file creates the shared `agrovaani_net` network. Start its
database and backend first; Fabric mode is disabled by default. Then run the
bootstrap script from the network directory; it starts the Fabric containers:

```powershell
Set-Location ../..
docker compose up -d db backend
Set-Location blockchain/network
./bootstrap.ps1
```

The Go Gateway validates the peer TLS root and server name, stores observed
transaction outcomes in a Docker volume, and queries QSCC when a status is
missing or unresolved. A chaincode event listener persists committed events
and posts an authenticated callback to the backend. Compose requires
`FABRIC_GATEWAY_TOKEN` and `COUCHDB_PASSWORD` from the root `.env`; replace the
example values before use.

The bootstrap script has not yet been validated against a clean checkout in
this environment. Confirm peer/orderer health and that the Gateway health
endpoint responds before setting `FABRIC_MODE=enabled` and recreating the
backend with `docker compose up -d backend`.

## Gateway contract

See [`CONTRACT.md`](CONTRACT.md) for request schemas, chaincode methods, roles,
transaction statuses, and the limits of the current identity and reconciliation
model. Only a Gateway response with `status: COMMITTED` is commit evidence;
`PENDING`, `INVALID`, and `UNKNOWN` must remain non-verified.

The backend exposes its versioned REST contract at
`GET /api/v1/openapi.yaml`. To periodically retry saved intents and query
known transaction IDs, run `python manage.py reconcile_fabric_transactions`
from the backend directory (or schedule that management command in the
deployment). It preserves unresolved states when Fabric is unavailable.

Batch, milestone, and inspection API writes create durable backend transaction
intents. The Gateway listens for committed chaincode events and calls the
backend's authenticated internal commit route. Network-disabled or uncertain
submissions remain `UNKNOWN` until reconciled; an existing transaction ID is
queried before any retry, so the backend does not blindly submit a duplicate.

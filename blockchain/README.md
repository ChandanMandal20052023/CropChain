# Fabric development setup

The repository contains a Fabric 3.1 development topology, Go chaincode, and
the Gateway bridge. The checked-in topology is not production-ready: it uses a
single orderer, a single farmer Gateway identity, local CouchDB credentials,
and it does not automate channel creation/join or chaincode lifecycle approval.

## Prerequisites

- Docker Engine with Docker Compose v2
- Fabric 3.1.5 binaries: `cryptogen`, `configtxgen`, and `peer`
- Go 1.22 or newer for chaincode/Gateway development
- Backend environment configured from the root `.env.example`

Copy `.env.example` to `.env` at the repository root and set a non-empty
`FABRIC_GATEWAY_TOKEN`. Keep `FABRIC_MODE=disabled` while generating and
starting the network.

## Generate local identities and channel configuration

From the repository root in PowerShell:

```powershell
Set-Location blockchain/network
cryptogen generate --config=crypto-config.yaml --output=crypto-config
New-Item -ItemType Directory -Force channel-artifacts | Out-Null
$env:FABRIC_CFG_PATH = (Get-Location).Path
configtxgen -profile AgroVaaniChannelProfile -channelID agrovaani-channel -outputBlock channel-artifacts/agrovaani-channel.block
```

Keep `crypto-config/` and generated channel artifacts out of source control.
The Gateway expects the `User1` farmer enrollment produced by `cryptogen`.

## Start the local containers

The root Compose file creates the shared `agrovaani_net` network. Start its
database and backend first; Fabric mode is disabled by default:

```powershell
Set-Location ../..
docker compose up -d db backend
Set-Location blockchain/network/docker
docker compose --env-file ../../../.env -f docker-compose-couchdb.yaml -f docker-compose-network.yaml up -d
```

The Go Gateway validates the peer TLS root and server name, stores observed
transaction outcomes in a Docker volume, and queries QSCC when a status is
missing or unresolved. For local use, the Compose default
Gateway token is `local-fabric-gateway-token`; set a different value in the
root `.env` before starting both the backend and the Fabric Compose files if
you change it.

The container start is not yet a usable channel. Before setting
`FABRIC_MODE=enabled`, an operator must create/join `agrovaani-channel`, install
and approve the chaincode on the participating peers, and confirm the Gateway
health endpoint. Then set `FABRIC_MODE=enabled` in `.env` and recreate the
backend with `docker compose up -d backend`. Those lifecycle operations are
not currently scripted or validated from a clean checkout.

## Gateway contract

See [`CONTRACT.md`](CONTRACT.md) for request schemas, chaincode methods, roles,
transaction statuses, and the limits of the current identity and reconciliation
model. Only a Gateway response with `status: COMMITTED` is commit evidence;
`PENDING`, `INVALID`, and `UNKNOWN` must remain non-verified.

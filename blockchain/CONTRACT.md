# CropChain Fabric Contract, v1

This document freezes the request boundary implemented by the Django service,
the Go Gateway HTTP bridge, and the Go chaincode. It is a development contract;
the Fabric network and multi-organization identity provisioning still need a
live integration review.

## Identity and authorization

Chaincode reads the caller's MSP ID and the `actorId` and `role` certificate
attributes. If `actorId` or `role` is absent, the actor ID falls back to the
Fabric certificate identity and the role is derived from the MSP. A role must
map to its configured MSP:

| Role | MSP |
|---|---|
| `farmer` | `AgroVaaniFarmerMSP` |
| `collection_center` | `AgroVaaniCollectionCenterMSP` |
| `transporter` | `AgroVaaniTransporterMSP` |
| `warehouse` | `AgroVaaniWarehouseMSP` |
| `manufacturer` | `AgroVaaniManufacturerMSP` |
| `inspector` | `AgroVaaniInspectorMSP` |
| `retailer` | `AgroVaaniRetailerMSP` |
| `consumer` | `AgroVaaniConsumerMSP` |

The backend's current Gateway deployment uses one farmer enrollment identity.
It can submit farmer transactions only. Other operational roles need separate
Gateway instances with organization credentials and backend-side routing; a
browser or API caller must never select a wallet or MSP directly.

## Request and response format

The Gateway accepts JSON over its private service network:

```json
{"chaincode":"cropchain","function":"CreateBatch","args":["<one JSON DTO>"]}
```

Every write takes exactly one JSON string argument. DTO keys use camelCase.
`txKey` is the stable application idempotency key. The chaincode transaction
timestamp is the source for ledger event timestamps. CreateBatch accepts an
optional `batchId`; the backend currently supplies its `batch_code` so the DB
and ledger share a key. If omitted, chaincode allocates a `RAW-YYYY-NNNNNN`
identifier.

The Gateway returns a transaction envelope:

```json
{"tx_id":"...","status":"COMMITTED","outcome":"COMMITTED","result":{}}
```

`status` is one of `PENDING`, `COMMITTED`, `INVALID`, or `UNKNOWN`. Only
`COMMITTED` is ledger commit evidence. `INVALID` means the ordering service
reported an invalid transaction. `UNKNOWN` means commit could not be proven;
the response includes a `tx_id` when one was allocated. Query routes return
`UNKNOWN` when the local transaction observation is absent.

## Supported chaincode operations

| Function | Input model | Authorized role |
|---|---|---|
| `CreateBatch` | `CreateBatchInput` | farmer |
| `VerifyBatch` | `VerifyBatchInput` | collection center, inspector |
| `AcceptBatch` | `AcceptBatchInput` | collection center |
| `RejectBatch` | `RejectBatchInput` | collection center, inspector |
| `PackBatch` | `PackBatchInput` | collection center |
| `TransferBatch` | `TransferBatchInput` | current custodian in farmer, collection center, transporter, warehouse, manufacturer, or retailer MSP |
| `StoreBatch` | `StoreBatchInput` | warehouse |
| `ProcessBatch` | `ProcessBatchInput` | manufacturer |
| `RecordInspection` | `RecordInspectionInput` | inspector |
| `RecordMilestone` | `RecordMilestoneInput` | role mapped to the milestone event type |
| `IssueCertificate` | `IssueCertificateInput` | inspector |
| `RetailBatch` | `RetailBatchInput` | retailer |
| `RecordRetailSale` | `RecordRetailSaleInput` | retailer |
| `GetBatch` | batch ID string | read |
| `GetBatchEvents` | batch ID string | read |
| `GetBatchLineage` | batch ID string | read |
| `GetCertificate` | certificate ID string | read |

`RecordMilestoneInput` contains `txKey`, `batchId`, `eventType`, and a `data`
object. Supported event types and roles are: `harvested` (farmer),
`collection_center_received` (collection center), `inspection_completed`
(inspector), `warehouse_received` and `storage_checkpoint` (warehouse),
`processing_started` and `processing_completed` (manufacturer), `dispatched`
and `delivered` (transporter or retailer), and `retail_availability`
(retailer). This operation appends immutable history; it does not alter batch
custody or lifecycle state. Those changes remain the responsibility of the
dedicated transition functions.

The Django API event-create route (`POST /api/v1/batches/{batch_code}/events/`)
stores the event and its Fabric transaction intent, then submits
`RecordMilestone`. The event response reports its separate
`blockchain_status`/`blockchain_tx_id`; a successful database write alone is
not commit evidence. Transaction status reconciliation uses the transaction
detail route with `?reconcile=true`; `COMMITTED` is the only verified state.
Events whose submission had no known transaction ID can be retried by their
actor or an administrator with `POST /api/v1/events/{event_id}/submit/`.
Verified inspectors can submit structured reports through
`POST /api/v1/batches/{batch_code}/inspections/`; the API uses
`RecordInspection` and carries the supplied evidence SHA-256 digest.

New batches record the transaction certificate's actor ID and MSP as current
owner; the client supplied `farmerId` is descriptive and cannot override that
identity. Custody handoff is represented by `TransferBatch`: the current actor
must own the batch, and `toActorId` plus `toOrgMsp` are required. Subsequent
custody operations check the certificate actor ID and MSP against
`currentOwner` and `currentOwnerMsp`. The
recipient identity registry and explicit accept/reject handoff are not yet
modeled on-chain.

## Gateway HTTP endpoints

All endpoints except `/health` require the configured bearer token. The
Gateway connects to Fabric using the configured TLS root certificate, TLS
server name, client certificate, signing key, channel, and peer endpoint.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Process health |
| `POST` | `/submit` | Endorse, submit, and wait for commit status |
| `POST` | `/query` | Evaluate a chaincode query |
| `GET` | `/transactions/{tx_id}` | Read the persisted Gateway observation |

Transaction observations are saved atomically to the mounted Gateway data
volume. This survives a Gateway restart. When a transaction is absent or still
pending/unknown in that snapshot, the status route queries Fabric QSCC
`GetTransactionByID` and stores the committed validation result. If QSCC is
unavailable or the transaction is not found, the result remains `UNKNOWN`;
this query-on-demand reconciler supplements the Gateway chaincode event
listener. Valid committed chaincode events update the Gateway observation and
send an authenticated callback to `POST /api/v1/internal/fabric/commit/` using
the Gateway bearer secret. Missing DB intents are retried briefly; the backend
reconciliation command remains the recovery path if the callback window
expires.

## Local deployment boundary

`crypto-config.yaml`, `configtx.yaml`, and Compose files are templates.
`blockchain/network/bootstrap.ps1` automates cryptogen material, channel
creation/join, peer joins, and chaincode lifecycle approval/commit. It still
requires Fabric 3.1 tools and a provisioned orderer admin TLS client
certificate/key. The Compose network has one local development orderer and one
peer per organization; it is not a production HA configuration.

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
| `IssueCertificate` | `IssueCertificateInput` | inspector |
| `RetailBatch` | `RetailBatchInput` | retailer |
| `RecordRetailSale` | `RecordRetailSaleInput` | retailer |
| `GetBatch` | batch ID string | read |
| `GetBatchEvents` | batch ID string | read |
| `GetBatchLineage` | batch ID string | read |
| `GetCertificate` | certificate ID string | read |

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
this is a query-on-demand reconciler, not a background event listener.

## Local deployment boundary

`crypto-config.yaml`, `configtx.yaml`, and Compose files are templates. They do
not include generated MSP/TLS material, a channel block, channel join, or
chaincode lifecycle approvals. Generate/provision those artifacts with the
matching Fabric 3.1 tools and secure credentials before enabling
`FABRIC_MODE`. The Compose network is a single local development orderer and
one peer per organization; it is not a production HA configuration.

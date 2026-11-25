package chaincode

import (
	"encoding/json"
	"fmt"

	"github.com/hyperledger/fabric-contract-api-go/v2/contractapi"
)

var milestoneRoles = map[string][]string{
	"harvested":                  {RoleFarmer},
	"collection_center_received": {RoleCollectionCenter},
	"inspection_completed":       {RoleInspector},
	"warehouse_received":         {RoleWarehouse},
	"storage_checkpoint":         {RoleWarehouse},
	"processing_started":         {RoleManufacturer},
	"processing_completed":       {RoleManufacturer},
	"dispatched":                 {RoleTransporter, RoleRetailer},
	"delivered":                  {RoleTransporter, RoleRetailer},
	"retail_availability":        {RoleRetailer},
}

// RecordMilestone appends an API milestone to the batch's immutable ledger history.
// It does not change custody or lifecycle state; those transitions use the
// dedicated supply-chain transactions.
func (c *AgroVaaniContract) RecordMilestone(ctx contractapi.TransactionContextInterface, inputJSON string) (*BatchEvent, error) {
	var input RecordMilestoneInput
	if err := json.Unmarshal([]byte(inputJSON), &input); err != nil {
		return nil, fmt.Errorf("invalid milestone payload: %w", err)
	}
	roles, ok := milestoneRoles[input.EventType]
	if !ok {
		return nil, fmt.Errorf("unsupported milestone event type %q", input.EventType)
	}
	caller, err := requireRole(ctx, roles...)
	if err != nil {
		return nil, err
	}
	if cached, found, err := checkIdempotency(ctx, input.TxKey); err != nil {
		return nil, err
	} else if found {
		var existing BatchEvent
		if err := json.Unmarshal([]byte(cached), &existing); err != nil {
			return nil, fmt.Errorf("corrupted milestone idempotency result: %w", err)
		}
		return &existing, nil
	}
	if input.BatchID == "" {
		return nil, fmt.Errorf("batchId is required")
	}
	batch, err := getBatch(ctx, input.BatchID)
	if err != nil {
		return nil, err
	}
	data, err := json.Marshal(input.Data)
	if err != nil {
		return nil, fmt.Errorf("encode milestone data: %w", err)
	}
	event, err := createEvent(ctx, batch, input.EventType, caller, string(data))
	if err != nil {
		return nil, err
	}
	if err := putBatch(ctx, batch); err != nil {
		return nil, err
	}
	if err := storeIdempotencyResult(ctx, input.TxKey, event); err != nil {
		return nil, fmt.Errorf("store milestone idempotency result: %w", err)
	}
	return event, nil
}

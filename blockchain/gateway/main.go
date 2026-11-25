package main

import (
	"bytes"
	"context"
	"crypto/subtle"
	"crypto/x509"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/hyperledger/fabric-gateway/pkg/client"
	"github.com/hyperledger/fabric-gateway/pkg/identity"
	peerproto "github.com/hyperledger/fabric-protos-go-apiv2/peer"
	"google.golang.org/grpc"
	"google.golang.org/grpc/credentials"
	"google.golang.org/protobuf/proto"
)

type invocation struct {
	Chaincode string   `json:"chaincode"`
	Function  string   `json:"function"`
	Args      []string `json:"args"`
}

type transactionResult struct {
	TxID    string          `json:"tx_id"`
	Status  string          `json:"status"`
	Outcome string          `json:"outcome"`
	Result  json.RawMessage `json:"result"`
	Error   string          `json:"error,omitempty"`
}

type gatewayService struct {
	conn        *grpc.ClientConn
	gw          *client.Gateway
	channel     string
	token       string
	txStore     string
	chaincode   string
	callbackURL string
	mu          sync.RWMutex
	txs         map[string]transactionResult
}

func required(name string) string {
	value := strings.TrimSpace(os.Getenv(name))
	if value == "" {
		log.Fatalf("%s must be set", name)
	}
	return value
}

func readPrivateKey(path string) (interface{}, error) {
	if info, err := os.Stat(path); err == nil && info.IsDir() {
		matches, err := filepath.Glob(filepath.Join(path, "*"))
		if err != nil {
			return nil, err
		}
		if len(matches) != 1 {
			return nil, fmt.Errorf("expected exactly one signing key in %s, found %d", path, len(matches))
		}
		path = matches[0]
	}
	pemBytes, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	return identity.PrivateKeyFromPEM(pemBytes)
}

func newGatewayService() (*gatewayService, error) {
	address := required("FABRIC_PEER_ENDPOINT")
	tlsCert, err := os.ReadFile(required("FABRIC_TLS_CERT_PATH"))
	if err != nil {
		return nil, fmt.Errorf("read Fabric peer TLS root certificate: %w", err)
	}
	pool := x509.NewCertPool()
	if !pool.AppendCertsFromPEM(tlsCert) {
		return nil, errors.New("Fabric peer TLS certificate contains no valid certificates")
	}
	tlsServerName := required("FABRIC_TLS_SERVER_NAME")
	creds := credentials.NewClientTLSFromCert(pool, tlsServerName)
	conn, err := grpc.NewClient(address, grpc.WithTransportCredentials(creds))
	if err != nil {
		return nil, fmt.Errorf("connect to Fabric peer: %w", err)
	}

	certPEM, err := os.ReadFile(required("FABRIC_CERT_PATH"))
	if err != nil {
		conn.Close()
		return nil, fmt.Errorf("read Fabric client certificate: %w", err)
	}
	cert, err := identity.CertificateFromPEM(certPEM)
	if err != nil {
		conn.Close()
		return nil, fmt.Errorf("parse Fabric client certificate: %w", err)
	}
	id, err := identity.NewX509Identity(required("FABRIC_MSP_ID"), cert)
	if err != nil {
		conn.Close()
		return nil, err
	}
	key, err := readPrivateKey(required("FABRIC_KEY_PATH"))
	if err != nil {
		conn.Close()
		return nil, fmt.Errorf("read Fabric signing key: %w", err)
	}
	sign, err := identity.NewPrivateKeySign(key)
	if err != nil {
		conn.Close()
		return nil, err
	}
	gw, err := client.Connect(id,
		client.WithSign(sign),
		client.WithClientConnection(conn),
		client.WithEndorseTimeout(15*time.Second),
		client.WithSubmitTimeout(15*time.Second),
		client.WithCommitStatusTimeout(30*time.Second),
	)
	if err != nil {
		conn.Close()
		return nil, fmt.Errorf("connect Fabric Gateway client: %w", err)
	}
	service := &gatewayService{
		conn:        conn,
		gw:          gw,
		channel:     required("FABRIC_CHANNEL_NAME"),
		token:       required("FABRIC_GATEWAY_TOKEN"),
		txStore:     envOr("FABRIC_TX_STORE_PATH", "/data/transactions.json"),
		chaincode:   envOr("FABRIC_CHAINCODE_NAME", "cropchain"),
		callbackURL: strings.TrimSpace(os.Getenv("FABRIC_INTERNAL_CALLBACK_URL")),
		txs:         make(map[string]transactionResult),
	}
	if err := service.loadTransactions(); err != nil {
		gw.Close()
		conn.Close()
		return nil, fmt.Errorf("load persisted transaction results: %w", err)
	}
	return service, nil
}

// listenForCommitEvents observes valid committed chaincode events and updates
// both the Gateway's durable projection and the backend transaction record.
func (s *gatewayService) listenForCommitEvents(ctx context.Context) {
	network := s.gw.GetNetwork(s.channel)
	for ctx.Err() == nil {
		events, err := network.ChaincodeEvents(ctx, s.chaincode)
		if err != nil {
			log.Printf("start chaincode event listener: %v", err)
			time.Sleep(2 * time.Second)
			continue
		}
		for event := range events {
			if event == nil || event.TransactionID == "" {
				continue
			}
			payload := json.RawMessage(event.Payload)
			if !json.Valid(payload) {
				payload, _ = json.Marshal(string(event.Payload))
			}
			result := transactionResult{
				TxID: event.TransactionID, Status: "COMMITTED", Outcome: "COMMITTED", Result: payload,
			}
			if err := s.recordTransaction(result); err != nil {
				log.Printf("persist event commit %s: %v", event.TransactionID, err)
				continue
			}
			s.notifyBackendCommit(ctx, event.TransactionID, event.EventName, event.BlockNumber, payload)
		}
		if ctx.Err() == nil {
			log.Printf("chaincode event stream closed; reconnecting")
			time.Sleep(2 * time.Second)
		}
	}
}

func (s *gatewayService) notifyBackendCommit(parent context.Context, txID, eventName string, blockNumber uint64, payload json.RawMessage) {
	if s.callbackURL == "" {
		return
	}
	body, err := json.Marshal(map[string]any{
		"tx_id": txID, "status": "COMMITTED", "outcome": "COMMITTED",
		"event_name": eventName, "block_number": blockNumber, "result": payload,
	})
	if err != nil {
		log.Printf("encode backend commit callback %s: %v", txID, err)
		return
	}
	for attempt := 0; attempt < 5 && parent.Err() == nil; attempt++ {
		ctx, cancel := context.WithTimeout(parent, 5*time.Second)
		request, err := http.NewRequestWithContext(ctx, http.MethodPost, s.callbackURL, bytes.NewReader(body))
		if err == nil {
			request.Header.Set("Content-Type", "application/json")
			request.Header.Set("Authorization", "Bearer "+s.token)
			response, requestErr := http.DefaultClient.Do(request)
			if requestErr == nil {
				response.Body.Close()
				if response.StatusCode >= 200 && response.StatusCode < 300 {
					cancel()
					return
				}
				err = fmt.Errorf("backend callback returned HTTP %d", response.StatusCode)
			} else {
				err = requestErr
			}
		}
		cancel()
		log.Printf("backend commit callback %s attempt %d: %v", txID, attempt+1, err)
		time.Sleep(time.Duration(attempt+1) * time.Second)
	}
}

func envOr(name, fallback string) string {
	if value := strings.TrimSpace(os.Getenv(name)); value != "" {
		return value
	}
	return fallback
}

func (s *gatewayService) loadTransactions() error {
	data, err := os.ReadFile(s.txStore)
	if os.IsNotExist(err) {
		return nil
	}
	if err != nil {
		return err
	}
	if len(data) == 0 {
		return nil
	}
	if err := json.Unmarshal(data, &s.txs); err != nil {
		return fmt.Errorf("invalid transaction store: %w", err)
	}
	return nil
}

func (s *gatewayService) persistTransactionsLocked() error {
	dir := filepath.Dir(s.txStore)
	if err := os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	file, err := os.CreateTemp(dir, ".transactions-*.json")
	if err != nil {
		return err
	}
	tempPath := file.Name()
	defer os.Remove(tempPath)
	if err := file.Chmod(0600); err != nil {
		file.Close()
		return err
	}
	if err := json.NewEncoder(file).Encode(s.txs); err != nil {
		file.Close()
		return err
	}
	if err := file.Sync(); err != nil {
		file.Close()
		return err
	}
	if err := file.Close(); err != nil {
		return err
	}
	return os.Rename(tempPath, s.txStore)
}

func (s *gatewayService) recordTransaction(result transactionResult) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.txs[result.TxID] = result
	return s.persistTransactionsLocked()
}

func writeJSON(w http.ResponseWriter, status int, value any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(value)
}

func (s *gatewayService) authorized(w http.ResponseWriter, r *http.Request) bool {
	expected := "Bearer " + s.token
	if subtle.ConstantTimeCompare([]byte(r.Header.Get("Authorization")), []byte(expected)) == 1 {
		return true
	}
	writeJSON(w, http.StatusUnauthorized, map[string]string{"error": "unauthorized"})
	return false
}

func (s *gatewayService) decode(w http.ResponseWriter, r *http.Request) (invocation, bool) {
	var request invocation
	r.Body = http.MaxBytesReader(w, r.Body, 1<<20)
	if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid request body"})
		return invocation{}, false
	}
	if request.Chaincode == "" || request.Function == "" {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "chaincode and function are required"})
		return invocation{}, false
	}
	return request, true
}

func (s *gatewayService) submit(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost || !s.authorized(w, r) {
		return
	}
	request, ok := s.decode(w, r)
	if !ok {
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 45*time.Second)
	defer cancel()
	contract := s.gw.GetNetwork(s.channel).GetContract(request.Chaincode)
	proposal, err := contract.NewProposal(request.Function, client.WithArguments(request.Args...))
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": err.Error()})
		return
	}
	transaction, err := proposal.EndorseWithContext(ctx)
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": err.Error()})
		return
	}
	resultBytes := transaction.Result()
	txID := transaction.GetTransactionID()
	result := transactionResult{TxID: txID, Status: "PENDING", Outcome: "SUBMITTED"}
	if err := s.recordTransaction(result); err != nil {
		log.Printf("persist pending transaction %s: %v", txID, err)
	}
	commit, err := transaction.SubmitWithContext(ctx)
	if err != nil {
		result.Status = "UNKNOWN"
		result.Error = err.Error()
		if persistErr := s.recordTransaction(result); persistErr != nil {
			log.Printf("persist unknown transaction %s: %v", txID, persistErr)
		}
		writeJSON(w, http.StatusAccepted, result)
		return
	}
	commitStatus, err := commit.StatusWithContext(ctx)
	if err != nil {
		result.Status = "UNKNOWN"
		result.Error = err.Error()
		if persistErr := s.recordTransaction(result); persistErr != nil {
			log.Printf("persist unknown transaction %s: %v", txID, persistErr)
		}
		writeJSON(w, http.StatusAccepted, result)
		return
	}
	if !commitStatus.Successful {
		result.Status = "INVALID"
		result.Outcome = "INVALID"
		result.Error = "Fabric transaction was committed but marked invalid."
		if err := s.recordTransaction(result); err != nil {
			log.Printf("persist invalid transaction %s: %v", txID, err)
		}
		writeJSON(w, http.StatusOK, result)
		return
	}
	var resultPayload json.RawMessage
	if json.Valid(resultBytes) {
		resultPayload = append(json.RawMessage(nil), resultBytes...)
	} else {
		resultPayload, _ = json.Marshal(string(resultBytes))
	}
	response := transactionResult{TxID: txID, Status: "COMMITTED", Outcome: "COMMITTED", Result: resultPayload}
	if err := s.recordTransaction(response); err != nil {
		// The peer has committed, but the local projection could not be stored.
		// Report UNKNOWN so a caller never mistakes the missing projection for
		// durable commit evidence; the tx ID is retained for investigation.
		log.Printf("persist committed transaction %s: %v", txID, err)
		response.Status = "UNKNOWN"
		response.Outcome = "COMMIT_OBSERVED_STORE_FAILED"
		response.Error = "commit observed; local status persistence failed"
		writeJSON(w, http.StatusAccepted, response)
		return
	}
	writeJSON(w, http.StatusOK, response)
}

func (s *gatewayService) query(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost || !s.authorized(w, r) {
		return
	}
	request, ok := s.decode(w, r)
	if !ok {
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 45*time.Second)
	defer cancel()
	result, err := s.gw.GetNetwork(s.channel).GetContract(request.Chaincode).
		EvaluateWithContext(ctx, request.Function, client.WithArguments(request.Args...))
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{"error": err.Error()})
		return
	}
	var decoded any
	if err := json.Unmarshal(result, &decoded); err != nil {
		writeJSON(w, http.StatusOK, string(result))
		return
	}
	writeJSON(w, http.StatusOK, decoded)
}

func (s *gatewayService) transaction(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet || !s.authorized(w, r) {
		return
	}
	txID := strings.TrimPrefix(r.URL.Path, "/transactions/")
	if txID == "" || strings.Contains(txID, "/") {
		writeJSON(w, http.StatusBadRequest, map[string]string{"error": "invalid transaction id"})
		return
	}
	s.mu.RLock()
	result, found := s.txs[txID]
	s.mu.RUnlock()
	if !found || result.Status == "UNKNOWN" || result.Status == "PENDING" || result.Status == "SUBMITTED" {
		ledgerResult, err := s.queryLedgerTransaction(r.Context(), txID)
		if err == nil {
			result = ledgerResult
			if persistErr := s.recordTransaction(result); persistErr != nil {
				log.Printf("persist reconciled transaction %s: %v", txID, persistErr)
			}
		} else {
			result = transactionResult{
				TxID:    txID,
				Status:  "UNKNOWN",
				Outcome: "LEDGER_QUERY_UNAVAILABLE",
				Error:   err.Error(),
			}
		}
	}
	writeJSON(w, http.StatusOK, result)
}

// queryLedgerTransaction uses Fabric's QSCC ledger query to recover a
// transaction status after a Gateway restart or an earlier commit timeout.
// QSCC returns the committed transaction envelope and validation code; errors
// remain UNKNOWN and are never translated into successful commit evidence.
func (s *gatewayService) queryLedgerTransaction(ctx context.Context, txID string) (transactionResult, error) {
	queryCtx, cancel := context.WithTimeout(ctx, 15*time.Second)
	defer cancel()
	data, err := s.gw.GetNetwork(s.channel).GetContract("qscc").EvaluateWithContext(
		queryCtx,
		"GetTransactionByID",
		client.WithArguments(s.channel, txID),
	)
	if err != nil {
		return transactionResult{}, fmt.Errorf("QSCC transaction lookup failed: %w", err)
	}
	var processed peerproto.ProcessedTransaction
	if err := proto.Unmarshal(data, &processed); err != nil {
		return transactionResult{}, fmt.Errorf("decode QSCC transaction result: %w", err)
	}
	result := transactionResult{TxID: txID}
	if processed.ValidationCode == int32(peerproto.TxValidationCode_VALID) {
		result.Status = "COMMITTED"
		result.Outcome = "COMMITTED"
	} else {
		result.Status = "INVALID"
		result.Outcome = "INVALID"
	}
	return result, nil
}

func main() {
	service, err := newGatewayService()
	if err != nil {
		log.Fatal(err)
	}
	defer service.gw.Close()
	defer service.conn.Close()
	listenerCtx, stopListener := context.WithCancel(context.Background())
	defer stopListener()
	go service.listenForCommitEvents(listenerCtx)
	mux := http.NewServeMux()
	mux.HandleFunc("/health", func(w http.ResponseWriter, _ *http.Request) {
		writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	})
	mux.HandleFunc("/submit", service.submit)
	mux.HandleFunc("/query", service.query)
	mux.HandleFunc("/transactions/", service.transaction)
	address := os.Getenv("LISTEN_ADDRESS")
	if address == "" {
		address = ":8081"
	}
	log.Printf("Fabric Gateway HTTP bridge listening on %s", address)
	server := &http.Server{
		Addr:              address,
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
		IdleTimeout:       60 * time.Second,
	}
	log.Fatal(server.ListenAndServe())
}

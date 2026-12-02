"""End-to-end verification script for a live CropChain + Hyperledger Fabric stack.

Prerequisites:
    1. Fabric 3.1 network bootstrapped via `blockchain/network/bootstrap.ps1`.
    2. Fabric Gateway running and healthy at `FABRIC_GATEWAY_URL`.
    3. Django backend running with `FABRIC_MODE=enabled`.
    4. Seeded personas (`python manage.py seed_personas`).

Usage:
    python scripts/verify_fabric_e2e.py
"""

import os
import sys
import requests

API_BASE = os.environ.get("CROPCHAIN_API_BASE", "http://127.0.0.1:8000/api/v1").rstrip("/")
GATEWAY_URL = os.environ.get("FABRIC_GATEWAY_URL", "http://127.0.0.1:8081").rstrip("/")
FARMER_EMAIL = os.environ.get("E2E_FARMER_EMAIL", "farmer@cropchain.example.com")
FARMER_PASSWORD = os.environ.get("E2E_FARMER_PASSWORD", "CropChainDemo!2026")


def fail(message: str) -> None:
    print(f"[FAIL] {message}", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    print(f"1. Checking Fabric Gateway health at {GATEWAY_URL}/health ...")
    try:
        gw = requests.get(f"{GATEWAY_URL}/health", timeout=5)
        gw.raise_for_status()
    except requests.RequestException as exc:
        fail(f"Fabric Gateway is not reachable: {exc}")
    print(f"   Gateway healthy: {gw.text.strip()}")

    print(f"2. Authenticating farmer ({FARMER_EMAIL}) against {API_BASE}/auth/login/ ...")
    login = requests.post(
        f"{API_BASE}/auth/login/",
        json={"email": FARMER_EMAIL, "password": FARMER_PASSWORD},
        timeout=10,
    )
    if not login.ok:
        fail(f"Farmer login failed ({login.status_code}): {login.text}")
    token = login.json().get("access")
    headers = {"Authorization": f"Bearer {token}"}

    print("3. Fetching/creating farmer farm ...")
    farms_resp = requests.get(f"{API_BASE}/farms/?mine=true", headers=headers, timeout=10)
    farms_resp.raise_for_status()
    farms = farms_resp.json()
    if isinstance(farms, dict):
        farms = farms.get("results", [])
    if not farms:
        farm_resp = requests.post(
            f"{API_BASE}/farms/",
            json={"name": "E2E Verification Farm", "region": "Punjab", "country": "India"},
            headers=headers,
            timeout=10,
        )
        farm_resp.raise_for_status()
        farm_id = farm_resp.json()["id"]
    else:
        farm_id = farms[0]["id"]

    print("4. Creating batch (expects CC-YYYY-XXXX + UUID + Fabric tx_id) ...")
    batch_resp = requests.post(
        f"{API_BASE}/batches/",
        json={
            "farm": farm_id,
            "crop_name": "Basmati Rice",
            "variety": "Pusa 1121",
            "quantity": "150.00",
            "unit": "kg",
            "harvest_date": "2026-10-15",
            "is_public": True,
        },
        headers=headers,
        timeout=20,
    )
    if batch_resp.status_code != 201:
        fail(f"Batch creation failed ({batch_resp.status_code}): {batch_resp.text}")
    batch = batch_resp.json()
    batch_code = batch["batch_code"]
    tx_id = (batch.get("blockchain") or {}).get("tx_id")
    print(f"   Created {batch_code} (uuid={batch.get('uuid')}, tx_id={tx_id}, status={batch.get('blockchain', {}).get('status')})")
    if not tx_id:
        fail("No Fabric tx_id returned. Ensure FABRIC_MODE=enabled on backend.")

    print(f"5. Reconciling transaction {tx_id} ...")
    tx_resp = requests.get(
        f"{API_BASE}/transactions/{tx_id}/?reconcile=true",
        headers=headers,
        timeout=15,
    )
    tx_resp.raise_for_status()
    tx_data = tx_resp.json()
    print(f"   Transaction status: {tx_data.get('status')}")
    if tx_data.get("status") != "COMMITTED":
        fail(f"Expected COMMITTED transaction status, got: {tx_data}")

    print(f"6. Querying ledger history for {batch_code} ...")
    hist_resp = requests.get(
        f"{API_BASE}/batches/{batch_code}/history/",
        headers=headers,
        timeout=15,
    )
    hist_resp.raise_for_status()
    print(f"   Ledger events count: {len(hist_resp.json().get('events', []))}")

    print(f"7. Checking public passport at {API_BASE}/public/track/{batch_code}/ ...")
    pub_resp = requests.get(f"{API_BASE}/public/track/{batch_code}/", timeout=10)
    pub_resp.raise_for_status()
    pub_data = pub_resp.json()
    if not pub_data.get("verified"):
        fail(f"Public passport did not report verified=True: {pub_data}")
    print("[PASS] End-to-end Fabric verification succeeded.")


if __name__ == "__main__":
    main()

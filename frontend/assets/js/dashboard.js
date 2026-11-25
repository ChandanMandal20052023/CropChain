import { api, badge, esc, clearSession, fmtDate, CONFIG } from './api.js';
import './app.js';

const rowsBody = document.getElementById('rows');
const statsContainer = document.getElementById('stats');
const whoLabel = document.getElementById('who');
const logoutBtn = document.getElementById('logoutBtn');
const farmSelect = document.getElementById('farmId');
const farmPanel = document.getElementById('farmPanel');
const batchCreatePanel = document.getElementById('create');
const accountNotice = document.getElementById('accountNotice');
const batchDetails = document.getElementById('batchDetails');
let currentUser = null;
let batchesSnapshot = [];
const MILESTONES = [
  ['harvested', 'Harvested'], ['collection_center_received', 'Collection center received'],
  ['inspection_completed', 'Inspection completed'], ['warehouse_received', 'Warehouse received'],
  ['storage_checkpoint', 'Storage checkpoint'], ['processing_started', 'Processing started'],
  ['processing_completed', 'Processing completed'], ['dispatched', 'Dispatched'],
  ['delivered', 'Delivered'], ['retail_availability', 'Retail availability']
];

function ledgerSummary(blockchain = {}) {
  const state = blockchain.status || 'NOT_SUBMITTED';
  return `${badge(state)}${blockchain.tx_id ? ` <small>Tx: ${esc(blockchain.tx_id)}</small>` : ''}`;
}

// Handle Sign Out
if (logoutBtn) {
  logoutBtn.addEventListener('click', async event => {
    event.preventDefault();
    const refresh = sessionStorage.getItem('cc_refresh');
    try {
      if (refresh) await api('/auth/logout/', { method: 'POST', body: { refresh } });
    } catch {
      // Clear the local session even when the backend cannot be reached.
    } finally {
      clearSession();
      window.location.href = 'login.html';
    }
  });
}

/**
 * Initialize Dashboard Data
 */
async function loadDashboard() {
  try {
    // Attempt profile & batch retrieval
    const [me, batchesData, farmsData] = await Promise.all([
      api('/auth/me/').catch(() => api('/me/')),
      api('/batches/?mine=true'),
      api('/farms/?mine=true').catch(() => [])
    ]);

    // Handle both DRF paginated ({ results: [...] }) and flat array responses
    const batches = Array.isArray(batchesData) ? batchesData : batchesData.results || [];
    batchesSnapshot = batches;
    const farms = Array.isArray(farmsData) ? farmsData : farmsData.results || [];
    if (farmSelect) {
      farmSelect.innerHTML = farms.length
        ? farms.map(farm => `<option value="${farm.id}">${esc(farm.name)} (${esc(farm.farm_code)})${farm.is_verified ? '' : ' — awaiting verification'}</option>`).join('')
        : '<option value="">Register a farm before creating a batch</option>';
      farmSelect.disabled = farms.length === 0;
    }

    currentUser = me;
    // Render User Identity
    const displayName = me.full_name || me.name || me.email;
    const displayRole = me.role_label || me.role || 'Participant';
    const displayOrg = me.organization || 'Independent Operator';
    whoLabel.textContent = `${displayName} · ${displayRole} · ${displayOrg}`;
    const verifiedFarmer = me.role === 'farmer' && me.is_verified;
    if (farmPanel) farmPanel.hidden = !verifiedFarmer;
    if (batchCreatePanel) batchCreatePanel.hidden = !verifiedFarmer;
    if (accountNotice && me.is_verified === false) {
      accountNotice.textContent = 'Your account is waiting for administrator verification. You can sign in, but supply-chain operations will be available after approval.';
      accountNotice.classList.remove('hidden');
    }

    // Render Stats
    const totalCount = batches.length;
    const confirmedCount = batches.filter(b => ['COMMITTED', 'CONFIRMED'].includes((b.blockchain?.status || '').toUpperCase())).length;
    const pendingCount = batches.filter(b => ['DRAFT', 'HARVESTED', 'IN_TRANSIT', 'PROCESSING', 'PACKED'].includes((b.status || '').toUpperCase())).length;
    const attentionCount = batches.filter(b => (b.status || '').toUpperCase() === 'RECALLED').length;

    statsContainer.innerHTML = [
      ['Total Batches', totalCount, 'var(--forest)'],
      ['Confirmed on Ledger', confirmedCount, 'var(--green)'],
      ['Pending Milestones', pendingCount, 'var(--info)'],
      ['Attention Required', attentionCount, 'var(--bad)']
    ]
      .map(
        ([title, count, color]) => `
          <div class="stat">
            <b style="color: ${color};">${count}</b>
            <div>${title}</div>
          </div>
        `
      )
      .join('');

    // Render Table Rows
    if (batches.length > 0) {
      rowsBody.innerHTML = batches
        .map(batch => {
          const code = batch.batch_code || `BATCH-${batch.id}`;
          const cropDisplay = batch.variety ? `${esc(batch.crop_name)} (${esc(batch.variety)})` : esc(batch.crop_name);
          const stageDisplay = esc(batch.current_stage || batch.status_label || batch.status);
          const quantityDisplay = `${esc(batch.quantity)} ${esc(batch.unit || 'kg')}`;

          return `
            <tr>
              <td>
                <a href="track.html?batch=${encodeURIComponent(code)}" style="color: var(--forest); font-weight: 600;">
                  ${esc(code)} &rarr;
                </a>
              </td>
              <td>${cropDisplay}</td>
              <td>${quantityDisplay}</td>
              <td>${stageDisplay}</td>
              <td>${ledgerSummary(batch.blockchain)}</td>
              <td><button type="button" class="btn btn-outline batch-open" data-batch="${esc(code)}" style="padding:6px 10px">Details</button></td>
            </tr>
          `;
        })
        .join('');
    } else {
      rowsBody.innerHTML = `
        <tr>
          <td colspan="6" class="state">No batches recorded yet. Submit your first harvest batch below.</td>
        </tr>
      `;
    }
  } catch (err) {
    if (err.status === 401) {
      window.location.href = 'login.html';
      return;
    }
    rowsBody.innerHTML = `
      <tr>
        <td colspan="6">
          <div class="err" role="alert">${esc(err.message)}</div>
        </td>
      </tr>
    `;
  }
}

/**
 * Handle Batch Creation
 */
const batchForm = document.getElementById('batchForm');
if (batchForm) {
  batchForm.addEventListener('submit', async event => {
    event.preventDefault();
    const msgBox = document.getElementById('msg');
    msgBox.innerHTML = '';

    const qty = parseFloat(batchForm.quantity.value);
    if (!(qty > 0)) {
      msgBox.innerHTML = '<div class="err">Quantity must be greater than zero.</div>';
      return;
    }

    const payload = {
      farm: Number(batchForm.farmId.value),
      crop_name: batchForm.crop.value.trim(),
      variety: batchForm.variety.value.trim(),
      quantity: qty,
      unit: 'kg',
      harvest_date: batchForm.harvest.value,
      description: batchForm.description.value.trim(),
      is_public: true
    };

    if (!payload.farm) {
      msgBox.innerHTML = '<div class="err">Register a farm before creating a batch.</div>';
      return;
    }

    try {
      const result = await api('/batches/', {
        method: 'POST',
        body: payload
      });

      const newCode = result.batch_code || 'newly created batch';
      const chain = result.blockchain || {};
      const ledgerMessage = chain.status === 'COMMITTED'
        ? `Committed on Fabric (${chain.tx_id}).`
        : chain.status === 'FAILED' || chain.status === 'INVALID'
          ? `Saved in CropChain; Fabric status is ${chain.status.toLowerCase()}.`
          : `Saved in CropChain; Fabric status is ${chain.status || 'not submitted'}.`;
      msgBox.innerHTML = `
        <div style="background: var(--mint); color: var(--green); padding: 12px 16px; border-radius: 10px; font-weight: 500;">
          ✓ Successfully registered <b>${esc(newCode)}</b>. Status is Draft. ${esc(ledgerMessage)}
        </div>
      `;
      batchForm.reset();
      loadDashboard();
    } catch (err) {
      msgBox.innerHTML = `<div class="err" role="alert">${esc(err.message)}</div>`;
    }
  });
}

rowsBody?.addEventListener('click', event => {
  const button = event.target.closest('.batch-open');
  if (button) openBatch(button.dataset.batch);
});

async function openBatch(code) {
  batchDetails.hidden = false;
  batchDetails.innerHTML = `<p class="state">Loading ${esc(code)}…</p>`;
  try {
    const batch = batchesSnapshot.find(item => item.batch_code === code);
    const [events, inspections, history, transaction] = await Promise.all([
      api(`/batches/${encodeURIComponent(code)}/events/`).catch(() => []),
      api(`/batches/${encodeURIComponent(code)}/inspections/`).catch(() => []),
      api(`/batches/${encodeURIComponent(code)}/history/`).catch(error => ({ error: error.message, events: [] })),
      batch?.blockchain?.tx_id
        ? api(`/transactions/${encodeURIComponent(batch.blockchain.tx_id)}/?reconcile=true`).catch(error => ({ ...batch.blockchain, error: error.message }))
        : Promise.resolve(batch?.blockchain || { status: 'NOT_SUBMITTED' })
    ]);
    const eventList = Array.isArray(events) ? events : events.results || [];
    const inspectionList = Array.isArray(inspections) ? inspections : inspections.results || [];
    const role = currentUser?.role;
    const canRecord = currentUser?.is_verified && (role === 'farmer' || ['supplier','warehouse','transporter','processor','inspector','retailer','admin'].includes(role));
    const eventForm = canRecord ? `
      <form class="milestone-form" data-batch="${esc(code)}">
        <h3>Record a milestone</h3><div class="grid2">
          <label>Milestone<select name="event_type" required>${MILESTONES.map(([value,label]) => `<option value="${value}">${label}</option>`).join('')}</select></label>
          <label>Occurred at<input type="datetime-local" name="occurred_at"></label>
          <label>Quantity (optional)<input type="number" min="0.01" step="0.01" name="quantity"></label>
          <label>Unit<select name="unit"><option value="">Select when quantity is entered</option><option value="kg">kg</option><option value="tonne">tonne</option><option value="piece">piece</option><option value="litre">litre</option><option value="crate">crate</option></select></label>
          <label>Notes<textarea name="notes" rows="2"></textarea></label>
        </div><button class="btn btn-primary" type="submit">Save milestone</button><div class="form-msg"></div>
      </form>` : '';
    const inspectionForm = currentUser?.is_verified && (role === 'inspector' || role === 'admin') ? `
      <form class="inspection-form" data-batch="${esc(code)}"><h3>Record quality inspection</h3><div class="grid2">
        <label>Inspection type<input name="inspection_type" required maxlength="100" placeholder="Moisture test"></label>
        <label>Result<select name="result" required><option value="PASSED">Passed</option><option value="FAILED">Failed</option><option value="CONDITIONAL">Conditional</option></select></label>
        <label>Evidence SHA-256 (optional)<input name="evidence_hash" minlength="64" maxlength="64" pattern="[a-fA-F0-9]{64}"></label>
        <label>Details<textarea name="details" rows="2"></textarea></label>
      </div><button class="btn btn-primary" type="submit">Save inspection</button><div class="form-msg"></div></form>` : '';
    batchDetails.innerHTML = `
      <div style="display:flex;justify-content:space-between;gap:12px;align-items:center"><div><div class="eyebrow">Batch details</div><h2>${esc(code)}</h2></div><button type="button" class="btn btn-outline" id="closeDetails">Close</button></div>
      <p><a target="_blank" rel="noopener" href="track.html?batch=${encodeURIComponent(code)}">Open public passport</a></p>
      <p>Batch anchor: ${ledgerSummary(transaction)}${transaction.error ? ` <span>${esc(transaction.error)}</span>` : ''}</p>
      <img alt="QR code for ${esc(code)} public passport" width="150" height="150" src="${CONFIG.API_BASE}/public/track/${encodeURIComponent(code)}/qr/" onerror="this.hidden=true">
      <h3>Recorded milestones</h3>${eventList.length ? `<ul>${eventList.map(item => `<li><b>${esc(item.event_type_label || item.event_type)}</b> — ${fmtDate(item.occurred_at)} ${ledgerSummary({status:item.blockchain_status,tx_id:item.blockchain_tx_id})}</li>`).join('')}</ul>` : '<p class="state">No milestones recorded.</p>'}
      <h3>Inspections</h3>${inspectionList.length ? `<ul>${inspectionList.map(item => `<li><b>${esc(item.inspection_type)}:</b> ${esc(item.result)} ${ledgerSummary({status:item.blockchain_status,tx_id:item.blockchain_tx_id})}</li>`).join('')}</ul>` : '<p class="state">No inspections recorded.</p>'}
      ${history.error ? `<p class="state">Ledger history unavailable: ${esc(history.error)}</p>` : `<h3>Ledger history</h3><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(history.events || [], null, 2))}</pre>`}
      ${eventForm}${inspectionForm}`;
    document.getElementById('closeDetails')?.addEventListener('click', () => { batchDetails.hidden = true; });
  } catch (error) {
    batchDetails.innerHTML = `<div class="err">${esc(error.message)}</div>`;
  }
}

batchDetails?.addEventListener('submit', async event => {
  const form = event.target;
  if (!form.matches('.milestone-form, .inspection-form')) return;
  event.preventDefault();
  const message = form.querySelector('.form-msg');
  const data = Object.fromEntries(new FormData(form).entries());
  for (const key of Object.keys(data)) if (data[key] === '') delete data[key];
  if (!data.quantity) delete data.unit;
  if (data.occurred_at) data.occurred_at = new Date(data.occurred_at).toISOString();
  const milestone = form.matches('.milestone-form');
  try {
    const path = milestone ? `/batches/${encodeURIComponent(form.dataset.batch)}/events/` : `/batches/${encodeURIComponent(form.dataset.batch)}/inspections/`;
    const result = await api(path, {method:'POST', body:data});
    message.innerHTML = `<p>${milestone ? 'Milestone' : 'Inspection'} saved. Ledger: ${ledgerSummary({status:result.blockchain_status,tx_id:result.blockchain_tx_id})}</p>`;
    await openBatch(form.dataset.batch);
  } catch (error) { message.innerHTML = `<div class="err">${esc(error.message)}</div>`; }
});

const farmForm = document.getElementById('farmForm');
if (farmForm) {
  farmForm.addEventListener('submit', async event => {
    event.preventDefault();
    const farmMsg = document.getElementById('farmMsg');
    const size = farmForm.size_hectares.value;
    const payload = {
      name: farmForm.elements.namedItem('name').value.trim(),
      region: farmForm.region.value.trim(),
      district: farmForm.district.value.trim(),
      village: farmForm.village.value.trim(),
      country: farmForm.country.value.trim(),
      ...(size ? { size_hectares: Number(size) } : {})
    };
    farmMsg.innerHTML = '';
    try {
      const farm = await api('/farms/', { method: 'POST', body: payload });
      farmMsg.innerHTML = `<div style="color:var(--green)">Farm ${esc(farm.farm_code)} saved.</div>`;
      farmForm.reset();
      farmForm.country.value = 'India';
      await loadDashboard();
    } catch (err) {
      farmMsg.innerHTML = `<div class="err" role="alert">${esc(err.message)}</div>`;
    }
  });
}

// Initial invocation
loadDashboard();


import { api, badge, esc, clearSession, fmtDate, CONFIG } from './api.js';
import './app.js';

const rowsBody = document.getElementById('rows');
const statsContainer = document.getElementById('stats');
const whoLabel = document.getElementById('who');
const roleBadgeContainer = document.getElementById('roleBadgeContainer');
const logoutBtn = document.getElementById('logoutBtn');
const farmSelect = document.getElementById('farmId');
const farmPanel = document.getElementById('farmPanel');
const batchCreatePanel = document.getElementById('create');
const accountNotice = document.getElementById('accountNotice');
const batchDetails = document.getElementById('batchDetails');
const batchSearch = document.getElementById('batchSearch');
const stageFilter = document.getElementById('stageFilter');
const ledgerFilter = document.getElementById('ledgerFilter');
const filteredBatchCount = document.getElementById('filteredBatchCount');
const navCreateBatch = document.getElementById('navCreateBatch');
const navFarmPanel = document.getElementById('navFarmPanel');
const btnAddBatch = document.getElementById('btnAddBatch');

let currentUser = null;
let batchesSnapshot = [];

const MILESTONES = [
  ['harvested', '🌱 Harvested'],
  ['collection_center_received', '📥 Collection center received'],
  ['inspection_completed', '🔬 Inspection completed'],
  ['warehouse_received', '📦 Warehouse received'],
  ['storage_checkpoint', '❄️ Storage checkpoint'],
  ['processing_started', '🏭 Processing started'],
  ['processing_completed', '✅ Processing completed'],
  ['dispatched', '🚚 Dispatched'],
  ['delivered', '📍 Delivered'],
  ['retail_availability', '🏪 Retail availability']
];

function showToast(text, duration = 3000) {
  const toast = document.createElement('div');
  toast.className = 'toast';
  toast.innerHTML = `<span>✓</span> <span>${esc(text)}</span>`;
  document.body.appendChild(toast);
  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transition = 'opacity 0.3s ease';
    setTimeout(() => toast.remove(), 300);
  }, duration);
}

async function copyToClipboard(text, button) {
  try {
    await navigator.clipboard.writeText(text);
    if (button) {
      const originalText = button.innerHTML;
      button.innerHTML = '✓ Copied';
      button.classList.add('copied');
      setTimeout(() => {
        button.innerHTML = originalText;
        button.classList.remove('copied');
      }, 2000);
    }
    showToast(`Copied "${text}" to clipboard`);
  } catch {
    showToast(`Copied: ${text}`);
  }
}

function ledgerSummary(blockchain = {}) {
  const state = blockchain.status || 'NOT_SUBMITTED';
  const tx = blockchain.tx_id;
  return `${badge(state)}${tx ? ` <small style="display:block;margin-top:2px;font-family:monospace;color:var(--forest)">Tx: ${esc(tx.slice(0, 16))}…</small>` : ''}`;
}

// Handle Sign Out
if (logoutBtn) {
  logoutBtn.addEventListener('click', async event => {
    event.preventDefault();
    const refresh = sessionStorage.getItem('cc_refresh');
    try {
      if (refresh) await api('/auth/logout/', { method: 'POST', body: { refresh } });
    } catch {
      // Clear local session even when backend is unreachable.
    } finally {
      clearSession();
      window.location.href = 'login.html';
    }
  });
}

/**
 * Filter and render table rows based on search and dropdown filters
 */
function filterAndRenderBatches() {
  const query = (batchSearch?.value || '').toLowerCase().trim();
  const stageVal = (stageFilter?.value || '').toUpperCase();
  const ledgerVal = (ledgerFilter?.value || '').toUpperCase();

  const filtered = batchesSnapshot.filter(batch => {
    const code = (batch.batch_code || `BATCH-${batch.id}`).toLowerCase();
    const uuidStr = (batch.uuid || '').toLowerCase();
    const crop = (batch.crop_name || '').toLowerCase();
    const variety = (batch.variety || '').toLowerCase();
    const currentStage = (batch.current_stage || batch.status || '').toUpperCase();
    const ledgerStatus = (batch.blockchain?.status || 'NOT_SUBMITTED').toUpperCase();

    const matchesQuery = !query || code.includes(query) || uuidStr.includes(query) || crop.includes(query) || variety.includes(query);
    const matchesStage = !stageVal || currentStage.includes(stageVal);
    const matchesLedger = !ledgerVal || (
      ledgerVal === 'COMMITTED' ? ['COMMITTED', 'CONFIRMED'].includes(ledgerStatus) :
      ledgerVal === 'FAILED' ? ['FAILED', 'INVALID'].includes(ledgerStatus) :
      ledgerStatus === ledgerVal
    );

    return matchesQuery && matchesStage && matchesLedger;
  });

  if (filteredBatchCount) {
    filteredBatchCount.textContent = `Showing ${filtered.length} of ${batchesSnapshot.length}`;
  }
  renderTableRows(filtered);
}

function renderTableRows(batches) {
  if (!rowsBody) return;
  if (batches.length > 0) {
    rowsBody.innerHTML = batches
      .map(batch => {
        const code = batch.batch_code || `BATCH-${batch.id}`;
        const cropDisplay = batch.variety ? `${esc(batch.crop_name)} (${esc(batch.variety)})` : esc(batch.crop_name);
        const stageDisplay = esc(batch.current_stage || batch.status_label || batch.status || 'Draft');
        const quantityDisplay = `${esc(batch.quantity)} ${esc(batch.unit || 'kg')}`;

        return `
          <tr>
            <td>
              <a href="track.html?batch=${encodeURIComponent(code)}" style="color: var(--forest); font-weight: 600;">
                ${esc(code)} &rarr;
              </a>
            </td>
            <td><b>${cropDisplay}</b></td>
            <td>${quantityDisplay}</td>
            <td><span class="chip" style="font-size:12px;padding:3px 10px">${stageDisplay}</span></td>
            <td>${ledgerSummary(batch.blockchain)}</td>
            <td>
              <button type="button" class="btn btn-outline batch-open" data-batch="${esc(code)}" style="padding:6px 12px;font-size:13px">
                Details
              </button>
            </td>
          </tr>
        `;
      })
      .join('');
  } else {
    rowsBody.innerHTML = `
      <tr>
        <td colspan="6" class="state">
          ${batchesSnapshot.length ? 'No batches match your filter query.' : 'No batches recorded yet.'}
        </td>
      </tr>
    `;
  }
}

// Attach search & filter listeners
batchSearch?.addEventListener('input', filterAndRenderBatches);
stageFilter?.addEventListener('change', filterAndRenderBatches);
ledgerFilter?.addEventListener('change', filterAndRenderBatches);

/**
 * Initialize Dashboard Data
 */
async function loadDashboard() {
  try {
    const me = await api('/auth/me/').catch(() => api('/me/'));
    currentUser = me;

    // Fetch batches: role-based visibility
    const batchesPromise = me.role === 'farmer' ? api('/batches/?mine=true') : api('/batches/');
    const farmsPromise = api('/farms/?mine=true').catch(() => []);

    const [batchesData, farmsData] = await Promise.all([batchesPromise, farmsPromise]);

    const batches = Array.isArray(batchesData) ? batchesData : batchesData.results || [];
    batchesSnapshot = batches;
    const farms = Array.isArray(farmsData) ? farmsData : farmsData.results || [];

    if (farmSelect) {
      farmSelect.innerHTML = farms.length
        ? farms.map(farm => `<option value="${farm.id}">${esc(farm.name)} (${esc(farm.farm_code)})${farm.is_verified ? '' : ' — awaiting verification'}</option>`).join('')
        : '<option value="">Register a farm before creating a batch</option>';
      farmSelect.disabled = farms.length === 0;
    }

    // Render User Identity & Role Badge
    const displayName = me.full_name || me.name || me.email;
    const displayRole = me.role_label || me.role || 'Participant';
    const displayOrg = me.organization || 'Independent Operator';
    whoLabel.textContent = `${displayName} · ${displayOrg}`;

    if (roleBadgeContainer) {
      const roleKey = (me.role || 'farmer').toLowerCase();
      roleBadgeContainer.innerHTML = `<span class="role-badge role-${roleKey}">${esc(displayRole)}</span>`;
    }

    // Role-based capabilities
    const isFarmer = me.role === 'farmer' && me.is_verified;
    const isAdmin = me.role === 'admin';
    const canCreateBatch = isFarmer || isAdmin;

    if (navCreateBatch) navCreateBatch.hidden = !canCreateBatch;
    if (btnAddBatch) btnAddBatch.hidden = !canCreateBatch;
    if (navFarmPanel) navFarmPanel.hidden = !isFarmer;
    if (farmPanel) farmPanel.hidden = !isFarmer;
    if (batchCreatePanel) batchCreatePanel.hidden = !canCreateBatch;

    if (accountNotice && me.is_verified === false) {
      accountNotice.textContent = 'Your account is pending administrator verification. You can review batches and public passports; operational milestones will be unlocked after verification.';
      accountNotice.classList.remove('hidden');
    }

    // Render Stats
    const totalCount = batches.length;
    const confirmedCount = batches.filter(b => ['COMMITTED', 'CONFIRMED'].includes((b.blockchain?.status || '').toUpperCase())).length;
    const pendingCount = batches.filter(b => ['DRAFT', 'HARVESTED', 'IN_TRANSIT', 'PROCESSING', 'PACKED', 'COLLECTION'].includes((b.status || b.current_stage || '').toUpperCase())).length;
    const attentionCount = batches.filter(b => (b.status || '').toUpperCase() === 'RECALLED').length;

    statsContainer.innerHTML = [
      ['Total Batches', totalCount, 'var(--forest)'],
      ['Confirmed on Ledger', confirmedCount, 'var(--green)'],
      ['Active in Pipeline', pendingCount, 'var(--info)'],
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

    filterAndRenderBatches();
  } catch (err) {
    if (err.status === 401) {
      window.location.href = 'login.html';
      return;
    }
    if (rowsBody) {
      rowsBody.innerHTML = `
        <tr>
          <td colspan="6">
            <div class="err" role="alert">${esc(err.message)}</div>
          </td>
        </tr>
      `;
    }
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
      msgBox.innerHTML = '<div class="err">Please register or select a farm before creating a batch.</div>';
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
        : `Ledger anchor status: ${chain.status || 'NOT_SUBMITTED'}.`;

      msgBox.innerHTML = `
        <div style="background: var(--mint); color: var(--green); padding: 12px 16px; border-radius: 10px; font-weight: 500;">
          ✓ Successfully registered <b>${esc(newCode)}</b>. ${esc(ledgerMessage)}
        </div>
      `;
      batchForm.reset();
      showToast(`Batch ${newCode} registered successfully`);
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
  batchDetails.innerHTML = `<p class="state">Loading details for <b>${esc(code)}</b>…</p>`;
  batchDetails.scrollIntoView({ behavior: 'smooth', block: 'start' });

  try {
    const batch = batchesSnapshot.find(item => item.batch_code === code) || {};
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
    const canRecord = currentUser?.is_verified && (role === 'farmer' || ['supplier', 'warehouse', 'transporter', 'processor', 'inspector', 'retailer', 'admin'].includes(role));

    const eventForm = canRecord ? `
      <div style="background: #fdfbf7; border: 1px solid var(--line); border-radius: 12px; padding: 20px; margin-top: 24px;">
        <h3 style="margin-top:0;font-size:18px;color:var(--forest)">Record Milestone Update</h3>
        <form class="milestone-form" data-batch="${esc(code)}">
          <div class="grid2">
            <div>
              <label>Milestone Type *</label>
              <select name="event_type" required>
                ${MILESTONES.map(([value, label]) => `<option value="${value}">${label}</option>`).join('')}
              </select>
            </div>
            <div>
              <label>Timestamp</label>
              <input type="datetime-local" name="occurred_at">
            </div>
            <div>
              <label>Quantity (optional)</label>
              <input type="number" min="0.01" step="0.01" name="quantity" placeholder="e.g. 450">
            </div>
            <div>
              <label>Unit</label>
              <select name="unit">
                <option value="">Select unit</option>
                <option value="kg">kg</option>
                <option value="tonne">tonne</option>
                <option value="piece">piece</option>
                <option value="litre">litre</option>
                <option value="crate">crate</option>
              </select>
            </div>
            <div style="grid-column: 1 / -1;">
              <label>Operational Notes</label>
              <textarea name="notes" rows="2" placeholder="e.g. Temperature checked at 18°C, container #CC-44 sealed"></textarea>
            </div>
          </div>
          <button class="btn btn-primary" type="submit" style="margin-top: 14px;">Save Milestone</button>
          <div class="form-msg" style="margin-top: 10px;"></div>
        </form>
      </div>` : '';

    const inspectionForm = currentUser?.is_verified && (role === 'inspector' || role === 'admin') ? `
      <div style="background: #f0f8f2; border: 1px solid rgba(62,155,79,0.3); border-radius: 12px; padding: 20px; margin-top: 24px;">
        <h3 style="margin-top:0;font-size:18px;color:var(--forest)">Quality Inspection Certificate</h3>
        <form class="inspection-form" data-batch="${esc(code)}">
          <div class="grid2">
            <div>
              <label>Inspection Standard *</label>
              <input name="inspection_type" required maxlength="100" placeholder="e.g. Moisture analysis / ISO 22000">
            </div>
            <div>
              <label>Evaluation Result *</label>
              <select name="result" required>
                <option value="PASSED">Passed</option>
                <option value="FAILED">Failed</option>
                <option value="CONDITIONAL">Conditional</option>
              </select>
            </div>
            <div>
              <label>Cryptographic Hash (SHA-256)</label>
              <input name="evidence_hash" minlength="64" maxlength="64" pattern="[a-fA-F0-9]{64}" placeholder="64-character hex hash">
            </div>
            <div>
              <label>Inspection Notes</label>
              <textarea name="details" rows="2" placeholder="e.g. Moisture content 11.8%, zero foreign impurities detected"></textarea>
            </div>
          </div>
          <button class="btn btn-primary" type="submit" style="margin-top: 14px;">Certify Quality</button>
          <div class="form-msg" style="margin-top: 10px;"></div>
        </form>
      </div>` : '';

    const txId = transaction.tx_id || batch.blockchain?.tx_id || '';

    batchDetails.innerHTML = `
      <div style="display:flex;justify-content:space-between;gap:12px;align-items:center;margin-bottom:16px;">
        <div>
          <div class="eyebrow">Batch Provenance Inspection</div>
          <h2 style="margin:2px 0 0;font-size:24px;color:var(--forest);display:flex;align-items:center;gap:10px;">
            ${esc(code)}
            <button class="btn-copy" data-copy="${esc(code)}" type="button">📋 Copy Code</button>
          </h2>
        </div>
        <button type="button" class="btn btn-outline" id="closeDetails" style="padding:6px 14px;font-size:13px;">✕ Close</button>
      </div>

      <div class="details-card">
        <div class="details-grid">
          <div class="details-item">
            <small>Crop & Botanical Variety</small>
            <b>${esc(batch.crop_name || 'Crop')} ${batch.variety ? `(${esc(batch.variety)})` : ''}</b>
          </div>
          <div class="details-item">
            <small>Harvest Quantity</small>
            <b>${esc(batch.quantity || '0')} ${esc(batch.unit || 'kg')}</b>
          </div>
          <div class="details-item">
            <small>Current Stage</small>
            <b>${esc(batch.current_stage || batch.status || 'Draft')}</b>
          </div>
          <div class="details-item">
            <small>Ledger State</small>
            <div>${ledgerSummary(transaction)}</div>
          </div>
        </div>
        ${batch.uuid ? `
          <div style="margin-top: 14px; font-size: 13px; color: var(--mute); display:flex; align-items:center; gap:8px; flex-wrap:wrap;">
            <span>Database UUID:</span>
            <code style="background:#fbf9f4;border:1px solid var(--line);color:var(--ink);padding:2px 6px;border-radius:4px;font-size:12px;">${esc(batch.uuid)}</code>
            <button class="btn-copy" data-copy="${esc(batch.uuid)}" type="button">📋 Copy UUID</button>
          </div>
        ` : ''}
        ${txId ? `
          <div style="margin-top: 14px; font-size: 13px; color: var(--mute); display:flex; align-items:center; gap:8px;">
            <span>Transaction ID:</span>
            <code style="background:var(--mint);color:var(--forest);padding:2px 6px;border-radius:4px;font-size:12px;">${esc(txId)}</code>
            <button class="btn-copy" data-copy="${esc(txId)}" type="button">📋 Copy Tx</button>
          </div>
        ` : ''}
      </div>

      <div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin:16px 0;">
        <a class="btn btn-outline" target="_blank" rel="noopener" href="track.html?batch=${encodeURIComponent(code)}" style="font-size:13px;padding:8px 16px;">
          🔗 Open Public Passport &rarr;
        </a>
      </div>

      <h3 style="font-size:18px;color:var(--forest);margin:24px 0 12px">Recorded Milestone Trail</h3>
      ${eventList.length ? `
        <ul style="list-style:none;padding:0;margin:0 0 20px;">
          ${eventList.map(item => `
            <li style="padding:10px 14px;border:1px solid var(--line);border-radius:10px;margin-bottom:8px;background:var(--white);display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
              <div>
                <b>${esc(item.event_type_label || item.event_type)}</b>
                <span style="color:var(--mute);font-size:13px;margin-left:8px;">${fmtDate(item.occurred_at)}</span>
                ${item.notes ? `<div style="font-size:13px;color:var(--mute);margin-top:3px;">${esc(item.notes)}</div>` : ''}
              </div>
              <div>${ledgerSummary({ status: item.blockchain_status, tx_id: item.blockchain_tx_id })}</div>
            </li>
          `).join('')}
        </ul>
      ` : '<p class="state" style="padding:16px 0">No milestones recorded yet.</p>'}

      <h3 style="font-size:18px;color:var(--forest);margin:24px 0 12px">Quality Lab Certificates</h3>
      ${inspectionList.length ? `
        <ul style="list-style:none;padding:0;margin:0 0 20px;">
          ${inspectionList.map(item => `
            <li style="padding:10px 14px;border:1px solid var(--line);border-radius:10px;margin-bottom:8px;background:var(--white);display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
              <div>
                <b>${esc(item.inspection_type)}:</b>
                <span class="chip" style="font-size:12px;padding:2px 8px;margin-left:6px">${esc(item.result)}</span>
                ${item.details ? `<div style="font-size:13px;color:var(--mute);margin-top:3px;">${esc(item.details)}</div>` : ''}
              </div>
              <div>${ledgerSummary({ status: item.blockchain_status, tx_id: item.blockchain_tx_id })}</div>
            </li>
          `).join('')}
        </ul>
      ` : '<p class="state" style="padding:16px 0">No quality inspections recorded.</p>'}

      ${eventForm}
      ${inspectionForm}
    `;

    document.getElementById('closeDetails')?.addEventListener('click', () => {
      batchDetails.hidden = true;
    });
  } catch (error) {
    batchDetails.innerHTML = `<div class="err">${esc(error.message)}</div>`;
  }
}

// Copy button delegate in details
batchDetails?.addEventListener('click', event => {
  const btn = event.target.closest('.btn-copy');
  if (btn && btn.dataset.copy) {
    copyToClipboard(btn.dataset.copy, btn);
  }
});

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
    const path = milestone
      ? `/batches/${encodeURIComponent(form.dataset.batch)}/events/`
      : `/batches/${encodeURIComponent(form.dataset.batch)}/inspections/`;
    const result = await api(path, { method: 'POST', body: data });
    message.innerHTML = `
      <div style="background:var(--mint);color:var(--forest);padding:10px 14px;border-radius:8px;font-size:13px;margin-top:8px">
        ✓ ${milestone ? 'Milestone' : 'Inspection certificate'} saved successfully.
      </div>
    `;
    showToast(`${milestone ? 'Milestone' : 'Inspection'} recorded!`);
    await openBatch(form.dataset.batch);
    loadDashboard();
  } catch (error) {
    message.innerHTML = `<div class="err">${esc(error.message)}</div>`;
  }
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
      farmMsg.innerHTML = `<div style="color:var(--green)">✓ Farm <b>${esc(farm.farm_code)}</b> registered successfully.</div>`;
      farmForm.reset();
      farmForm.country.value = 'India';
      showToast(`Farm ${farm.farm_code} created`);
      await loadDashboard();
    } catch (err) {
      farmMsg.innerHTML = `<div class="err" role="alert">${esc(err.message)}</div>`;
    }
  });
}

// Initial invocation
loadDashboard();

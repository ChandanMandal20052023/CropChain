import { api, badge, esc, fmtDate } from './api.js';
import './app.js';
import { attachQrScanner } from './qr-scanner.js';

const resultContainer = document.getElementById('result');
const codeInput = document.getElementById('code');
const form = document.getElementById('trackForm');

const initialBatchCode = new URLSearchParams(window.location.search).get('batch');
if (initialBatchCode && codeInput) {
  codeInput.value = initialBatchCode;
  fetchAndRenderPassport(initialBatchCode);
}

// Click listener for sample batch chips
document.addEventListener('click', event => {
  const chip = event.target.closest('.sample-chip');
  if (chip && chip.dataset.batch) {
    const batch = chip.dataset.batch;
    if (codeInput) codeInput.value = batch;
    const newUrl = `${window.location.pathname}?batch=${encodeURIComponent(batch)}`;
    window.history.pushState({ path: newUrl }, '', newUrl);
    fetchAndRenderPassport(batch);
  }
});

if (form) {
  form.addEventListener('submit', event => {
    event.preventDefault();
    const code = codeInput?.value.trim();
    if (!code) return;
    const newUrl = `${window.location.pathname}?batch=${encodeURIComponent(code)}`;
    window.history.pushState({ path: newUrl }, '', newUrl);
    fetchAndRenderPassport(code);
  });
}

attachQrScanner({
  buttonId: 'startScanner',
  panelId: 'scannerPanel',
  videoId: 'scannerVideo',
  statusId: 'scannerStatus',
  stopId: 'stopScanner',
  onBatch: batch => {
    if (codeInput) codeInput.value = batch;
    const newUrl = `${window.location.pathname}?batch=${encodeURIComponent(batch)}`;
    window.history.pushState({ path: newUrl }, '', newUrl);
    fetchAndRenderPassport(batch);
  }
});

function getEventIcon(type) {
  const t = (type || '').toLowerCase();
  if (t.includes('harvest')) return '🌱';
  if (t.includes('collection')) return '📥';
  if (t.includes('inspect') || t.includes('test') || t.includes('quality')) return '🔬';
  if (t.includes('warehouse') || t.includes('storage') || t.includes('vault')) return '📦';
  if (t.includes('process')) return '🏭';
  if (t.includes('dispatch') || t.includes('transit') || t.includes('deliver')) return '🚚';
  if (t.includes('retail') || t.includes('supermarket') || t.includes('shelf')) return '🏪';
  return '📍';
}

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

async function copyText(text, btn) {
  try {
    await navigator.clipboard.writeText(text);
    if (btn) {
      const orig = btn.innerHTML;
      btn.innerHTML = '✓ Copied!';
      btn.classList.add('copied');
      setTimeout(() => {
        btn.innerHTML = orig;
        btn.classList.remove('copied');
      }, 2000);
    }
    showToast(`Copied to clipboard`);
  } catch {
    showToast(`Copied: ${text}`);
  }
}

async function fetchAndRenderPassport(batchCode) {
  if (!batchCode) {
    resultContainer.innerHTML = '<div class="state">Please enter a valid batch code.</div>';
    return;
  }

  resultContainer.innerHTML = `<div class="state">Verifying blockchain provenance for <b>${esc(batchCode)}</b>…</div>`;
  try {
    const passport = await api(`/public/track/${encodeURIComponent(batchCode)}/`, { auth: false });
    const events = passport.public_events || passport.events || [];
    const eventsList = events.map(event => {
      const eventStatus = event.blockchain_status || event.status || 'pending';
      const txId = event.blockchain_tx_id || event.tx_id;
      const eventLabel = event.event_type_label || event.event_type || 'Supply-chain event';
      const icon = getEventIcon(eventLabel);
      return `
        <li class="${esc(eventStatus.toLowerCase())}">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
            <b style="display:flex;align-items:center;gap:6px">
              <span>${icon}</span>
              <span>${esc(eventLabel)}</span>
            </b>
            ${badge(eventStatus)}
          </div>
          <small>${esc(event.actor_org || 'Supply-chain participant')} · ${fmtDate(event.occurred_at || event.event_time)}</small>
          ${txId ? `
            <div style="display:flex;align-items:center;gap:6px;margin-top:4px;">
              <small style="font-family:monospace;color:var(--forest)">Tx: ${esc(txId)}</small>
              <button class="btn-copy" type="button" data-copy="${esc(txId)}" style="padding:1px 6px;font-size:11px">Copy</button>
            </div>
          ` : ''}
        </li>`;
    }).join('');

    const productInfo = passport.product;
    const product = typeof productInfo === 'string'
      ? productInfo
      : `${productInfo?.name || passport.crop_name || 'Product'}${productInfo?.variety || passport.variety ? ` (${productInfo?.variety || passport.variety})` : ''}`;
    const originInfo = passport.origin;
    const origin = typeof originInfo === 'string'
      ? originInfo
      : [originInfo?.name || passport.farm?.name, originInfo?.district || passport.farm?.district, originInfo?.region || passport.farm?.region, originInfo?.country].filter(Boolean).join(', ') || 'Origin details unavailable';
    const verification = passport.verification?.status || passport.status_label || (passport.verified ? 'COMMITTED' : 'NOT_SUBMITTED');
    const verificationTx = passport.verification?.tx_id;

    resultContainer.innerHTML = `
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:16px;margin-bottom:8px;flex-wrap:wrap;">
          <div>
            <div class="eyebrow">Verified Farm-to-Fork Provenance</div>
            <h2 style="font-size:26px;margin:4px 0 0;color:var(--forest)">${esc(product)}</h2>
          </div>
          <div style="display:flex;align-items:center;gap:10px;">
            ${badge(verification)}
            <button id="shareBtn" type="button" class="btn-copy" style="padding:6px 12px;font-size:13px">
              🔗 Share Passport
            </button>
          </div>
        </div>

        <div class="details-grid" style="margin: 16px 0 20px;">
          <div class="details-item">
            <small>Batch Code</small>
            <div style="display:flex;align-items:center;gap:6px">
              <b>${esc(passport.batch_code)}</b>
              <button class="btn-copy" type="button" data-copy="${esc(passport.batch_code)}" style="padding:2px 6px;font-size:11px">Copy</button>
            </div>
          </div>
          <div class="details-item">
            <small>Farm Origin</small>
            <b>${esc(origin)}</b>
          </div>
          ${passport.quantity ? `
            <div class="details-item">
              <small>Quantity</small>
              <b>${esc(passport.quantity)} ${esc(passport.unit || '')}</b>
            </div>
          ` : ''}
          <div class="details-item">
            <small>Consensus Ledger</small>
            <b>Hyperledger Fabric</b>
          </div>
          ${passport.uuid ? `
            <div class="details-item" style="grid-column: 1 / -1;">
              <small>Database UUID</small>
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                <code style="font-family:monospace;font-size:12px;color:var(--forest)">${esc(passport.uuid)}</code>
                <button class="btn-copy" type="button" data-copy="${esc(passport.uuid)}" style="padding:2px 6px;font-size:11px">Copy</button>
              </div>
            </div>
          ` : ''}
        </div>

        <hr style="border:0;border-top:1px solid var(--line);margin:20px 0">

        <h3 style="font-size:18px;margin:0 0 16px;color:var(--forest)">Supply Chain Milestone Audit Trail</h3>
        ${eventsList ? `<ol class="timeline">${eventsList}</ol>` : '<p class="state">No public supply-chain events have been recorded yet.</p>'}

        <div style="background:#fbf9f4;border:1px dashed var(--line);border-radius:12px;padding:14px 18px;margin-top:24px;font-size:13px;color:var(--mute)">
          <b>Ledger Verification State:</b> ${esc(verification)}${verificationTx ? ` · Anchor Tx: <code style="font-family:monospace;color:var(--forest)">${esc(verificationTx)}</code>` : ''}. Cryptographically anchored in Hyperledger Fabric consensus.
        </div>

        <div style="display:flex;align-items:center;gap:18px;margin-top:20px;padding:16px;background:var(--mint);border-radius:12px;flex-wrap:wrap;">
          <img alt="QR code for ${esc(passport.batch_code)} public passport" width="100" height="100" style="border-radius:8px;background:white;padding:4px" src="${apiUrl(`/public/track/${encodeURIComponent(passport.batch_code)}/qr/`)}" onerror="this.hidden=true">
          <div>
            <b style="display:block;color:var(--forest);font-size:15px">Verified Product Passport QR</b>
            <p style="margin:4px 0 0;font-size:13px;color:var(--mute)">Consumers can scan this code from standard camera apps to review this immutable farm-to-fork journey.</p>
          </div>
        </div>
      </div>`;

    document.getElementById('shareBtn')?.addEventListener('click', event => {
      copyText(window.location.href, event.currentTarget);
    });

  } catch (err) {
    resultContainer.innerHTML = `<div class="err" role="alert"><strong>Batch lookup error:</strong> ${esc(err.message)}</div>`;
  }
}

resultContainer?.addEventListener('click', event => {
  const btn = event.target.closest('.btn-copy');
  if (btn && btn.dataset.copy) {
    copyText(btn.dataset.copy, btn);
  }
});

function apiUrl(path) {
  return `${window.CROPCHAIN_API_BASE || 'http://127.0.0.1:8000/api/v1'}${path}`;
}

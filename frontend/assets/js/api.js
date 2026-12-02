/**
 * CropChain API Client & State Helper
 * Supports live Django REST Framework API communication and zero-config demo mode.
 */

export const CONFIG = {
  // Override in the page before loading this module when using another host.
  API_BASE: (window.CROPCHAIN_API_BASE || 'http://127.0.0.1:8000/api/v1').replace(/\/$/, ''),
  DEMO_MODE: window.CROPCHAIN_DEMO_MODE === true
};

// Built-in demonstration mock state
const DEMO = {
  me: {
    id: 1,
    name: 'Demo Farmer',
    email: 'farmer@example.com',
    role: 'farmer',
    role_label: 'Farmer / Grower',
    organization: 'Green Valley Organic Co-op',
    is_verified: true
  },
  batches: [
    {
      id: 1,
      batch_code: 'CC-2026-00123',
      crop_name: 'Basmati Rice',
      variety: 'Pusa 1121',
      quantity: 450,
      unit: 'kg',
      current_stage: 'Warehouse',
      status: 'CONFIRMED',
      status_label: 'Confirmed',
      created_at: '2026-10-10T08:00:00Z'
    },
    {
      id: 2,
      batch_code: 'CC-2026-00124',
      crop_name: 'Wheat',
      variety: 'Sharbati Gold',
      quantity: 800,
      unit: 'kg',
      current_stage: 'Collection Center',
      status: 'PENDING',
      status_label: 'Pending',
      created_at: '2026-10-14T09:30:00Z'
    },
    {
      id: 3,
      batch_code: 'CC-2026-00125',
      crop_name: 'Mustard Seeds',
      variety: 'Brassica Pusa',
      quantity: 300,
      unit: 'kg',
      current_stage: 'Farm',
      status: 'FAILED',
      status_label: 'Needs Attention',
      created_at: '2026-10-18T11:15:00Z'
    }
  ],
  farms: [{ id: 1, farm_code: 'FARM-DEMO01', name: 'Green Valley Organic Farm', is_verified: true }],
  passport: {
    batch_code: 'CC-2026-00123',
    product: 'Basmati Rice (Pusa 1121)',
    origin: 'Green Valley Organic Farm, Majitha, Punjab',
    verification: 'CONFIRMED',
    quantity: '450 kg',
    events: [
      {
        event_type: 'Harvested & Anchored',
        actor_org: 'Green Valley Organic Co-op',
        event_time: '2026-10-10T08:00:00+05:30',
        status: 'CONFIRMED',
        tx_id: 'tx_0x9f18a24c8e71b'
      },
      {
        event_type: 'Collection Center Intake & Grading',
        actor_org: 'Majitha Regional Aggregator',
        event_time: '2026-10-12T11:15:00+05:30',
        status: 'CONFIRMED',
        tx_id: 'tx_0x4b72e19d3f56a'
      },
      {
        event_type: 'Cold Storage Vault Received',
        actor_org: 'Amritsar Central Agro-Logistics',
        event_time: '2026-10-17T10:30:00+05:30',
        status: 'CONFIRMED',
        tx_id: 'tx_0x82c14f09a12e8'
      },
      {
        event_type: 'Quality Inspection & Moisture Testing',
        actor_org: 'AgroQACert Labs (Moisture: 12.1%, Grade A)',
        event_time: '2026-10-20T14:00:00+05:30',
        status: 'CONFIRMED',
        tx_id: 'tx_0x61a8f902c4b7d'
      },
      {
        event_type: 'Retail Supermarket Distribution',
        actor_org: 'NatureBasket Supermarkets, New Delhi',
        event_time: '2026-10-25T09:00:00+05:30',
        status: 'PENDING',
        tx_id: null
      }
    ]
  }
};

const DEMO_PERSONAS = {
  admin: ['Administrator', 'admin', 'CropChain Demo Admin'],
  farmer: ['Farmer', 'farmer', 'Green Valley Farm'],
  supplier: ['Collection Center', 'supplier', 'Central Collection Center'],
  warehouse: ['Warehouse', 'warehouse', 'Northside Warehouse'],
  transporter: ['Transporter', 'transporter', 'Harvest Logistics'],
  processor: ['Processing Unit', 'processor', 'Harvest Foods'],
  inspector: ['Quality Inspector', 'inspector', 'CropChain Quality Lab'],
  retailer: ['Distribution', 'retailer', 'Fresh Market'],
  consumer: ['Consumer', 'consumer', '']
};

export class ApiError extends Error {
  constructor(message, status = 0, body = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
  }
}

let refreshInFlight = null;

export function clearSession() {
  sessionStorage.removeItem('cc_token');
  sessionStorage.removeItem('cc_refresh');
  sessionStorage.removeItem('cc_user');
}

function messageFromError(data, fallback) {
  if (typeof data?.detail === 'string') return data.detail;
  if (typeof data?.message === 'string') return data.message;
  if (data && typeof data === 'object') {
    const messages = Object.entries(data).flatMap(([field, errors]) => {
      const list = Array.isArray(errors) ? errors : [errors];
      return list.map(error => `${field}: ${typeof error === 'string' ? error : JSON.stringify(error)}`);
    });
    if (messages.length) return messages.join(' ');
  }
  return fallback;
}

async function request(path, { method = 'GET', body, auth = true, token = null } = {}) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const headers = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const bearer = token || (auth ? sessionStorage.getItem('cc_token') : null);
  if (bearer) headers.Authorization = `Bearer ${bearer}`;
  let response;
  try {
    response = await fetch(`${CONFIG.API_BASE}${normalizedPath}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body)
    });
  } catch {
    throw new ApiError('Cannot connect to the backend. Check that Django is running.', 0);
  }
  let data = null;
  if (response.status !== 204) {
    const contentType = response.headers.get('content-type') || '';
    if (contentType.includes('json')) {
      try { data = await response.json(); } catch { data = null; }
    } else {
      try { data = await response.text(); } catch { data = null; }
    }
  }
  if (!response.ok) {
    throw new ApiError(messageFromError(data, `Request failed with status ${response.status}.`), response.status, data);
  }
  return data;
}

async function refreshAccessToken() {
  if (refreshInFlight) return refreshInFlight;
  const refresh = sessionStorage.getItem('cc_refresh');
  if (!refresh) {
    clearSession();
    return null;
  }
  refreshInFlight = request('/auth/refresh/', {
    method: 'POST', auth: false, body: { refresh }
  }).then(data => {
    if (!data?.access) throw new ApiError('Session refresh returned no access token.', 401);
    sessionStorage.setItem('cc_token', data.access);
    if (data.refresh) sessionStorage.setItem('cc_refresh', data.refresh);
    return data.access;
  }).catch(() => {
    clearSession();
    return null;
  }).finally(() => { refreshInFlight = null; });
  return refreshInFlight;
}

/**
 * Universal API Request Handler
 */
export async function api(path, { method = 'GET', body, auth = true } = {}) {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  // Use simulation in demo mode
  if (CONFIG.DEMO_MODE) {
    return simulateDemo(normalizedPath, method, body);
  }
  let data;
  try {
    data = await request(path, { method, body, auth });
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401 || !auth) throw error;
    const newToken = await refreshAccessToken();
    if (!newToken) throw error;
    return request(path, { method, body, auth, token: newToken });
  }
  return data;
}

/**
 * Demo Mode API Mock Handler
 */
function simulateDemo(path, method, body) {
  return new Promise((resolve, reject) => {
    setTimeout(() => {
      // Authentication
      if (path.startsWith('/auth/login')) {
        const email = String(body?.email || 'farmer@cropchain.example.com').trim().toLowerCase();
        const [roleLabel, role, organization] = DEMO_PERSONAS[email.split('@')[0]] || DEMO_PERSONAS.farmer;
        const user = {
          ...DEMO.me,
          email,
          name: `${roleLabel} Demo`,
          role,
          role_label: roleLabel,
          organization,
          is_verified: true
        };
        return resolve({
          access: 'demo-jwt-access-token',
          refresh: 'demo-jwt-refresh-token',
          token: 'demo-jwt-access-token',
          user
        });
      }
      if (path.startsWith('/auth/register')) {
        const roleLabels = {
          consumer: 'Consumer', farmer: 'Farmer', supplier: 'Collection Center',
          warehouse: 'Warehouse', transporter: 'Transporter',
          processor: 'Processing Unit', inspector: 'Quality Inspector', retailer: 'Distribution'
        };
        const user = {
          ...DEMO.me,
          email: body.email,
          name: `${body.first_name || ''} ${body.last_name || ''}`.trim() || body.email,
          role: body.role || 'consumer',
          role_label: roleLabels[body.role] || 'Consumer',
          organization: body.organization || '',
          is_verified: body.role === 'consumer'
        };
        sessionStorage.setItem('cc_user', JSON.stringify(user));
        return resolve({ access: 'demo-jwt-access-token', refresh: 'demo-jwt-refresh-token', user });
      }
      if (path.startsWith('/auth/roles')) return resolve([
        { value: 'consumer', label: 'Consumer', self_assignable: true },
        { value: 'farmer', label: 'Farmer', self_assignable: true },
        { value: 'supplier', label: 'Collection Center', self_assignable: true },
        { value: 'warehouse', label: 'Warehouse', self_assignable: true },
        { value: 'transporter', label: 'Transporter', self_assignable: true },
        { value: 'processor', label: 'Processing Unit', self_assignable: true },
        { value: 'inspector', label: 'Quality Inspector', self_assignable: true },
        { value: 'retailer', label: 'Distribution', self_assignable: true }
      ]);
      if (path.startsWith('/auth/refresh')) return resolve({ access: 'demo-jwt-access-token' });
      if (path.startsWith('/auth/logout')) return resolve(null);

      const eventRoute = path.match(/^\/batches\/([^/]+)\/events\/$/);
      if (eventRoute) {
        if (!DEMO.events) DEMO.events = [];
        if (method === 'POST') {
          const saved = { id: Date.now(), ...body, batch_code: decodeURIComponent(eventRoute[1]), blockchain_status: 'NOT_SUBMITTED', occurred_at: body.occurred_at || new Date().toISOString() };
          DEMO.events.unshift(saved);
          return resolve(saved);
        }
        return resolve(DEMO.events.filter(item => item.batch_code === decodeURIComponent(eventRoute[1])));
      }

      const inspectionRoute = path.match(/^\/batches\/([^/]+)\/inspections\/$/);
      if (inspectionRoute) {
        if (!DEMO.inspections) DEMO.inspections = [];
        if (method === 'POST') {
          const saved = { id: Date.now(), ...body, batch_code: decodeURIComponent(inspectionRoute[1]), blockchain_status: 'NOT_SUBMITTED' };
          DEMO.inspections.unshift(saved);
          return resolve(saved);
        }
        return resolve(DEMO.inspections.filter(item => item.batch_code === decodeURIComponent(inspectionRoute[1])));
      }
      if (/^\/batches\/[^/]+\/history\/$/.test(path)) return resolve({ events: [], lineage: [], error: null });

      // User profile
      if (path.startsWith('/auth/me') || path === '/me/') {
        try { return resolve(JSON.parse(sessionStorage.getItem('cc_user')) || DEMO.me); }
        catch { return resolve(DEMO.me); }
      }

      // Batch listing
      if (path === '/batches/' || path === '/batches' || path.startsWith('/batches/?')) {
        if (method === 'POST') {
          const digits = String(Math.floor(Math.random() * 10000)).padStart(4, '0');
          const batchUuid = typeof crypto !== 'undefined' && crypto.randomUUID
            ? crypto.randomUUID()
            : `demo-${Date.now()}-${digits}`;
          const newBatch = {
            id: DEMO.batches.length + 1,
            uuid: batchUuid,
            batch_code: `CC-${new Date().getFullYear()}-${digits}`,
            crop_name: body.crop_name || 'Crop',
            quantity: body.quantity || 100,
            unit: body.unit || 'kg',
            current_stage: 'Farm',
            status: 'PENDING',
            status_label: 'Pending'
          };
          DEMO.batches.unshift(newBatch);
          return resolve(newBatch);
        }
        return resolve(DEMO.batches);
      }

      if (path.startsWith('/farms/')) {
        if (method === 'POST') {
          const farm = { id: DEMO.farms.length + 1, farm_code: `FARM-DEMO${String(DEMO.farms.length + 1).padStart(2, '0')}`, name: body.name, is_verified: false };
          DEMO.farms.push(farm);
          return resolve(farm);
        }
        return resolve(DEMO.farms);
      }

      // Public track
      if (path.startsWith('/public/track/')) {
        const parts = path.split('/');
        const code = decodeURIComponent(parts[3] || '').trim().toUpperCase();
        if (code === DEMO.passport.batch_code || code === 'CC-2026-00123') {
        return resolve({
          ...DEMO.passport,
          crop_name: 'Basmati Rice',
          variety: 'Pusa 1121',
          farm: { name: 'Green Valley Organic Farm', region: 'Punjab', district: 'Majitha' },
          verified: true,
          public_events: DEMO.passport.events.map(event => ({
            event_type_label: event.event_type,
            occurred_at: event.event_time,
            blockchain_status: event.status.toLowerCase(),
            blockchain_tx_id: event.tx_id
          }))
        });
        }
        return reject(new ApiError(`Batch with code "${code}" not found. Try demo code "CC-2026-00123".`, 404));
      }

      resolve({});
    }, 250);
  });
}

/**
 * Utility Helpers
 */
export const esc = s =>
  String(s ?? '').replace(
    /[&<>"']/g,
    c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])
  );

const STATUS_MAP = {
  COMMITTED: ['confirmed', 'Committed on Ledger'],
  CONFIRMED: ['confirmed', 'Confirmed on Ledger'],
  SUBMITTED: ['pending', 'Submitted to Ledger'],
  NOT_SUBMITTED: ['pending', 'Not Submitted'],
  INVALID: ['failed', 'Invalid on Ledger'],
  UNKNOWN: ['attention', 'Ledger Status Unknown'],
  OFF_CHAIN: ['pending', 'Off-chain only'],
  off_chain: ['pending', 'Off-chain only'],
  PENDING: ['pending', 'Pending Confirmation'],
  FAILED: ['failed', 'Verification Failed'],
  ATTENTION: ['attention', 'Needs Attention'],
  HARVESTED: ['confirmed', 'Harvested'],
  IN_TRANSIT: ['pending', 'In Transit'],
  PACKED: ['confirmed', 'Packed'],
  DRAFT: ['pending', 'Draft'],
  PROCESSING: ['pending', 'Processing'],
  DELIVERED: ['confirmed', 'Delivered'],
  SOLD: ['confirmed', 'Sold'],
  RECALLED: ['failed', 'Recalled']
};

export const badge = s => {
  const [cssClass, label] = STATUS_MAP[String(s).toUpperCase()] || ['attention', s || 'Unknown'];
  return `<span class="badge ${cssClass}">${esc(label)}</span>`;
};

export const fmtDate = iso => {
  if (!iso) return 'Date unspecified';
  try {
    return new Date(iso).toLocaleString('en-IN', {
      dateStyle: 'medium',
      timeStyle: 'short'
    });
  } catch {
    return iso;
  }
};


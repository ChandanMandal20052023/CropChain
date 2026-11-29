import { api, clearSession, CONFIG } from './api.js';
import './app.js';

const form = document.getElementById('loginForm');
const errBox = document.getElementById('err');
const personaPanel = document.getElementById('personaLogin');
const personaSelect = document.getElementById('personaSelect');
const usePersonaButton = document.getElementById('usePersona');

const LOCAL_PERSONAS = [
  ['farmer', '🌾 Farmer · Green Valley Farm'],
  ['admin', '🏢 Administrator · Platform Operations'],
  ['supplier', '📥 Collection Center · Majitha Regional'],
  ['warehouse', '📦 Warehouse · Amritsar Logistics'],
  ['transporter', '🚚 Transporter · AgroFleet Logistics'],
  ['processor', '🏭 Processing Unit · Punjab Milling Hub'],
  ['inspector', '🔬 Quality Inspector · AgroQACert Labs'],
  ['retailer', '🏪 Retailer · NatureBasket Supermarkets'],
  ['consumer', '👤 Consumer · Public Visitor']
];
const PERSONA_PASSWORD = 'CropChainDemo!2026';

const isLocalOrDemo = ['localhost', '127.0.0.1', ''].includes(window.location.hostname) || CONFIG.DEMO_MODE;

if (isLocalOrDemo && personaPanel && personaSelect) {
  personaSelect.innerHTML = LOCAL_PERSONAS.map(([role, label]) =>
    `<option value="${role}">${label}</option>`
  ).join('');
  personaPanel.classList.remove('hidden');

  const fillPersona = () => {
    const role = personaSelect.value;
    form.email.value = `${role}@cropchain.example.com`;
    form.password.value = PERSONA_PASSWORD;
  };

  usePersonaButton?.addEventListener('click', () => {
    fillPersona();
    form.querySelector('button[type="submit"]')?.focus();
  });

  personaSelect.addEventListener('change', fillPersona);
}

// Password toggle helper
const togglePasswordBtn = document.getElementById('togglePassword');
const passwordInput = document.getElementById('password');
if (togglePasswordBtn && passwordInput) {
  togglePasswordBtn.addEventListener('click', () => {
    const isPass = passwordInput.type === 'password';
    passwordInput.type = isPass ? 'text' : 'password';
    togglePasswordBtn.textContent = isPass ? '🔒' : '👁️';
    togglePasswordBtn.setAttribute('aria-label', isPass ? 'Hide password' : 'Show password');
  });
}

if (form) {
  form.addEventListener('submit', async event => {
    event.preventDefault();
    errBox.classList.add('hidden');
    errBox.textContent = '';
    clearSession();

    const submitBtn = form.querySelector('button[type="submit"]');
    const originalText = submitBtn.textContent;
    submitBtn.disabled = true;
    submitBtn.textContent = 'Signing in…';

    try {
      const response = await api('/auth/login/', {
        method: 'POST',
        auth: false,
        body: {
          email: form.email.value.trim(),
          password: form.password.value
        }
      });

      // Support both Django SimpleJWT ('access') and demo token ('token')
      const token = response.access || response.token;
      if (!token) throw new Error('The server did not return an access token. Please try again.');
      sessionStorage.setItem('cc_token', token);
      if (response.refresh) sessionStorage.setItem('cc_refresh', response.refresh);
      
      // Store user summary if provided
      if (response.user) {
        sessionStorage.setItem('cc_user', JSON.stringify(response.user));
      }

      window.location.href = 'dashboard.html';
    } catch (err) {
      errBox.textContent = err.message || 'Authentication failed. Please verify your credentials.';
      errBox.classList.remove('hidden');
      submitBtn.disabled = false;
      submitBtn.textContent = originalText;
    }
  });
}


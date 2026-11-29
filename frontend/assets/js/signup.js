import { api, clearSession, esc } from './api.js';
import './app.js';

const form = document.getElementById('signupForm');
const roleSelect = document.getElementById('role');
const errorBox = document.getElementById('signupError');
const messageBox = document.getElementById('signupMessage');

const FALLBACK_ROLES = [
  ['farmer', 'Farmer'], ['supplier', 'Collection Center'],
  ['warehouse', 'Warehouse'], ['processor', 'Processing Unit'], ['retailer', 'Distribution']
];

const ACCOUNT_TYPE_VALUES = new Set(['farmer', 'supplier', 'warehouse', 'processor', 'retailer']);

async function loadRoles() {
  try {
    const roles = await api('/auth/roles/', { auth: false });
    const options = roles.filter(role => role.self_assignable && ACCOUNT_TYPE_VALUES.has(role.value));
    if (options.length) {
      roleSelect.innerHTML = options.map(role => `<option value="${esc(role.value)}">${esc(role.label)}</option>`).join('');
      roleSelect.value = 'farmer';
      roleSelect.disabled = false;
      return;
    }
  } catch {
    // Keep the known public roles available if the role-list endpoint is offline.
  }
  roleSelect.innerHTML = FALLBACK_ROLES.map(([value, label]) => `<option value="${value}">${label}</option>`).join('');
  roleSelect.value = 'farmer';
  roleSelect.disabled = false;
}

// Live password match feedback
const passInput = document.getElementById('signupPassword');
const confirmInput = document.getElementById('passwordConfirm');
const matchHint = document.getElementById('passwordMatchHint');

function checkPasswordMatch() {
  if (!confirmInput.value) {
    if (matchHint) matchHint.textContent = '';
    return;
  }
  if (passInput.value === confirmInput.value) {
    if (matchHint) {
      matchHint.textContent = '✓ Passwords match';
      matchHint.style.color = 'var(--green)';
    }
  } else {
    if (matchHint) {
      matchHint.textContent = '✗ Passwords do not match';
      matchHint.style.color = 'var(--bad)';
    }
  }
}

passInput?.addEventListener('input', checkPasswordMatch);
confirmInput?.addEventListener('input', checkPasswordMatch);

// Password visibility toggles
document.querySelectorAll('.toggle-signup-pass').forEach(btn => {
  btn.addEventListener('click', () => {
    const targetId = btn.dataset.target;
    const input = document.getElementById(targetId);
    if (!input) return;
    const isPass = input.type === 'password';
    input.type = isPass ? 'text' : 'password';
    btn.textContent = isPass ? '🔒' : '👁️';
  });
});

form?.addEventListener('submit', async event => {
  event.preventDefault();
  errorBox.classList.add('hidden');
  messageBox.classList.add('hidden');
  errorBox.textContent = '';
  messageBox.innerHTML = '';

  if (form.password.value !== form.password_confirm.value) {
    errorBox.textContent = 'The passwords do not match.';
    errorBox.classList.remove('hidden');
    return;
  }

  const button = form.querySelector('button[type="submit"]');
  const originalLabel = button.textContent;
  button.disabled = true;
  button.textContent = 'Creating account…';
  clearSession();

  try {
    const response = await api('/auth/register/', {
      method: 'POST',
      auth: false,
      body: {
        email: form.email.value.trim(),
        password: form.password.value,
        password_confirm: form.password_confirm.value,
        first_name: form.first_name.value.trim(),
        last_name: form.last_name.value.trim(),
        role: form.role.value,
        phone: form.phone.value.trim(),
        organization: form.organization.value.trim()
      }
    });

    if (!response.access || !response.refresh) {
      throw new Error('Account was created, but the server did not return a sign-in session. Please sign in.');
    }
    sessionStorage.setItem('cc_token', response.access);
    sessionStorage.setItem('cc_refresh', response.refresh);
    if (response.user) sessionStorage.setItem('cc_user', JSON.stringify(response.user));

    const pending = response.user?.is_verified === false;
    messageBox.innerHTML = `
      <div style="background:var(--mint);color:var(--forest);padding:14px 16px;border-radius:10px;margin-top:14px">
        <b>Account created.</b> ${pending ? 'Your supply-chain account is waiting for administrator verification. You can sign in now; operational tools will be available after approval.' : 'You are signed in.'}
        <div style="margin-top:12px"><a class="btn btn-primary" href="dashboard.html">Continue to dashboard</a></div>
      </div>`;
    messageBox.classList.remove('hidden');
    form.reset();
    roleSelect.value = 'farmer';
  } catch (error) {
    errorBox.textContent = error.message || 'Account registration failed.';
    errorBox.classList.remove('hidden');
  } finally {
    button.disabled = false;
    button.textContent = originalLabel;
  }
});

loadRoles();

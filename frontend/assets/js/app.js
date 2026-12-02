import { CONFIG } from './api.js';
import { attachQrScanner } from './qr-scanner.js';

const isDashboard = window.location.pathname.endsWith('/pages/dashboard.html');
if (isDashboard && !CONFIG.DEMO_MODE && !sessionStorage.getItem('cc_token')) {
  window.location.replace('login.html');
}

// Banner display in demo mode
if (CONFIG.DEMO_MODE) {
  const banner = document.createElement('div');
  banner.className = 'demo-banner';
  banner.innerHTML = `
    <strong>Demo Mode Active:</strong> Displaying simulated supply-chain data.
    To connect to the live Django backend, set <code>DEMO_MODE = false</code> in <code>assets/js/api.js</code>.
  `;
  document.body.prepend(banner);
}

// Global quick tracking form handler
const trackForm = document.getElementById('trackForm');
if (trackForm && !window.location.pathname.endsWith('/pages/track.html')) {
  trackForm.addEventListener('submit', event => {
    event.preventDefault();
    const input = trackForm.querySelector('#code');
    const code = input ? input.value.trim() : '';
    if (code) {
      // Handle both root index.html and pages/* pathing
      const targetUrl = window.location.pathname.includes('/pages/')
        ? `track.html?batch=${encodeURIComponent(code)}`
        : `pages/track.html?batch=${encodeURIComponent(code)}`;
      window.location.href = targetUrl;
    }
  });
}

attachQrScanner({
  buttonId: 'homeStartScanner',
  panelId: 'homeScannerPanel',
  videoId: 'homeScannerVideo',
  statusId: 'homeScannerStatus',
  stopId: 'homeStopScanner',
  onBatch: batch => {
    window.location.href = `pages/track.html?batch=${encodeURIComponent(batch)}`;
  }
});


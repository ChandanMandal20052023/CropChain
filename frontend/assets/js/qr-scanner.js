const BATCH_CODE = /^CC-\d{4}-\d{4,5}$/i;

function parseBatchCode(value) {
  const scanned = String(value || '').trim();
  if (BATCH_CODE.test(scanned)) return scanned.toUpperCase();

  try {
    const url = new URL(scanned);
    const batch = url.searchParams.get('batch');
    if (batch && /(?:^|\/)track\.html$/i.test(url.pathname) && BATCH_CODE.test(batch)) {
      return batch.toUpperCase();
    }
  } catch { /* Unsupported QR payload. */ }
  return null;
}

export function attachQrScanner({ buttonId, panelId, videoId, statusId, stopId, onBatch }) {
  const button = document.getElementById(buttonId);
  const panel = document.getElementById(panelId);
  const video = document.getElementById(videoId);
  const status = document.getElementById(statusId);
  const stopButton = document.getElementById(stopId);
  if (!button || !panel || !video || !status) return () => {};

  let stream = null;
  let scanner = null;
  let active = false;
  let detectionPending = false;

  function stop() {
    active = false;
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null;
    scanner?.stop();
    scanner?.destroy();
    scanner = null;
    video.srcObject = null;
    panel.hidden = true;
    button.disabled = false;
  }

  function found(value) {
    const batch = parseBatchCode(value);
    if (!batch) {
      status.textContent = 'This is not a CropChain product QR code. Try another code or enter a batch ID above.';
      return;
    }
    stop();
    onBatch(batch);
  }

  async function detectFrames(detector) {
    if (!active) return;
    if (!detectionPending && video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
      detectionPending = true;
      try {
        const results = await detector.detect(video);
        if (results.length) found(results[0].rawValue);
      } catch {
        status.textContent = 'QR not readable yet. Hold the code steady inside the camera view.';
      } finally {
        detectionPending = false;
      }
    }
    if (active) window.setTimeout(() => detectFrames(detector), 180);
  }

  button.addEventListener('click', async () => {
    panel.hidden = false;
    button.disabled = true;
    status.textContent = 'Requesting camera access…';

    if (!navigator.mediaDevices?.getUserMedia) {
      status.textContent = 'Camera access needs HTTPS or localhost. Open the site at http://localhost:8080 and allow camera access.';
      button.disabled = false;
      return;
    }

    try {
      // Use the native detector where available. Requesting camera access
      // directly from the tap avoids losing browser user activation.
      if ('BarcodeDetector' in window) {
        const detector = new BarcodeDetector({ formats: ['qr_code'] });
        stream = await navigator.mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: { ideal: 'environment' } }
        });
        video.srcObject = stream;
        await video.play();
        active = true;
        status.textContent = 'Point your camera at a CropChain product QR code.';
        detectFrames(detector);
        return;
      }

      // Fallback decoder for browsers without BarcodeDetector.
      if (!window.QrScanner) throw new Error('QR decoder did not load. Check your internet connection and reload the page.');
      window.QrScanner.WORKER_PATH = 'https://cdn.jsdelivr.net/npm/qr-scanner@1.4.2/qr-scanner-worker.min.js';
      scanner = new window.QrScanner(video, result => found(typeof result === 'string' ? result : result?.data), {
        preferredCamera: 'environment',
        maxScansPerSecond: 10,
        highlightScanRegion: true,
        highlightCodeOutline: true
      });
      await scanner.start();
      status.textContent = 'Point your camera at a CropChain product QR code.';
    } catch (error) {
      stop();
      panel.hidden = false;
      status.textContent = error.name === 'NotAllowedError'
        ? 'Camera permission was denied. Allow camera access in your browser site settings, then try again.'
        : error.name === 'NotFoundError'
          ? 'No camera was found on this device.'
          : error.message || 'Could not open the camera. Check that another app is not using it.';
    }
  });

  stopButton?.addEventListener('click', stop);
  window.addEventListener('pagehide', stop);
  return stop;
}

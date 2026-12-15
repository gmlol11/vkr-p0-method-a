const statusNotice = document.querySelector('[data-payment-status]');

async function checkPaymentStatus() {
  try {
    const response = await fetch(statusNotice.dataset.paymentStatus, { cache: 'no-store' });
    if (response.ok && response.headers.get('Content-Type')?.includes('application/json')) {
      const status = await response.json();
      if (!status.processing) {
        window.location.reload();
        return;
      }
    }
  } catch {
    window.setTimeout(checkPaymentStatus, 500);
    return;
  }
  window.setTimeout(checkPaymentStatus, 500);
}

window.setTimeout(checkPaymentStatus, 500);

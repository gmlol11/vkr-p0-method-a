async function refreshPaymentStatus() {
  try {
    const response = await fetch(window.location.href, {cache: "no-store"});
    if (response.ok) {
      const nextPage = new DOMParser().parseFromString(await response.text(), "text/html");
      if (!nextPage.getElementById("payment-processing")) {
        window.location.reload();
        return;
      }
    }
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
  }
  window.setTimeout(refreshPaymentStatus, 1000);
}

window.setTimeout(refreshPaymentStatus, 500);

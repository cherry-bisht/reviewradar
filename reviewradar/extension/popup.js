// ReviewRadar popup — health check + trigger a scan in the active tab.

const statusEl = document.getElementById("status");

chrome.runtime.sendMessage({ type: "ping" }, (resp) => {
  if (resp && resp.ok) {
    statusEl.innerHTML =
      '<span class="ok">● engine online</span> (minhash: ' +
      resp.data.minhash + ", graph: " + resp.data.graph + ")";
  } else {
    statusEl.innerHTML =
      '<span class="bad">● engine offline</span> — start it with <code>reviewradar serve</code>';
  }
});

document.getElementById("scan").addEventListener("click", async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) return;
  chrome.tabs.sendMessage(tab.id, { type: "rr-scan" }, () => {
    if (chrome.runtime.lastError) {
      statusEl.innerHTML =
        '<span class="bad">● cannot reach page</span> — reload the tab and retry';
    } else {
      statusEl.textContent = "Scan triggered — see the banner on the page.";
      window.close();
    }
  });
});

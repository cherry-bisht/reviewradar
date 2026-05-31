// ReviewRadar — background service worker.
// The content script can't always fetch the local API directly (page CSP /
// connect-src). The service worker holds the host permission and is not bound by
// the page's CSP, so it does the POST /scan and relays the result back.

const API = "http://127.0.0.1:8000/scan";

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg && msg.type === "scan") {
    fetch(API, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg.payload),
    })
      .then((r) => r.json())
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true; // keep the message channel open for the async response
  }
  if (msg && msg.type === "ping") {
    fetch(API.replace("/scan", "/health"))
      .then((r) => r.json())
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
});

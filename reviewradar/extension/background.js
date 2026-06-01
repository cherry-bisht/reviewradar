// ReviewRadar — background service worker.
// The content script can't always fetch the local API directly (page CSP /
// connect-src). The service worker holds the host permission and is not bound by
// the page's CSP, so it performs the HTTP calls and relays results back.

const BASE = "http://127.0.0.1:8011";

function call(path, opts) {
  return fetch(BASE + path, opts).then((r) => r.json());
}

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg) return;

  // Score THIS page in isolation (template/burst/account/prose).
  if (msg.type === "scan") {
    call("/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg.payload),
    })
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  // Accumulate this page across the session, then re-scan EVERYTHING (ring fires).
  if (msg.type === "aggregate") {
    call("/aggregate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg.payload),
    })
      .then((summary) =>
        call("/aggregate/scan").then((scores) =>
          sendResponse({ ok: true, summary, scores })
        )
      )
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (msg.type === "ping") {
    call("/health")
      .then((data) => sendResponse({ ok: true, data }))
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }
});

// ReviewRadar content script — scrape the reviews visible on a product page,
// send them to the local engine, and overlay a product banner + per-cluster badges.
//
// Scraping order of preference:
//   1. window.__REVIEWRADAR_REVIEWS__  (the bundled demo page / any page that
//      chooses to expose a clean array — most reliable)
//   2. Amazon-style [data-hook="review"] blocks
//   3. a generic heuristic (elements that look like a review + a star rating)
//
// The engine decides at the COHORT level, so a single-product page can only light
// up template / burst / account / prose (the ring signal is cross-product). That's
// expected and stated in the banner.

(function () {
  "use strict";
  if (window.__reviewradarLoaded) return;
  window.__reviewradarLoaded = true;

  function parseRating(txt) {
    if (!txt) return null;
    const m = String(txt).match(/([0-5](?:\.\d)?)\s*(?:out of|\/)\s*5/i) ||
      String(txt).match(/([0-5](?:\.\d)?)\s*star/i) ||
      String(txt).match(/^\s*([0-5](?:\.\d)?)\s*$/);
    return m ? parseFloat(m[1]) : null;
  }

  function fromDemoGlobal() {
    if (!Array.isArray(window.__REVIEWRADAR_REVIEWS__)) return null;
    const nodes = Array.from(document.querySelectorAll("[data-rr-review]"));
    return window.__REVIEWRADAR_REVIEWS__.map((r, i) => ({
      review: { product_id: location.href, ...r },
      node: nodes[i] || null,
    }));
  }

  function fromAmazon() {
    const blocks = Array.from(document.querySelectorAll('[data-hook="review"]'));
    if (!blocks.length) return null;
    return blocks.map((b) => {
      const body = b.querySelector('[data-hook="review-body"]');
      const star = b.querySelector('[data-hook="review-star-rating"] span, [data-hook="cmps-review-star-rating"] span, i[class*="a-star"] span');
      const date = b.querySelector('[data-hook="review-date"]');
      const author = b.querySelector(".a-profile-name");
      const verified = !!b.querySelector('[data-hook="avp-badge"]');
      return {
        review: {
          product_id: location.href,
          reviewer_id: (author && author.textContent.trim()) || "?",
          rating: parseRating(star && star.textContent) || 0,
          timestamp: (date && date.textContent.replace(/^.*on /, "").trim()) || "",
          text: (body && body.textContent.trim()) || "",
          verified_purchase: verified,
        },
        node: b,
      };
    });
  }

  function fromGeneric() {
    const cand = Array.from(document.querySelectorAll(
      '[class*="review" i], [id*="review" i], [data-testid*="review" i], article'));
    const out = [];
    const seen = new Set();
    for (const el of cand) {
      const text = (el.textContent || "").trim();
      if (text.length < 25 || text.length > 4000) continue;
      const aria = el.querySelector('[aria-label*="star" i], [class*="star" i]');
      const rating = parseRating((aria && (aria.getAttribute("aria-label") || aria.textContent)) || "");
      if (rating == null) continue;
      const key = text.slice(0, 80);
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({
        review: { product_id: location.href, reviewer_id: "?", rating,
                  timestamp: "", text: text.slice(0, 2000), verified_purchase: null },
        node: el,
      });
    }
    return out.length >= 3 ? out : null;
  }

  function scrape() {
    return fromDemoGlobal() || fromAmazon() || fromGeneric() || [];
  }

  function bandClass(b) { return "rr-" + b; }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"]/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  }

  function renderBanner(ps, n) {
    let el = document.getElementById("rr-banner");
    if (!el) {
      el = document.createElement("div");
      el.id = "rr-banner";
      document.documentElement.appendChild(el);
    }
    const sig = ps.signals || {};
    const ev = [];
    for (const k of ["template", "burst", "account", "prose"]) {
      if (sig[k] && sig[k].evidence && sig[k].evidence.length) ev.push(sig[k].evidence[0]);
    }
    el.className = bandClass(ps.band);
    el.innerHTML =
      '<div class="rr-score">' + ps.suspicion.toFixed(2) + '<span>' + ps.band + '</span></div>' +
      '<div class="rr-body"><b>ReviewRadar</b> scanned ' + n + ' visible reviews &middot; ' +
      escapeHtml(ps.headline) + (ps.floored ? ' &middot; <i>floored: ' + escapeHtml(ps.floor_reason || '') + '</i>' : '') +
      '<ul>' + ev.map((e) => '<li>' + escapeHtml(e) + '</li>').join("") +
      '<li class="rr-note">this page fires template + burst + account + prose; ' +
      'the cross-product <b>ring</b> signal builds as you browse →</li></ul></div>' +
      '<button id="rr-close">×</button>';
    document.getElementById("rr-close").onclick = () => el.remove();
  }

  function badgeClusters(ps, items) {
    const t = ps.signals && ps.signals.template;
    if (!t || !t.detail || !t.detail.clusters) return;
    t.detail.clusters.forEach((c, ci) => {
      (c.members || []).forEach((idx) => {
        const node = items[idx] && items[idx].node;
        if (!node || node.querySelector(".rr-badge")) return;
        const b = document.createElement("span");
        b.className = "rr-badge";
        b.textContent = "⚑ template cluster #" + (ci + 1) + " (" + c.size + " reviews)";
        node.style.position = node.style.position || "relative";
        node.prepend(b);
      });
    });
  }

  function toast(msg) {
    const t = document.createElement("div");
    t.className = "rr-toast";
    t.textContent = msg;
    document.documentElement.appendChild(t);
    setTimeout(() => t.remove(), 4000);
  }

  function run() {
    const items = scrape();
    if (!items.length) { toast("ReviewRadar: no reviews found on this page."); return; }
    const payload = { product_id: location.href, reviews: items.map((i) => i.review) };
    toast("ReviewRadar: scanning " + items.length + " reviews ...");
    // 1) score THIS page in isolation (template/burst/account/prose fire here)
    chrome.runtime.sendMessage({ type: "scan", payload }, (resp) => {
      if (!resp || !resp.ok) {
        toast("ReviewRadar: engine offline. Run `reviewradar serve` (port 8000). " +
              (resp && resp.error ? resp.error : ""));
        return;
      }
      const scores = resp.data;
      if (!Array.isArray(scores) || !scores.length) { toast("ReviewRadar: no score returned."); return; }
      renderBanner(scores[0], items.length);
      badgeClusters(scores[0], items);
    });
    // 2) accumulate across pages so the cross-product RING signal can surface
    chrome.runtime.sendMessage({ type: "aggregate", payload }, (resp) => {
      if (!resp || !resp.ok) return;
      const here = (resp.scores || []).find((p) => p.product_id === location.href);
      const ringHit = here && here.signals && here.signals.ring && here.signals.ring.score > 0;
      const s = resp.summary || {};
      if (ringHit) {
        updateRingNotice(here, s);
      } else {
        updateRingNotice(null, s);
      }
    });
  }

  function updateRingNotice(ringPs, summary) {
    const banner = document.getElementById("rr-banner");
    if (!banner) return;
    let note = document.getElementById("rr-ring-note");
    if (!note) {
      note = document.createElement("div");
      note.id = "rr-ring-note";
      note.className = "rr-ring-note";
      banner.querySelector(".rr-body").appendChild(note);
    }
    const seen = "session: " + (summary.products || 0) + " products / " +
                 (summary.reviewers || 0) + " reviewers seen";
    if (ringPs && ringPs.signals.ring.evidence && ringPs.signals.ring.evidence.length) {
      note.innerHTML = "🕸️ <b>cross-product RING</b> — " +
        ringPs.signals.ring.evidence[0] + " &middot; <span class='rr-dim'>" + seen + "</span>";
    } else {
      note.innerHTML = "<span class='rr-dim'>no cross-product ring yet &middot; " + seen +
        " &middot; visit more products this session to let the ring signal build</span>";
    }
  }

  const fab = document.createElement("button");
  fab.id = "rr-fab";
  fab.title = "Scan reviews with ReviewRadar";
  fab.textContent = "⭐ ReviewRadar";
  fab.onclick = run;
  window.addEventListener("DOMContentLoaded", () => document.body && document.body.appendChild(fab));
  if (document.body) document.body.appendChild(fab);

  chrome.runtime.onMessage.addListener((msg, _s, sendResponse) => {
    if (msg && msg.type === "rr-scan") { run(); sendResponse({ ok: true }); }
  });
})();

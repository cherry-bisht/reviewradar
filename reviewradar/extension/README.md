# ReviewRadar browser extension (MV3)

A "badge before you buy" overlay. The content script reads the reviews visible on a
product page, posts them to the local ReviewRadar engine, and overlays a
product-level suspicion banner plus per-cluster badges on the reused-skeleton
reviews.

## Load it

1. Start the engine:
   ```bash
   reviewradar serve          # listens on http://127.0.0.1:8000
   ```
2. Open `chrome://extensions`, enable **Developer mode**, click **Load unpacked**,
   and select this `extension/` folder.
3. Visit a product page (or open the bundled `demo_page.html`) and click the
   floating **⭐ ReviewRadar** button, or the toolbar icon → **Scan**.

## What lights up

| Signal | On a live single page? |
|--------|------------------------|
| Template cluster | ✅ yes |
| Temporal burst | ✅ yes (if review dates are scrapeable) |
| Thin accounts | ✅ partial (whatever the page exposes) |
| Prose register | ✅ yes |
| **Reviewer ring** | ❌ needs cross-product data — not available from one page |

This is by design: ReviewRadar decides at the **cohort** level. The ring signal is a
population-level graph and needs many products' reviews; the banner says so
explicitly so the live demo stays honest.

## Scraping

Order of preference: `window.__REVIEWRADAR_REVIEWS__` (demo page / cooperating
pages) → Amazon-style `[data-hook="review"]` → a generic heuristic (elements that
look like a review next to a star rating). Real marketplaces change their DOM
constantly; add a site adapter in `content.js` (`fromAmazon`-style) for robustness.

## Files

- `manifest.json` — MV3 manifest
- `content.js` — scrape + overlay
- `background.js` — service worker that calls the local API (avoids page CSP)
- `popup.html` / `popup.js` — toolbar popup (engine health + trigger scan)
- `overlay.css` — overlay styles
- `demo_page.html` — self-contained Live Fire demo (planted coordinated campaign)

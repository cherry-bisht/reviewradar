"""ReviewRadar dashboard — a restrained white/gray triage UI.

One HTML page, no build step, no framework, no web fonts. It renders a list of
scored products as triage cards: a big monospace suspicion number, a band chip, the
five signal bars, and an expandable drill-down (template representative pair, ring
roster, burst arrival sparkline).

It runs in two modes from the *same* markup:

* **served**  — `python -m reviewradar serve` exposes it at ``/``; the page fetches
  ``/demo`` for the bundled corpus and can POST pasted reviews to ``/scan``.
* **static**  — `python -m reviewradar ui` bakes the scored demo corpus into the
  page so it opens straight from disk (``file://``) with full browse/sort/filter;
  only the live-scan box needs a running server.

Design language: system sans for prose, monospace for IDs/scores, hairline borders,
generous whitespace, and exactly one muted accent per card (brick / bronze / sage)
keyed to the band. No purple, no neon — the score carries the signal, not the chrome.
"""

from __future__ import annotations

import json

# Severity, scoring text etc. are inlined in the template; only the data + engine
# blob are substituted, so the JS braces don't need escaping.

_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ReviewRadar</title>
<style>
:root{
  --bg:#f4f5f6; --panel:#ffffff; --ink:#1b1e23; --ink-2:#5b6470; --ink-3:#8b95a1;
  --line:#e4e7ea; --line-2:#eef0f2; --track:#edeff1;
  --hi:#9e3a30; --hi-bg:#f6eae8; --mid:#8a6d1f; --mid-bg:#f5efe0; --lo:#46685a; --lo-bg:#e9f0ec;
  --btn:#2b2f36; --btn-ink:#ffffff; --slate:#7d8893;
  --mono:ui-monospace,"SF Mono","JetBrains Mono",Menlo,Consolas,monospace;
  --sans:ui-sans-serif,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
  --shadow:0 1px 2px rgba(20,24,28,.04),0 2px 8px rgba(20,24,28,.05);
}
*{box-sizing:border-box}
html,body{margin:0}
body{background:var(--bg);color:var(--ink);font:14.5px/1.55 var(--sans);
  -webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
a{color:inherit}
.mono{font-family:var(--mono)}

/* ---- header ------------------------------------------------------------ */
header{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.85);
  backdrop-filter:saturate(1.4) blur(8px);border-bottom:1px solid var(--line)}
.bar{max-width:1040px;margin:0 auto;padding:14px 22px;display:flex;align-items:center;gap:14px}
.mark{width:30px;height:30px;flex:0 0 auto}
.wordmark{font-weight:650;letter-spacing:.2px;font-size:16px}
.wordmark small{display:block;font-weight:450;color:var(--ink-3);font-size:11px;letter-spacing:.3px;margin-top:1px}
.spacer{flex:1}
.pill{font:11.5px/1 var(--mono);color:var(--ink-2);background:var(--line-2);
  border:1px solid var(--line);border-radius:999px;padding:6px 10px;white-space:nowrap}
.pill b{color:var(--ink);font-weight:600}

main{max-width:1040px;margin:0 auto;padding:22px}

/* ---- source / control card -------------------------------------------- */
.controls{background:var(--panel);border:1px solid var(--line);border-radius:12px;
  box-shadow:var(--shadow);padding:16px 18px;margin-bottom:18px}
.controls .row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.btn{font:13px var(--sans);font-weight:550;color:var(--btn-ink);background:var(--btn);
  border:none;border-radius:8px;padding:9px 14px;cursor:pointer;transition:opacity .15s}
.btn:hover{opacity:.88}
.btn.ghost{background:#fff;color:var(--ink);border:1px solid var(--line)}
.btn.ghost:hover{background:var(--line-2);opacity:1}
.btn[disabled]{opacity:.4;cursor:not-allowed}
.hint{color:var(--ink-3);font-size:12.5px}
.paste{margin-top:12px;display:none}
.paste.open{display:block}
textarea{width:100%;min-height:120px;border:1px solid var(--line);border-radius:8px;
  padding:10px 12px;font:12.5px/1.5 var(--mono);color:var(--ink);background:#fcfcfd;resize:vertical}
textarea:focus{outline:none;border-color:#cfd5da;box-shadow:0 0 0 3px rgba(123,136,147,.12)}

/* ---- summary rail ------------------------------------------------------ */
.rail{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin-bottom:14px}
.tile{background:var(--panel);border:1px solid var(--line);border-radius:12px;
  box-shadow:var(--shadow);padding:14px 16px}
.tile .k{display:flex;align-items:center;gap:8px;color:var(--ink-2);font-size:12.5px;font-weight:550}
.tile .n{font:600 28px/1 var(--mono);margin-top:8px;letter-spacing:-.5px}
.dot{width:9px;height:9px;border-radius:3px;display:inline-block}
.dot.hi{background:var(--hi)} .dot.mid{background:var(--mid)} .dot.lo{background:var(--lo)}
.distrib{height:8px;border-radius:999px;overflow:hidden;display:flex;background:var(--track);
  border:1px solid var(--line);margin-bottom:20px}
.distrib i{display:block;height:100%}
.distrib .s-hi{background:var(--hi)} .distrib .s-mid{background:var(--mid)} .distrib .s-lo{background:var(--lo)}

/* ---- toolbar ----------------------------------------------------------- */
.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:14px}
.search{flex:1;min-width:180px;display:flex;align-items:center;gap:8px;background:#fff;
  border:1px solid var(--line);border-radius:8px;padding:8px 11px}
.search input{border:none;outline:none;width:100%;font:13.5px var(--sans);color:var(--ink);background:transparent}
.search svg{flex:0 0 auto;color:var(--ink-3)}
select{font:13px var(--sans);color:var(--ink);background:#fff;border:1px solid var(--line);
  border-radius:8px;padding:8px 10px;cursor:pointer}
.segmented{display:flex;border:1px solid var(--line);border-radius:8px;overflow:hidden;background:#fff}
.segmented button{font:12.5px var(--sans);color:var(--ink-2);background:#fff;border:none;
  padding:8px 11px;cursor:pointer;border-left:1px solid var(--line)}
.segmented button:first-child{border-left:none}
.segmented button.on{background:var(--ink);color:#fff}

/* ---- product card ------------------------------------------------------ */
.list{display:flex;flex-direction:column;gap:12px}
.card{position:relative;background:var(--panel);border:1px solid var(--line);border-radius:12px;
  box-shadow:var(--shadow);padding:16px 18px 16px 20px;overflow:hidden;transition:box-shadow .15s,transform .15s}
.card:hover{box-shadow:0 2px 4px rgba(20,24,28,.05),0 8px 22px rgba(20,24,28,.07)}
.card::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--slate)}
.card.b-coordinated::before{background:var(--hi)}
.card.b-look::before{background:var(--mid)}
.card.b-clean::before{background:var(--lo)}
.chead{display:flex;align-items:flex-start;gap:14px}
.cid{flex:1;min-width:0}
.cid h3{margin:0;font:600 15.5px var(--mono);word-break:break-all;letter-spacing:-.2px}
.cmeta{color:var(--ink-2);font-size:12.5px;margin-top:4px}
.score{flex:0 0 auto;text-align:right}
.score .v{font:600 30px/1 var(--mono);letter-spacing:-1px}
.band{display:inline-block;margin-top:6px;font:600 10.5px/1 var(--sans);letter-spacing:.7px;
  text-transform:uppercase;padding:5px 9px;border-radius:999px;border:1px solid transparent}
.b-coordinated .v{color:var(--hi)} .band.coordinated{color:var(--hi);background:var(--hi-bg);border-color:#ecd9d6}
.b-look .v{color:var(--mid)} .band.look{color:var(--mid);background:var(--mid-bg);border-color:#ece1c6}
.b-clean .v{color:var(--lo)} .band.clean{color:var(--lo);background:var(--lo-bg);border-color:#d4e2d9}
.flag{margin-left:8px;font:600 10px var(--sans);letter-spacing:.4px;color:var(--ink-3);
  border:1px dashed var(--line);border-radius:999px;padding:3px 7px;cursor:help}
.tag-sparse{font:600 9.5px var(--sans);letter-spacing:.5px;text-transform:uppercase;color:var(--ink-3);
  background:var(--line-2);border-radius:5px;padding:2px 6px;margin-left:6px;vertical-align:2px}

/* ---- signal bars ------------------------------------------------------- */
.sigs{margin-top:14px;display:grid;grid-template-columns:1fr;gap:7px}
.sig{display:grid;grid-template-columns:128px 1fr 38px;align-items:center;gap:12px}
.sig .lbl{font:600 11px var(--sans);letter-spacing:.4px;text-transform:uppercase;color:var(--ink-2)}
.sig .track{height:6px;background:var(--track);border-radius:999px;overflow:hidden}
.sig .fill{height:100%;background:var(--slate);border-radius:999px}
.sig .val{font:12px var(--mono);color:var(--ink-2);text-align:right}
.sig.lead .fill{background:#5b6470}
.sig.lead .lbl{color:var(--ink)}

.foot{display:flex;align-items:center;justify-content:space-between;margin-top:13px;
  padding-top:12px;border-top:1px solid var(--line-2)}
.floor-note{font-size:12px;color:var(--ink-3);font-style:italic}
.toggle{font:12.5px var(--sans);font-weight:550;color:var(--ink-2);background:none;border:none;cursor:pointer;padding:0}
.toggle:hover{color:var(--ink)}

/* ---- drill-down -------------------------------------------------------- */
.drill{display:none;margin-top:14px;border-top:1px solid var(--line-2);padding-top:14px}
.drill.open{display:block}
.drill h4{margin:0 0 7px;font:600 10.5px var(--sans);letter-spacing:.6px;text-transform:uppercase;color:var(--ink-3)}
.ev{margin:0 0 14px;padding-left:0;list-style:none}
.ev li{font-size:13px;color:var(--ink);padding:6px 0;border-bottom:1px solid var(--line-2)}
.ev li:last-child{border-bottom:none}
.ev .sk{color:var(--ink-3);font:600 10px var(--sans);letter-spacing:.4px;text-transform:uppercase;margin-right:8px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:14px}
.pair pre{margin:0;background:#fbfbfc;border:1px solid var(--line);border-radius:8px;
  padding:10px 11px;font:11.5px/1.5 var(--mono);white-space:pre-wrap;color:var(--ink-2)}
.roster{font:12px var(--mono);color:var(--ink-2);word-break:break-word;line-height:1.7}
.chiplist span{display:inline-block;background:var(--line-2);border:1px solid var(--line);
  border-radius:6px;padding:2px 7px;margin:0 5px 5px 0;font:11.5px var(--mono);color:var(--ink-2)}
.spark{display:flex;align-items:flex-end;gap:1px;height:46px;margin-top:4px}
.spark i{flex:1;background:#c2c8cf;border-radius:1px 1px 0 0;min-height:1px}
.spark i.win{background:var(--hi);opacity:.8}

.empty{text-align:center;color:var(--ink-3);padding:64px 20px;border:1px dashed var(--line);
  border-radius:12px;background:var(--panel)}
.empty b{display:block;color:var(--ink-2);font-size:15px;margin-bottom:6px}

footer{max-width:1040px;margin:8px auto 40px;padding:0 22px;color:var(--ink-3);font-size:12px;
  display:flex;gap:18px;flex-wrap:wrap;align-items:center}
.legend{display:flex;gap:14px;align-items:center}
.legend span{display:flex;gap:6px;align-items:center}
@media(max-width:680px){.rail{grid-template-columns:1fr}.sig{grid-template-columns:104px 1fr 34px}.pair{grid-template-columns:1fr}}
</style>
</head>
<body>
<header>
  <div class="bar">
    <svg class="mark" viewBox="0 0 40 40" fill="none" stroke="#2b2f36" stroke-width="2.2">
      <circle cx="20" cy="20" r="3.2" fill="#2b2f36" stroke="none"/>
      <path d="M20 20 L33 13" stroke="#9e3a30" stroke-width="2.6" stroke-linecap="round"/>
      <circle cx="20" cy="20" r="9" opacity=".55"/>
      <circle cx="20" cy="20" r="16" opacity=".25"/>
    </svg>
    <div class="wordmark">ReviewRadar<small>coordination forensics for marketplace reviews</small></div>
    <div class="spacer"></div>
    <div class="pill" id="engine">engine: …</div>
  </div>
</header>

<main>
  <div class="controls">
    <div class="row">
      <button class="btn" id="loadDemo">Load demo corpus</button>
      <button class="btn ghost" id="togglePaste">Scan your own reviews ▾</button>
      <span class="hint" id="srcHint"></span>
    </div>
    <div class="paste" id="pastePanel">
      <textarea id="pasteBox" spellcheck="false" placeholder='Paste a JSON array of reviews, e.g.
[
  {"product_id":"p1","reviewer_id":"u1","rating":5,"timestamp":"2026-03-01","text":"…","verified_purchase":true},
  …
]
or an extension payload {"product_id":"…","reviews":[…]}'></textarea>
      <div class="row" style="margin-top:10px">
        <button class="btn" id="scanBtn">Scan</button>
        <input type="file" id="fileInput" accept=".json,.csv" class="hint">
        <span class="hint" id="scanHint"></span>
      </div>
    </div>
  </div>

  <div class="rail" id="rail"></div>
  <div class="distrib" id="distrib" hidden></div>

  <div class="toolbar" id="toolbar" hidden>
    <label class="search">
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3" stroke-linecap="round"/></svg>
      <input id="q" placeholder="Filter by product id…">
    </label>
    <div class="segmented" id="bandFilter">
      <button data-b="all" class="on">All</button>
      <button data-b="coordinated">Coordinated</button>
      <button data-b="look">Worth a look</button>
      <button data-b="clean">Clean</button>
    </div>
    <select id="sort">
      <option value="susp">Sort: suspicion ↓</option>
      <option value="reviews">Sort: reviews ↓</option>
      <option value="name">Sort: product id ↑</option>
    </select>
  </div>

  <div class="list" id="list"></div>
</main>

<footer>
  <div class="legend">
    <span><i class="dot hi"></i> coordinated ≥ 0.55</span>
    <span><i class="dot mid"></i> worth a look 0.30–0.55</span>
    <span><i class="dot lo"></i> clean &lt; 0.30</span>
  </div>
  <div class="spacer" style="flex:1"></div>
  <div>the unit is the product, not the review</div>
</footer>

<script>
const DATA = __RR_DATA__;
const ENGINE = __RR_ENGINE__;
const SERVED = location.protocol === "http:" || location.protocol === "https:";
const LABELS = {template:"Template cluster", burst:"Temporal burst", ring:"Reviewer ring",
                account:"Thin accounts", prose:"Prose register"};
const ORDER = ["template","burst","ring","account","prose"];
let scores = Array.isArray(DATA) ? DATA.slice() : [];
let state = {q:"", band:"all", sort:"susp"};

const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

function setEngine(){
  const e = ENGINE || {};
  $("#engine").innerHTML = "engine · minhash <b>"+(e.minhash||"?")+"</b> · graph <b>"+(e.graph||"?")+"</b>";
}
function srcMode(){
  if(SERVED){ $("#srcHint").textContent = "connected to local engine"; }
  else {
    $("#srcHint").textContent = "static snapshot — start  reviewradar serve  for live scanning";
    $("#scanBtn").disabled = true; $("#fileInput").disabled = true;
    $("#scanHint").textContent = "live scan needs the server";
  }
}

/* ---- rendering --------------------------------------------------------- */
function leadSignal(ps){
  let best=null;
  for(const k of ORDER){ const s=ps.signals[k]; if(s && (!best || s.score>ps.signals[best].score)) best=k; }
  return best;
}
function sparkline(series, det){
  if(!series || !series.length) return "";
  const max = Math.max(...series.map(p=>p.count))||1;
  const ws = det.window_start, wd = det.window_days||0;
  const inWin = d => { if(!ws) return false; const a=new Date(ws), b=new Date(ws); b.setDate(b.getDate()+wd);
                       const x=new Date(d); return x>=a && x<=b; };
  return '<div class="spark">'+series.map(p=>{
    const h=Math.max(2,Math.round(p.count/max*44));
    return '<i class="'+(inWin(p.date)?"win":"")+'" style="height:'+h+'px" title="'+p.date+': '+p.count+'"></i>';
  }).join("")+'</div>';
}
function drill(ps){
  let h = "";
  const ev = [];
  for(const k of ORDER){ const s=ps.signals[k]; if(s && s.evidence && s.evidence.length)
    ev.push('<li><span class="sk">'+LABELS[k]+'</span>'+esc(s.evidence[0])+'</li>'); }
  if(ev.length) h += '<h4>Evidence</h4><ul class="ev">'+ev.join("")+'</ul>';

  const t = ps.signals.template;
  if(t && t.detail && t.detail.representative_pair){
    const [a,b] = t.detail.representative_pair;
    h += '<h4>Template cluster — representative pair</h4><div class="pair"><pre>'+esc(a)+'</pre><pre>'+esc(b)+'</pre></div>';
  }
  const r = ps.signals.ring;
  if(r && r.detail && r.detail.ring_members_here && r.detail.ring_members_here.length){
    h += '<h4>Reviewer ring · '+(r.detail.ring_kind||"")+' · density '+(r.detail.ring_density??"")+'</h4>';
    h += '<div class="chiplist">'+r.detail.ring_members_here.slice(0,40).map(m=>'<span>'+esc(m)+'</span>').join("")+'</div>';
    if(r.detail.shared_products && r.detail.shared_products.length){
      h += '<h4 style="margin-top:10px">shared products</h4><div class="roster">'+
           r.detail.shared_products.slice(0,16).map(esc).join(" · ")+'</div>';
    }
  }
  const b = ps.signals.burst;
  if(b && b.detail && b.detail.arrival_series){
    h += '<h4>Arrival series'+(b.detail.window_start?(' — burst from '+b.detail.window_start+' ('+b.detail.window_days+'d, z='+b.detail.z+')'):'')+'</h4>'+sparkline(b.detail.arrival_series, b.detail);
  }
  return h || '<div class="hint">No additional detail for this product.</div>';
}
function card(ps, i){
  const lead = leadSignal(ps);
  const rows = ORDER.filter(k=>ps.signals[k]).map(k=>{
    const s = ps.signals[k]; const pct = Math.round((s.score||0)*100);
    return '<div class="sig'+(k===lead?' lead':'')+'"><div class="lbl">'+LABELS[k]+'</div>'+
           '<div class="track"><div class="fill" style="width:'+pct+'%"></div></div>'+
           '<div class="val">'+(s.score||0).toFixed(2)+'</div></div>';
  }).join("");
  const flag = ps.floored ? '<span class="flag" title="'+esc(ps.floor_reason||"")+'">⚑ floored</span>' : "";
  const sparse = ps.sparse ? '<span class="tag-sparse">sparse</span>' : "";
  const bandTxt = {coordinated:"Coordinated", look:"Worth a look", clean:"Clean"}[ps.band]||ps.band;
  return '<article class="card b-'+ps.band+'" data-i="'+i+'">'+
    '<div class="chead"><div class="cid"><h3>'+esc(ps.product_id)+sparse+'</h3>'+
      '<div class="cmeta">'+esc(ps.headline||"")+'</div></div>'+
    '<div class="score"><div class="v">'+ps.suspicion.toFixed(2)+'</div>'+
      '<span class="band '+ps.band+'">'+bandTxt+'</span></div></div>'+
    '<div class="sigs">'+rows+'</div>'+
    '<div class="foot">'+(ps.floored?('<span class="floor-note">'+flag+' '+esc(ps.floor_reason||"")+'</span>'):'<span></span>')+
      '<button class="toggle" data-toggle="'+i+'">details ▸</button></div>'+
    '<div class="drill" id="drill-'+i+'"></div></article>';
}

function applyFilters(){
  let rows = scores.map((p,idx)=>({p,idx}));
  if(state.band!=="all") rows = rows.filter(r=>r.p.band===state.band);
  if(state.q) rows = rows.filter(r=>r.p.product_id.toLowerCase().includes(state.q.toLowerCase()));
  rows.sort((a,b)=>{
    if(state.sort==="reviews") return b.p.n_reviews-a.p.n_reviews;
    if(state.sort==="name") return a.p.product_id.localeCompare(b.p.product_id);
    return b.p.suspicion-a.p.suspicion;
  });
  return rows;
}
function render(){
  const hi = scores.filter(p=>p.band==="coordinated").length;
  const mid = scores.filter(p=>p.band==="look").length;
  const lo = scores.filter(p=>p.band==="clean").length;
  $("#rail").innerHTML =
    tile("hi","Coordinated",hi)+tile("mid","Worth a look",mid)+tile("lo","Clean",lo);
  const tot = scores.length||1;
  const dist = $("#distrib");
  if(scores.length){ dist.hidden=false;
    dist.innerHTML='<i class="s-hi" style="width:'+(hi/tot*100)+'%"></i>'+
      '<i class="s-mid" style="width:'+(mid/tot*100)+'%"></i>'+
      '<i class="s-lo" style="width:'+(lo/tot*100)+'%"></i>'; }
  else dist.hidden=true;
  $("#toolbar").hidden = scores.length===0;

  const rows = applyFilters();
  const list = $("#list");
  if(!scores.length){
    list.innerHTML = '<div class="empty"><b>No products loaded</b>'+
      (SERVED ? 'Click “Load demo corpus”, or paste your own reviews above.'
              : 'This static snapshot has no baked data. Run <span class="mono">reviewradar serve</span> and open the dashboard there, or regenerate with <span class="mono">reviewradar ui</span>.')+'</div>';
    return;
  }
  if(!rows.length){ list.innerHTML='<div class="empty"><b>Nothing matches</b>Adjust the filter or search.</div>'; return; }
  list.innerHTML = rows.map(r=>card(r.p, r.idx)).join("");
}
function tile(cls,label,n){
  return '<div class="tile"><div class="k"><i class="dot '+cls+'"></i>'+label+'</div><div class="n">'+n+'</div></div>';
}

/* ---- events ------------------------------------------------------------ */
document.addEventListener("click", e=>{
  const t = e.target.closest("[data-toggle]");
  if(t){ const i=t.getAttribute("data-toggle"); const d=$("#drill-"+i);
    if(d.classList.contains("open")){ d.classList.remove("open"); t.textContent="details ▸"; }
    else { d.innerHTML = drill(scores[i]); d.classList.add("open"); t.textContent="details ▾"; }
  }
  const seg = e.target.closest("#bandFilter button");
  if(seg){ state.band=seg.getAttribute("data-b");
    [...seg.parentNode.children].forEach(b=>b.classList.toggle("on",b===seg)); render(); }
});
$("#q").addEventListener("input", e=>{ state.q=e.target.value; render(); });
$("#sort").addEventListener("change", e=>{ state.sort=e.target.value; render(); });
$("#togglePaste").addEventListener("click", ()=> $("#pastePanel").classList.toggle("open"));

async function loadDemo(){
  if(SERVED){
    setBusy("#loadDemo","Scoring…");
    try{ const r=await fetch("/demo"); scores=await r.json(); render(); }
    catch(err){ alert("Could not reach the engine: "+err); }
    finally{ unBusy("#loadDemo","Load demo corpus"); }
  } else { scores = Array.isArray(DATA)?DATA.slice():[]; render(); }
}
async function scanPasted(){
  if(!SERVED) return;
  let payload;
  try{ payload = JSON.parse($("#pasteBox").value); }
  catch(e){ $("#scanHint").textContent="that isn't valid JSON"; return; }
  setBusy("#scanBtn","Scoring…");
  try{
    const r = await fetch("/scan",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(payload)});
    const data = await r.json();
    if(data.error){ $("#scanHint").textContent=data.error; }
    else { scores=data; $("#scanHint").textContent=data.length+" products scored"; render(); }
  }catch(err){ $("#scanHint").textContent=String(err); }
  finally{ unBusy("#scanBtn","Scan"); }
}
function setBusy(sel,txt){ const b=$(sel); b.dataset.t=b.textContent; b.textContent=txt; b.disabled=true; }
function unBusy(sel,txt){ const b=$(sel); b.textContent=txt; b.disabled=false; }

$("#loadDemo").addEventListener("click", loadDemo);
$("#scanBtn").addEventListener("click", scanPasted);
$("#fileInput").addEventListener("change", async e=>{
  const f=e.target.files[0]; if(!f) return; const txt=await f.text();
  if(f.name.endsWith(".json")) $("#pasteBox").value=txt;
  else $("#pasteBox").value=txt; // CSV: server-side ingest handles it via /scan? keep JSON-first
  $("#pastePanel").classList.add("open");
});

setEngine(); srcMode(); render();
if(SERVED && !scores.length) loadDemo();   // auto-populate when served
</script>
</body>
</html>
"""


def render(scores: list | None = None, engine: dict | None = None) -> str:
    """Return the dashboard HTML with ``scores`` (a list of ProductScore dicts) and
    ``engine`` info baked in. Both default to empty (the served, fetch-on-load mode)."""
    data = json.dumps(scores if scores is not None else [])
    eng = json.dumps(engine if engine is not None else {})
    return _PAGE.replace("__RR_DATA__", data).replace("__RR_ENGINE__", eng)

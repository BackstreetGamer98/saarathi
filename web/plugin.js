// Saarathi's side panel for any other web page. Add <script src="…/web/plugin.js" defer></script> to it, and its address to KURAL_PLUGIN_SITES in Saarathi's .env.
// The panel is Saarathi's own page, so it has everything Saarathi has. This file only opens it, and reads and fills boxes on the page. It never presses Save or Submit.
(() => {
  if (window.__kural) return; window.__kural = true;
  const base = new URL(document.currentScript.src).origin, host = location.host + location.pathname;
  const WORDS = { applicant_name: /name of (applicant|customer|borrower)|(applicant|customer|borrower).{0,3}name|\b(appl|cust|borr) (nm|name)\b/, vehicle: /vehicle (type|category)|^vehicle$|asset type|\bast typ\b/, loan: /loan type|product/, condition: /new or used|condition/, property_kind: /property type/, business_kind: /(business|industry) type/, yearly_sales: /turnover|yearly sales/, purpose: /purpose/, land_acres: /acres|land/, age_years: /\bage\b/, work: /occupation|employment/, owns_home: /other home|owns.{0,9}home/, vehicle_year: /model|\byear\b|\bmfg yr\b/, asset_value: /(asset|vehicle|property|machine).{0,3}(value|price|cost)|valuation|\bast val\b/, loan_amount: /loan.{0,3}amount|amount (requested|needed)|loan needed|\bln amt\b/, tenure_months: /tenure|months|loan period/, monthly_income: /income|\bmth inc\b/, existing_emi: /emi|obligation/, experience_years: /experience|years in business/, credit_score: /cibil|bureau|credit score/, ltv: /ltv|loan to value/, case_id: /reference|case (no|number|id)/ };
  const el = document.createElement('div'); el.style.cssText = 'all:initial'; document.documentElement.append(el);
  const root = el.attachShadow({ mode: 'closed' });
  root.innerHTML = `<style>*{box-sizing:border-box;font:600 14px/1.4 Inter,system-ui,sans-serif}[hidden]{display:none!important}.tab{position:fixed;right:0;top:40%;z-index:2147483647;background:#0f294a;color:#fff;border:0;border-radius:10px 0 0 10px;padding:12px 14px;cursor:pointer}aside{position:fixed;inset:0 0 0 auto;width:460px;max-width:100vw;z-index:2147483647;background:#f8fafc;border-left:1px solid #cbd5e1;box-shadow:-8px 0 30px rgba(15,23,42,.14);display:flex;flex-direction:column}aside.wide{width:100vw;border:0}header{display:flex;align-items:center;gap:8px;background:#0f294a;color:#fff;padding:8px 14px;min-height:46px}header span{flex:1}header button{background:transparent;color:#fff;border:1px solid rgba(255,255,255,.4);border-radius:8px;padding:6px 12px;cursor:pointer}header button:hover{background:rgba(255,255,255,.12)}p{margin:0;padding:18px;color:#0f172a;font-weight:400}iframe{flex:1;width:100%;border:0;background:#f8fafc}button:focus-visible{outline:3px solid #93b4d9;outline-offset:2px}</style>
  <button class="tab">Saarathi</button><aside hidden aria-label="Saarathi"><header><span>Saarathi</span><button class="back" hidden>Back to the page</button><button class="x">Close</button></header><p hidden></p></aside>`;
  const $ = s => root.querySelector(s), frame = document.createElement('iframe'), home = base + '/panel?site=' + encodeURIComponent(location.origin); frame.title = 'Saarathi'; frame.allow = 'microphone';
  const tell = m => frame.contentWindow?.postMessage({ saarathi: true, ...m }, base);
  const labelOf = i => (i.labels?.[0]?.innerText || i.getAttribute('aria-label') || i.closest('tr')?.cells?.[0]?.innerText || i.placeholder || i.name || '').toLowerCase().replace(/[_*:]/g, ' ').trim();
  const path = i => i.id ? '#' + CSS.escape(i.id) : i.name ? `[name="${CSS.escape(i.name)}"]` : null;
  const boxes = () => [...document.querySelectorAll('input:not([type=hidden]):not([type=password]):not([type=submit]):not([type=button]):not([type=checkbox]):not([type=radio]),select,textarea')].filter(i => !i.disabled && !i.readOnly);
  function target(key, map = {}) { if (map[key]) try { const t = document.querySelector(map[key]); if (t) return t; } catch {} const hit = boxes().filter(i => WORDS[key]?.test(labelOf(i))); return hit.length === 1 ? hit[0] : null; }
  const text = i => i.tagName === 'SELECT' ? i.selectedOptions[0]?.value && i.selectedOptions[0].text : i.value;
  function put(r, i) {
    if (i.tagName === 'SELECT') { const o = [...i.options].find(o => o.text.toLowerCase() === r.value.toLowerCase()); if (!o) return false; i.value = o.value; }
    else Object.getOwnPropertyDescriptor(i.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, 'value').set.call(i, i.maxLength > 0 ? r.value.slice(0, i.maxLength) : r.value);
    if (i.tagName !== 'SELECT' && i.value !== r.value) return false;  // the box changed or cut the value: show it as not filled
    for (const e of ['input', 'change']) i.dispatchEvent(new Event(e, { bubbles: true }));
    i.style.outline = '2px solid #047857'; return true;
  }
  let teach = null, seen = null, slow;
  const read = () => seen && tell({ values: Object.fromEntries(seen.rows.map(r => [r.key, target(r.key, seen.map)]).filter(([, i]) => i && text(i)).map(([k, i]) => [k, text(i)])) });
  const ACTS = {
    hello: () => { clearTimeout(slow); $('p').hidden = true; tell({ page: { host, name: (i => i ? text(i) : '')(target('applicant_name')) } }); },
    read: m => { seen = m; read(); },  // only the boxes that belong to this case are read, and only for the panel
    fill: m => { seen = m; const ok = []; for (const r of m.rows) { const t = r.value && target(r.key, m.map); if (t && put(r, t)) ok.push(r.key); } read(); tell({ filled: ok }); },
    teach: m => teach = m.row,
    wide: m => { const u = new URL(m.to, base); if (u.origin !== base) return; $('aside').className = 'wide'; $('.back').hidden = false; clearTimeout(slow); frame.src = u; },
  };
  addEventListener('message', e => { if (e.origin === base && e.source === frame.contentWindow && e.data?.saarathi) ACTS[e.data.do]?.(e.data); });
  document.addEventListener('click', e => {
    const i = teach && e.composedPath()[0]; if (!i || !boxes().includes(i)) return;
    const r = teach; teach = null; tell({ taught: { key: r.key, ok: put(r, i), selector: path(i) } });
  }, true);
  document.addEventListener('change', () => read(), true);
  const narrow = () => { $('aside').className = ''; $('.back').hidden = true; frame.src = home; clearTimeout(slow); slow = setTimeout(() => { $('p').hidden = false; $('p').textContent = `Saarathi did not open here. Check that it is running, that you are signed in, and that this address (${location.origin}) is on its list: KURAL_PLUGIN_SITES in Saarathi's .env file.`; }, 6000); };
  $('.back').onclick = narrow;
  $('.x').onclick = () => { $('aside').hidden = true; $('.tab').hidden = false; teach = null; };
  $('.tab').onclick = () => { if (!frame.src) { $('aside').append(frame); narrow(); } $('aside').hidden = false; $('.tab').hidden = true; };
})();

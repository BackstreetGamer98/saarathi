// Saarathi side panel. Add <script src="…/web/plugin.js" defer></script> to any web page.
// It fills boxes and marks them. It never presses Save or Submit.
(() => {
  if (window.__kural) return; window.__kural = true;
  const base = new URL(document.currentScript.src).origin, host = location.host + location.pathname;
  const WORDS = { applicant_name: /name of (applicant|customer|borrower)|(applicant|customer|borrower).{0,3}name/, vehicle: /vehicle (type|category)|^vehicle$|asset type/, loan: /loan type|product/, condition: /new or used|condition/, property_kind: /property type/, business_kind: /(business|industry) type/, yearly_sales: /turnover|yearly sales/, purpose: /purpose/, land_acres: /acres|land/, age_years: /\bage\b/, work: /occupation|employment/, owns_home: /other home|owns.{0,9}home/, vehicle_year: /model|\byear\b/, asset_value: /(asset|vehicle|property|machine).{0,3}(value|price|cost)|valuation/, loan_amount: /loan.{0,3}amount|amount (requested|needed)|loan needed/, tenure_months: /tenure|months|loan period/, monthly_income: /income/, existing_emi: /emi|obligation/, experience_years: /experience|years in business/, credit_score: /cibil|bureau|credit score/, ltv: /ltv|loan to value/, case_id: /reference|case (no|number|id)/ };
  const get = async (p, body) => { const r = await fetch(base + '/api' + p, body ? { method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : { credentials: 'include' }); const j = await r.json(); if (!r.ok) throw new Error(r.status === 401 ? 'Open Saarathi and choose who you are, then reload this page.' : j.detail); return j; };
  const el = document.createElement('div'); el.style.cssText = 'all:initial'; document.documentElement.append(el);
  const root = el.attachShadow({ mode: 'open' });
  root.innerHTML = `<style>*{box-sizing:border-box;font:15px/1.4 -apple-system,Inter,sans-serif}aside,.tab{position:fixed;right:0;z-index:2147483647;background:#fff;color:#0f172a}aside{top:0;bottom:0;width:330px;max-width:100vw;border-left:1px solid #e2e8f0;padding:18px;overflow:auto}.tab{top:40%;background:#0f294a;color:#fff;border:0;border-radius:10px 0 0 10px;padding:12px 14px;cursor:pointer;font-weight:600}[hidden]{display:none!important}select,button.main{width:100%;min-height:44px;border-radius:10px;padding:8px 10px;margin:8px 0}select{border:1px solid #cbd5e1;background:#fff}button.main{background:#0f294a;color:#fff;border:0;font-weight:600;cursor:pointer}button.main:disabled{opacity:.4}.f{display:flex;justify-content:space-between;gap:10px;width:100%;padding:9px 0;border:0;border-top:1px solid #e2e8f0;background:none;text-align:left;cursor:pointer;color:inherit;min-height:44px}.f.on{background:#f1f5f9}.s{color:#5b6b82}.ok{color:#047857}.warn{color:#92400e}h2{font-size:19px;font-weight:600;margin:0}header{display:flex;justify-content:space-between;align-items:center}.x{border:0;background:none;color:#0f294a;cursor:pointer;min-height:44px}</style>
  <button class="tab">Saarathi</button><aside hidden aria-label="Saarathi"><header><h2>Saarathi</h2><button class="x">Close</button></header><p class="s" id="msg"></p><select id="case" aria-label="Case"></select><button class="main" id="fill" disabled>Fill this screen</button><div id="fields"></div></aside>`;
  const $ = s => root.querySelector(s); let rows = [], map = {}, teach = null; const filled = new Set();
  const say = t => $('#msg').textContent = t;
  const labelOf = i => (i.labels?.[0]?.innerText || i.getAttribute('aria-label') || i.closest('tr')?.cells?.[0]?.innerText || i.placeholder || i.name || '').toLowerCase().replace(/[_*:]/g, ' ').trim();
  const path = i => i.id ? '#' + CSS.escape(i.id) : i.name ? `[name="${CSS.escape(i.name)}"]` : null;
  const boxes = () => [...document.querySelectorAll('input:not([type=hidden]):not([type=password]):not([type=submit]):not([type=button]):not([type=checkbox]):not([type=radio]),select,textarea')].filter(i => !i.disabled && !i.readOnly);
  function target(key) { if (map[key]) try { const t = document.querySelector(map[key]); if (t) return t; } catch {} const hit = boxes().filter(i => WORDS[key]?.test(labelOf(i))); return hit.length === 1 ? hit[0] : null; }
  function put(r, i) {
    if (i.tagName === 'SELECT') { const o = [...i.options].find(o => o.text.toLowerCase() === r.value.toLowerCase()); if (!o) return false; i.value = o.value; }
    else Object.getOwnPropertyDescriptor(i.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, 'value').set.call(i, i.maxLength > 0 ? r.value.slice(0, i.maxLength) : r.value);
    if (i.tagName !== 'SELECT' && i.value !== r.value) return false;  // the box changed or cut the value: show it as not filled
    for (const e of ['input', 'change']) i.dispatchEvent(new Event(e, { bubbles: true }));
    i.style.outline = '2px solid #047857'; filled.add(r.key); return true;
  }
  function draw() { $('#fields').replaceChildren(...rows.map(r => { const b = document.createElement('button'), a = document.createElement('span'), v = document.createElement('span'); b.className = 'f' + (teach === r.key ? ' on' : ''); a.textContent = r.label; v.textContent = `${r.value} ${filled.has(r.key) ? '●' : '○'}`; v.className = filled.has(r.key) ? 'ok' : 's'; b.append(a, v); b.onclick = () => { teach = teach === r.key ? null : r.key; say(teach ? `Now click the box on the page for “${r.label}”.` : ''); draw(); }; return b; })); }
  document.addEventListener('click', async e => {
    const i = teach && e.composedPath()[0]; if (!i || !boxes().includes(i)) return;
    const r = rows.find(r => r.key === teach), p = path(i); teach = null;
    if (!put(r, i)) say(`“${r.label}” does not fit that box. Fill it by hand.`); else if (!p) say('Filled. This box has no name, so Saarathi cannot remember it.');
    else try { await get('/plugin/map', { host, field: r.key, selector: p }); map[r.key] = p; say(`Saarathi will remember “${r.label}” on this screen.`); } catch (x) { say(x.message); }
    draw();
  }, true);
  $('#fill').onclick = () => { filled.clear(); for (const r of rows) { const t = r.value && target(r.key); if (t) put(r, t); } const left = rows.length - filled.size; say(left ? `Filled ${filled.size}. For the rest, click a line here, then its box on the page.` : 'All filled. Check them, then save the page yourself.'); draw(); };
  $('#case').onchange = async e => { try { filled.clear(); rows = e.target.value ? await get('/plugin/cases/' + encodeURIComponent(e.target.value)) : []; $('#fill').disabled = !rows.length; say(''); draw(); } catch (x) { say(x.message); } };
  $('.x').onclick = () => { $('aside').hidden = true; $('.tab').hidden = false; teach = null; };
  $('.tab').onclick = async () => { $('aside').hidden = false; $('.tab').hidden = true; try { const [cs, m] = await Promise.all([get('/cases'), get('/plugin/map?host=' + encodeURIComponent(host))]); map = m; $('#case').replaceChildren(new Option(cs.length ? 'Choose a case' : 'No cases yet', ''), ...cs.map(c => new Option(`${c.name}, ${c.case_id}`, c.case_id))); } catch (x) { say(x.message); } };
})();

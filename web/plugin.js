// Saarathi's sidebar for any other web application. Add <script src="…/web/plugin.js" defer></script> to its pages, and its address to SAARATHI_PLUGIN_SITES in Saarathi's .env.
// The sidebar shows Saarathi's own pages. This file is Saarathi's eyes and hands on the other page: it tells the sidebar what is on the screen, points at things,
// and types a value into a box when the person asks for it in the sidebar. It never clicks anything, never presses Save, and never reads a password.
(() => {
  if (window.__saarathi || window !== top) return; window.__saarathi = true;
  const base = new URL(document.currentScript.src).origin, KEY = 'saarathi', keep = (k, v) => { try { if (v === undefined) return sessionStorage[KEY + k]; sessionStorage[KEY + k] = v; } catch {} };
  const el = document.createElement('div'); el.style.cssText = 'all:initial'; document.documentElement.append(el);
  const root = el.attachShadow({ mode: 'closed' });
  root.innerHTML = `<style>*{box-sizing:border-box;font:600 14px/1.4 Inter,system-ui,sans-serif}[hidden]{display:none!important}.tab{position:fixed;right:0;top:40%;z-index:2147483647;background:#0f294a;color:#fff;border:0;border-radius:10px 0 0 10px;padding:11px 14px;cursor:pointer;display:flex;align-items:center;gap:9px}
aside{position:fixed;inset:0 0 0 auto;z-index:2147483647;background:#f8fafc;border-left:1px solid #cbd5e1;box-shadow:-8px 0 30px rgba(15,23,42,.12);display:flex;flex-direction:column}
header{display:flex;align-items:center;gap:8px;background:#0f294a;color:#fff;padding:6px 12px 6px 16px;min-height:42px}header span{flex:1}header button{background:transparent;color:#fff;border:1px solid rgba(255,255,255,.4);border-radius:8px;padding:4px 11px;cursor:pointer}header button:hover{background:rgba(255,255,255,.12)}
.grip{position:absolute;left:-5px;top:0;bottom:0;width:10px;cursor:ew-resize;touch-action:none}.grip:hover,.grip:focus-visible{background:rgba(217,119,6,.45)}p{margin:0;padding:18px;color:#0f172a;font-weight:400}iframe{flex:1;width:100%;border:0;background:#f8fafc}button:focus-visible,.grip:focus-visible{outline:3px solid #93b4d9;outline-offset:2px}
.ring{position:fixed;z-index:2147483645;pointer-events:none;border:3px solid #d97706;border-radius:7px;box-shadow:0 0 0 5px rgba(217,119,6,.2)}.dot{position:fixed;z-index:2147483646;pointer-events:none;width:28px;height:28px;left:0;top:0;transition:transform .4s cubic-bezier(.3,.8,.3,1);filter:drop-shadow(0 2px 4px rgba(0,0,0,.4))}@media(prefers-reduced-motion:reduce){.dot{transition:none}}</style>
  <div class="ring" hidden></div><div class="dot" hidden><svg viewBox="0 0 24 24" width="28" height="28"><path d="M4 2l16 10.5-7.2 1.4L9.2 21z" fill="#d97706" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg></div>
  <button class="tab"><svg width="24" height="24" aria-hidden="true" viewBox="0 0 64 64"><mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64"><path fill="#fff" d="M0 0h64v64H0z"/><path d="M10 25.500h44" fill="none" stroke="#000" stroke-width="2.6"/><circle cx="19" cy="52" r="12.4" fill="#000"/><circle cx="45" cy="52" r="12.4" fill="#000"/></mask><g fill="#fff"><path mask="url(#m)" d="M32 2c1.2 9 4 12.500 8.500 17.500C44.500 24 47.500 28 50 34H14c2.500-6 5.500-10 9.500-14.500C28 14.500 30.800 11 32 2zM9 37h46l-6 11H15z"/><path d="M9 52a10 10 0 1 0 20 0a10 10 0 1 0 -20 0zM15.4 52a3.6 3.6 0 1 1 7.2 0a3.6 3.6 0 1 1 -7.2 0zM35 52a10 10 0 1 0 20 0a10 10 0 1 0 -20 0zM41.4 52a3.6 3.6 0 1 1 7.2 0a3.6 3.6 0 1 1 -7.2 0z"/></g></svg>Saarathi</button><aside hidden aria-label="Saarathi"><div class="grip" role="separator" aria-orientation="vertical" aria-label="Width of the sidebar" tabindex="0"></div><header><svg width="24" height="24" aria-hidden="true" viewBox="0 0 64 64"><mask id="m" maskUnits="userSpaceOnUse" x="0" y="0" width="64" height="64"><path fill="#fff" d="M0 0h64v64H0z"/><path d="M10 25.500h44" fill="none" stroke="#000" stroke-width="2.6"/><circle cx="19" cy="52" r="12.4" fill="#000"/><circle cx="45" cy="52" r="12.4" fill="#000"/></mask><g fill="#fff"><path mask="url(#m)" d="M32 2c1.2 9 4 12.500 8.500 17.500C44.500 24 47.500 28 50 34H14c2.500-6 5.500-10 9.500-14.500C28 14.500 30.800 11 32 2zM9 37h46l-6 11H15z"/><path d="M9 52a10 10 0 1 0 20 0a10 10 0 1 0 -20 0zM15.4 52a3.6 3.6 0 1 1 7.2 0a3.6 3.6 0 1 1 -7.2 0zM35 52a10 10 0 1 0 20 0a10 10 0 1 0 -20 0zM41.4 52a3.6 3.6 0 1 1 7.2 0a3.6 3.6 0 1 1 -7.2 0z"/></g></svg><span>Saarathi</span><button class="x">Close</button></header><p hidden></p></aside>`;
  const $ = s => root.querySelector(s), aside = $('aside'), frame = document.createElement('iframe');
  frame.title = 'Saarathi'; frame.allow = 'microphone'; const pass = [...crypto.getRandomValues(new Uint8Array(16))].map(b => b.toString(16).padStart(2, '0')).join('');  // only this page and its sidebar know it
  frame.name = `saarathi|${location.origin}|${pass}`;
  const tell = m => frame.contentWindow?.postMessage({ saarathi: true, pass, ...m }, base);

  // ---- the screen beside the sidebar, including old pages made of frames
  const docs = (d = document) => [d, ...[...d.querySelectorAll('frame,iframe')].flatMap(f => { try { return f.contentDocument?.body ? docs(f.contentDocument) : []; } catch { return []; } })];
  const every = s => docs().flatMap(d => [...d.querySelectorAll(s)]);
  const seen = e => e.getClientRects().length > 0 && e.ownerDocument.defaultView.getComputedStyle(e).visibility !== 'hidden';
  const ids = new WeakMap(), things = new Map(); let n = 0;
  const idOf = e => { if (!ids.has(e)) { ids.set(e, 'b' + ++n); } things.set(ids.get(e), new WeakRef(e)); return ids.get(e); }, thing = id => { const e = things.get(id)?.deref(); return e?.isConnected ? e : null; };
  const clean = (t, max = 90) => String(t ?? '').replace(/\s+/g, ' ').trim().slice(0, max);
  const path = i => i.id ? '#' + CSS.escape(i.id) : i.name ? `[name="${CSS.escape(i.name)}"]` : '';
  function labelOf(i) {
    const by = i.getAttribute('aria-labelledby')?.split(' ').map(x => i.ownerDocument.getElementById(x)?.innerText).join(' ');
    const wrap = i.closest('label'), own = l => { const c = l.cloneNode(true); c.querySelectorAll('input,select,textarea,button,[role=alert]').forEach(x => x.remove()); return c.textContent; };
    const cell = i.closest('td,th')?.previousElementSibling, before = i.previousElementSibling;
    return clean(by || i.getAttribute('aria-label') || (i.labels?.[0] && own(i.labels[0])) || (wrap && own(wrap)) || (cell && !cell.querySelector('input,select') && cell.innerText) || (before && !before.matches('input,select,textarea,button') && before.innerText) || i.placeholder || i.title || i.name);
  }
  const SKIP = ['hidden', 'password', 'submit', 'button', 'image', 'reset', 'file', 'checkbox', 'radio'];
  function boxes() {
    const plain = every('input,select,textarea').filter(i => !SKIP.includes(i.type) && !i.disabled && !i.readOnly && seen(i)), groups = new Map();
    for (const r of every('input[type=radio]')) if (r.name && !r.disabled && seen(r)) { const k = idOf(r.form || r.ownerDocument.body) + r.name; groups.set(k, [...(groups.get(k) || []), r]); }
    return [...plain.map(i => ({ e: i, all: null })), ...[...groups.values()].map(all => ({ e: all[0], all }))].sort((a, b) => a.e.compareDocumentPosition(b.e) & 4 ? -1 : 1).slice(0, 120);
  }
  const text = (i, all) => all ? clean(labelOf(all.find(r => r.checked) || {}) || '') : i.tagName === 'SELECT' ? (i.value ? clean(i.selectedOptions[0]?.text) : '') : i.value.slice(0, 200);
  function screen() {
    const radio = all => { const f = all[0].closest('fieldset'); return clean(f?.querySelector('legend')?.innerText || all[0].closest('td')?.previousElementSibling?.innerText || all[0].name); };
    const fields = boxes().map(({ e, all }) => ({ id: idOf(e), label: all ? radio(all) : labelOf(e), kind: all ? 'radio' : e.tagName === 'SELECT' ? 'choice' : e.type === 'date' ? 'date' : e.type === 'search' ? 'search' : 'text', required: e.required || e.getAttribute('aria-required') === 'true' || /\*\s*$/.test(e.labels?.[0]?.innerText || ''),
      bad: e.getAttribute('aria-invalid') === 'true', value: all ? (all.some(r => r.checked) ? clean(labelOf(all.find(r => r.checked))) : '') : text(e), max: e.maxLength > 0 ? e.maxLength : 0, path: path(e), options: all ? all.map(labelOf) : e.tagName === 'SELECT' ? [...e.options].filter(o => o.value).slice(0, 80).map(o => clean(o.text)) : [] }));
    const press = every('button,input[type=submit],input[type=button],input[type=image],a[href],[role=button],[role=tab],[role=menuitem]').filter(seen).map(e => ({ id: idOf(e), text: clean(e.innerText || e.value || e.getAttribute('aria-label') || e.title || e.alt, 60), link: e.tagName === 'A', off: !!e.disabled || e.getAttribute('aria-disabled') === 'true' })).filter(b => b.text).slice(0, 100);
    const wrong = [...new Set(every('[role=alert],[class*=error i],[class*=invalid i],[id*=error i],.err').filter(e => seen(e) && !e.querySelector('input,select,textarea')).map(e => clean(e.innerText, 200)))].filter(Boolean).slice(0, 5);
    const said = every('[role=status],output,[class*=success i],[class*=message i],#st').filter(seen).map(e => clean(e.innerText, 200)).filter(Boolean).slice(0, 3);
    return { host: location.host + location.pathname, title: clean(document.title), heads: every('h1,h2,h3,legend,caption,.bar,[role=heading]').filter(seen).map(e => clean(e.innerText)).filter(Boolean).slice(0, 6), fields, press, wrong, said, password: every('input[type=password]').some(seen), rows: Math.max(0, ...every('table').map(t => t.rows.length)) };
  }
  let last = '', timer;
  const look = force => { if (aside.hidden) return; const s = screen(), j = JSON.stringify(s); if (force || j !== last) { last = j; tell({ screen: s }); } place(); };
  const later = () => { clearTimeout(timer); timer = setTimeout(look, 200); };
  const watch = new MutationObserver(later), watched = new WeakSet();
  const follow = () => { for (const d of docs()) if (!watched.has(d)) { watched.add(d); watch.observe(d.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['class', 'hidden', 'style', 'disabled', 'aria-invalid', 'open', 'value'] }); for (const t of ['input', 'change', 'load']) d.addEventListener(t, later, true); d.addEventListener('click', taught, true); d.addEventListener('focusin', e => { const b = aside.hidden ? null : boxes().find(b => b.e === e.target || b.all?.includes(e.target)); if (b) tell({ picked: idOf(b.e) }); }, true); d.addEventListener('scroll', place, true); } };

  // ---- pointing and typing
  let at = null, teach = null;
  function place() {
    const e = at && thing(at), on = !!e && !aside.hidden && seen(e); $('.ring').hidden = $('.dot').hidden = !on; if (!on) return;
    let r = e.getBoundingClientRect(), x = r.left, y = r.top; for (let w = e.ownerDocument.defaultView; w !== window && w.frameElement; w = w.parent) { const f = w.frameElement.getBoundingClientRect(); x += f.left; y += f.top; }
    Object.assign($('.ring').style, { left: x - 5 + 'px', top: y - 5 + 'px', width: r.width + 10 + 'px', height: r.height + 10 + 'px' }); $('.dot').style.transform = `translate(${x + Math.min(r.width * .6, 200)}px,${y + Math.min(r.height * .6, 40)}px)`;
  }
  function put(id, value) {
    const i = thing(id); if (!i || SKIP.includes(i.type) && i.type !== 'radio') return false;
    if (i.type === 'radio') { const r = [...i.ownerDocument.querySelectorAll('input[type=radio]')].find(r => r.name === i.name && labelOf(r) === value); if (!r) return false; r.checked = true; r.dispatchEvent(new Event('input', { bubbles: true })); r.dispatchEvent(new Event('change', { bubbles: true })); return true; }
    const W = i.ownerDocument.defaultView;
    if (i.tagName === 'SELECT') { const o = [...i.options].find(o => clean(o.text) === value); if (!o) return false; i.value = o.value; }
    else Object.getOwnPropertyDescriptor(i.tagName === 'TEXTAREA' ? W.HTMLTextAreaElement.prototype : W.HTMLInputElement.prototype, 'value').set.call(i, value);
    for (const t of ['input', 'change']) i.dispatchEvent(new W.Event(t, { bubbles: true }));
    return i.tagName === 'SELECT' || i.value === value;
  }
  function taught(e) { const i = teach && e.composedPath()[0], b = i && boxes().find(b => b.e === i); if (!b) return; tell({ taught: { key: teach, id: idOf(i), path: path(i) } }); teach = null; }
  const ACTS = {
    hello: () => { clearTimeout(slow); $('p').hidden = true; look(true); },
    point: m => { const moved = at !== m.id; at = m.id; const e = at && thing(at); const r = e?.getBoundingClientRect(); if (e && moved && (r.top < 60 || r.bottom > e.ownerDocument.defaultView.innerHeight - 20)) e.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'smooth' }); place(); },
    put: m => { const done = [], not = []; for (const x of m.items) (put(x.id, x.value) ? done : not).push(x.id); if (done.length) ACTS.point({ id: done.at(-1) });
      setTimeout(() => { for (const id of [...done]) { const b = boxes().find(b => idOf(b.e) === id); if (b && !(b.all ? b.all.some(r => r.checked) : b.e.value)) { done.splice(done.indexOf(id), 1); not.push(id); } } tell({ put: { done, not } }); look(true); }, 250); },  // some pages take a value back at once, so look again
    teach: m => teach = m.key,
    at: m => { clearTimeout(slow); $('p').hidden = true; if (/^\/(?!\/)/.test(m.to)) keep('At', m.to); if (!m.to.startsWith('/panel')) { at = null; place(); } },
  };
  // Not compared by e.source: Safari says it is another window after a click in the sidebar, and the message would be lost.
  addEventListener('message', e => { if (e.origin === base && e.data?.saarathi && e.data.pass === pass) ACTS[e.data.do]?.(e.data); });

  // ---- the sidebar: as wide as the person likes, and the page moves over for it
  let slow, width = +localStorage[KEY + 'Width'] || 620; const was = document.documentElement.style.marginRight;
  const size = w => { width = w; const real = Math.round(Math.min(Math.max(w, 340), Math.max(340, innerWidth * .6))); aside.style.width = real + 'px'; document.documentElement.style.marginRight = aside.hidden ? was : real + 'px'; place(); };
  const grip = $('.grip'), save = () => { try { localStorage[KEY + 'Width'] = Math.round(width); } catch {} };
  grip.onpointerdown = e => { grip.setPointerCapture(e.pointerId); frame.style.pointerEvents = 'none'; grip.onpointermove = m => size(innerWidth - m.clientX); };
  grip.onpointerup = grip.onpointercancel = () => { grip.onpointermove = null; frame.style.pointerEvents = ''; save(); };
  grip.onkeydown = e => { const d = { ArrowLeft: 40, ArrowRight: -40 }[e.key]; if (d) { e.preventDefault(); size(width + d); save(); } };
  function open() {
    aside.hidden = false; $('.tab').hidden = true; keep('Open', '1'); size(width); follow();
    if (!frame.src) { frame.src = base + (keep('At') || '/panel'); aside.append(frame); slow = setTimeout(() => { $('p').hidden = false; $('p').textContent = `Saarathi did not open here. Check that it is running, and that this address (${location.origin}) is on its list: SAARATHI_PLUGIN_SITES in Saarathi's .env file.`; }, 6000); } else look(true);
  }
  $('.x').onclick = () => { aside.hidden = true; $('.tab').hidden = false; keep('Open', '0'); teach = null; size(width); };
  $('.tab').onclick = open; addEventListener('resize', () => size(width)); addEventListener('popstate', later); setInterval(() => { if (!aside.hidden) { follow(); place(); } }, 700);
  if (keep('Open') === '1') open();  // the person moved to another page of the same application: carry on
})();

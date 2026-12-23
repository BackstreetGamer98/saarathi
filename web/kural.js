export const $ = (s, r = document) => r.querySelector(s);
export function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== 'list') e[k] = v;
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter(k => k != null && k !== false));
  return e;
}
export async function api(path, body, method) {
  const form = body instanceof FormData;
  let r;
  try {
    r = await fetch('/api' + path, { method: method || (body !== undefined ? 'POST' : 'GET'), body: body === undefined ? undefined : form ? body : JSON.stringify(body), headers: form || body === undefined ? {} : { 'Content-Type': 'application/json' } });
  } catch { throw new Error('Kural is not answering. Check that it is still running, then try again.'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(typeof j.detail === 'string' ? j.detail : 'That could not be saved. Check what you entered.'), { status: r.status });
  return j;
}
let timer;
export function toast(text) {
  let t = $('#toast');
  if (!t) document.body.append(t = h('div', { id: 'toast', role: 'status' }));
  t.textContent = text; t.hidden = false;
  clearTimeout(timer); timer = setTimeout(() => t.hidden = true, 6000);
}
export const go = fn => async (...a) => { try { await fn(...a); } catch (e) { if (e.status === 401) location.href = '/'; else toast(e.message); } };
export const money = v => v == null ? '' : '₹' + Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 });
export const show = (f, v = f.value) => v == null ? '' : f.kind === 'money' ? money(v) : String(v);
export const MARK = { green: ['●', 'ok', 'Confirmed'], amber: ['●', 'warn', 'Check'], grey: ['○', 'soft', 'Not asked yet'], red: ['▲', 'bad', 'Different'] };
export function meter(e) {
  const T = { pass: ['●', 'ok', 'Inside policy'], incomplete: ['○', 'soft', 'More details needed'], approval: ['▲', 'warn', 'Outside policy: needs senior approval'], blocked: ['▲', 'bad', 'Below the minimum rules'] }[e.status];
  return h('div', { className: 'note' }, h('p', { className: T[1] }, h('strong', {}, `${T[0]} ${T[2]}`)),
    e.issues.map(i => h('div', { style: 'margin-top:8px' }, h('p', {}, `${i.what}: ${i.actual}${i.what === 'Credit score' ? '' : i.what === 'Loan period' ? ' years' : '%'} (limit ${i.limit})`),
      i.rule && h('p', { className: 'soft small' }, `${i.rule} ${i.circular}`), i.fix && h('p', { className: 'small' }, i.fix))),
    e.hard.map(x => h('p', { className: 'small', style: 'margin-top:6px' }, 'Not met: ' + x)),
    e.look.map(x => h('p', { className: 'small', style: 'margin-top:6px' }, 'The manager will look at: ' + x)),
    e.policy_source === 'fallback' && h('p', { className: 'bad small', style: 'margin-top:8px' }, 'The policy service is not answering. Backup limits are in use.'));
}
export function speak(text, tag) {
  const voice = speechSynthesis.getVoices().find(v => v.localService && v.lang.replace('_', '-').toLowerCase().startsWith(tag.slice(0, 2)));
  if (!voice) return toast('This computer has no voice for this language yet. On a Mac, add one in System Settings under Accessibility, Spoken Content. Until then, say it to the customer in your own words.');
  const u = new SpeechSynthesisUtterance(text); u.voice = voice; u.lang = tag; u.rate = .95;
  speechSynthesis.cancel(); speechSynthesis.speak(u);
}
export async function header(allowed) {
  const user = await api('/me').catch(() => null);
  if (!user || (allowed && !allowed.includes(user.role))) { location.href = '/'; return new Promise(() => {}); }
  document.body.prepend(h('header', { className: 'top' }, h('a', { className: 'brand', href: '/' }, 'Kural'), h('span', { className: 'soft small' }, `${user.name}, ${user.title.toLowerCase()} `, h('a', { href: '/' }, 'Switch'))));
  return user;
}

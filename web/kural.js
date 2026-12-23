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
  } catch { throw new Error('Saarathi is not answering. Check that it is still running, then try again.'); }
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
  const T = { pass: ['●', 'ok', 'Inside policy'], incomplete: ['○', 'soft', 'More details needed'], approval: ['▲', 'warn', 'Outside policy: needs senior approval'], blocked: ['▲', 'bad', 'Below the minimum rules'], uncovered: ['▲', 'warn', 'No circular covers this: needs senior approval'] }[e.status];
  return h('div', { className: 'note' }, h('p', { className: T[1] }, h('strong', {}, `${T[0]} ${T[2]}`)),
    e.issues.map(i => h('div', { style: 'margin-top:8px' }, h('p', {}, `${i.what}: ${i.actual}${i.unit} (limit ${i.limit}${i.unit})`),
      i.rule && h('p', { className: 'soft small' }, `${i.rule} ${i.circular}`), i.fix && h('p', { className: 'small' }, i.fix))),
    e.hard.map(x => h('p', { className: 'small', style: 'margin-top:6px' }, 'Not met: ' + x)),
    e.look.map(x => h('p', { className: 'small', style: 'margin-top:6px' }, 'The manager will look at: ' + x)),
    e.not_covered?.length > 0 && h('p', { className: 'warn small', style: 'margin-top:8px' }, 'No circular was found for: ' + e.not_covered.join(', ') + '. This is not a pass. Two people must sign.'),
    e.subsidy && h('p', { className: 'small', style: 'margin-top:8px' }, e.subsidy),
    e.policy_source === 'fallback' && h('p', { className: 'bad small', style: 'margin-top:8px' }, 'The policy service is not answering. Backup limits are in use.'));
}
export const PEOPLE = { officer: 'field officer', legal: 'legal officer', technical: 'technical officer', cpc: 'CPC team', senior: 'senior credit head' };
export const checkState = k => k.key === 'file' && k.state === 'waiting' ? ['Sent back to the field officer', 'warn'] : !k.before_approval && !k.open && k.state === 'todo' ? ['After approval', 'soft'] : ({ todo: ['Not started', 'warn'], checked: ['Not decided', 'warn'], waiting: ['Waiting for more', 'warn'], first: ['Needs the senior head', 'warn'], cleared: ['● Cleared', 'ok'], rejected: ['▲ Not acceptable', 'bad'] }[k.state]);
export function checkDetails(k, who) {
  if (!k.data) return h('p', { className: 'note soft' }, k.open ? `Waiting for the ${PEOPLE[k.role]}.` : k.before_approval ? 'This was not done.' : 'This is done after the loan is approved.');
  return h('div', { className: 'stack' }, k.action && h('div', { className: 'note' }, h('p', { className: checkState(k)[1] }, h('strong', {}, checkState(k)[0])), h('p', {}, `${k.action}. ${who(k.decided_by)}${k.second ? ` and ${who(k.second)}` : ''}.`), k.accepted && h('p', {}, `Accepted value: ${money(k.accepted)}`), k.reason && h('p', { className: 'soft' }, k.reason)), meter(k.result),
    h('div', { className: 'list' }, k.fields.filter(f => k.data[f.key] !== '').map(f => h('div', { className: 'row' }, f.label, h('span', { className: 'v' }, f.kind === 'money' ? money(k.data[f.key]) : String(k.data[f.key]))))));
}
export function found(E) {
  if (!E.files.length) return null;
  return h('div', { className: 'list' }, E.rows.map(r => h('div', { className: 'row small' }, h('span', {}, h('span', { className: r.ok ? 'ok' : 'warn' }, r.ok ? '● ' : '▲ '), r.what), h('span', { className: 'v ' + (r.ok ? 'soft' : 'warn') }, r.ok ? 'Paper and form agree' : `Paper: ${r.paper}, form: ${r.form}`))), E.facts.map(f => h('div', { className: 'row small' }, h('span', {}, h('span', { className: f.ok ? 'soft' : 'warn' }, f.ok ? '○ ' : '▲ '), f.what), h('span', { className: 'v ' + (f.ok ? '' : 'warn') }, f.value))));
}
export function why(w) {
  const rule = r => h('div', { className: 'row', style: 'display:block' },
    r.path.length > 0 && h('p', {}, r.path.flatMap((p, i) => [i > 0 && h('span', { className: 'soft' }, ' → '), h('a', { href: '/map#' + p.id }, p.label)])),
    r.checks.map(c => h('p', { className: 'small ' + (c.ok ? 'ok' : 'warn') }, `${c.ok ? '●' : '▲'} This loan: ${c.actual}`)),
    h('p', { className: 'soft small' }, `${r.text} ${r.circular}`), r.replaced_by && h('p', { className: 'small' }, `Replaced by ${r.replaced_by}.`));
  const more = (title, note, rows, counted) => rows.length > 0 && h('details', { style: 'margin-top:14px' }, h('summary', { style: 'cursor:pointer' }, `${title} (${rows.length})`), h('p', { className: 'soft small', style: 'margin:6px 0 10px' }, note),
    h('div', { className: 'list' }, rows.map(r => { const e = rule(r); if (counted && r.counted) e.append(h('p', { className: 'small warn' }, 'Its limit still counts in the policy check above.')); return e; })));
  return h('div', { className: 'gap' }, h('h2', {}, 'Why these rules apply'), w.apply.length ? h('div', { className: 'list' }, w.apply.map(rule)) : h('p', { className: 'note soft' }, 'No sorted rule applies to this loan.'),
    more('May apply', 'These depend on a detail that is not known.', w.unsure, true), more('Not for this loan', 'These are about something else, or were replaced.', w.other, true),
    more('Not sorted yet', 'Saarathi could not tell what these rules are about. Read them yourself.', w.unsorted, true));
}
export function speak(text, tag) {
  const voice = speechSynthesis.getVoices().find(v => v.localService && v.lang.replace('_', '-').toLowerCase().startsWith(tag.slice(0, 2)));
  if (!voice) return toast('This computer has no voice for this language yet. On a Mac, add one in System Settings under Accessibility, Spoken Content. Until then, say it to the customer in your own words.');
  const u = new SpeechSynthesisUtterance(text); u.voice = voice; u.lang = tag; u.rate = .95;
  speechSynthesis.cancel(); speechSynthesis.speak(u);
}
const DESK = ['credit', 'senior', 'cpc'], LINKS = [['/overview', 'Overview', DESK], ['/field', 'Loans', ['officer']], ['/desk', 'Cases', DESK], ['/checks', 'Checks', ['legal', 'technical']], ['/accounts', 'Loan accounts', ['service', ...DESK, 'collector', 'collhead']], ['/expert', 'Policy desk', ['expert']], ['/projects', 'Builder projects', ['projects', 'legal', 'technical', ...DESK]], ['/dealers', 'Dealers', ['projects', ...DESK]],
  ['/requests', 'Requests', ['officer', 'service', 'projects', 'legal', 'technical', 'collhead', 'expert', ...DESK]], ['/records', 'Records', ['expert', 'collhead', ...DESK]], ['/ask', 'Ask about policy'], ['/map', 'Policy map']];
const GUIDE = { '/field': 'Pick a loan and a language. The customer talks, the form fills in, and the officer checks every line before sending it.', '/desk': 'Each case shows what the customer asked for, which circulars apply and who has to sign. Software never approves a loan.', '/overview': 'The cases that need attention most are at the top: long waits, large loans and anything outside policy.',
  '/checks': 'Checks that must be cleared before a loan is approved or paid. The limits come from circulars.', '/accounts': 'Loans that have been paid out. Requests, missed EMIs and papers still due are handled here.', '/projects': 'A builder is paid only as fast as the building goes up. Stopping a project stops its home loans too.', '/dealers': 'Advances against the stock in a dealer’s yard, each with a date to pay it back.',
  '/requests': 'New kinds of request can be set up here without code. The senior credit head turns them on.', '/records': 'Everything anyone did, in order. It can’t be edited without this page noticing.', '/ask': 'Answers come from the circulars and name them. If no circular covers the question, it goes to the policy expert.', '/map': 'How policy fits together: loans, rules, papers and approvers.', '/expert': 'The policy expert answers open questions and adds circulars. A new limit reaches loan checks in seconds.' };
export async function header(allowed) {
  const user = await api('/me').catch(() => null);
  if (!user || (allowed && !allowed.includes(user.role))) { location.href = '/'; return new Promise(() => {}); }
  const all = LINKS.filter(([, , who]) => !who || who.includes(user.role)), first = all.slice(0, 4), rest = all.slice(4), link = ([href, text]) => h('a', { href, style: 'margin-right:20px' + (location.pathname === href ? ';font-weight:600' : '') }, text), said = GUIDE[location.pathname];
  const tip = h('p', { className: 'note small', style: 'max-width:1032px;margin:20px auto -8px', hidden: localStorage.guide !== '1' }, said || '');
  document.body.prepend(h('header', { className: 'top' }, h('a', { className: 'brand', href: '/' }, 'Saarathi'), h('span', { className: 'soft small', style: 'display:flex;align-items:center' }, first.map(link), rest.length > 0 && h('details', { className: 'more' }, h('summary', {}, 'More'), h('div', { className: 'list' }, rest.map(([href, text]) => h('a', { className: 'row', href }, text)))),
    said && h('button', { className: 'small', style: 'margin-right:16px', onclick: () => { tip.hidden = !tip.hidden; localStorage.guide = tip.hidden ? '0' : '1'; } }, 'Guide'), h('span', {}, `${user.name}, ${user.title.replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase())} `, h('a', { href: '/' }, 'Switch')))), said ? tip : '');
  return user;
}

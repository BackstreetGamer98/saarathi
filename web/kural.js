export const $ = (s, r = document) => r.querySelector(s);
export function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== 'list') e[k] = v;
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  e.append(...kids.flat(2).filter(k => k != null && k !== false));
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
const DESK = ['credit', 'senior', 'cpc'], ALL = null;
const I = (...d) => d.map(x => `<path d="${x}"/>`).join('');
const PAGES = [  // address, name, who may open it, icon, one plain sentence
  ['/overview', 'Overview', DESK, I('M4 20V10', 'M10 20V4', 'M16 20v-7', 'M21 20H3'), 'What needs attention first: long waits, large loans and anything outside policy.'],
  ['/field', 'Loans', ['officer'], I('M12 5v14', 'M5 12h14', 'M12 21a9 9 0 100-18 9 9 0 000 18z'), 'Start a new loan, or see what happened to one you sent.'],
  ['/desk', 'Cases', DESK, I('M4 7a2 2 0 012-2h4l2 2h6a2 2 0 012 2v8a2 2 0 01-2 2H6a2 2 0 01-2-2z'), 'Loans waiting for a decision or for payment. Open one to see what it is, why it is here and who acts next.'],
  ['/checks', 'Checks', ['legal', 'technical', 'officer', 'cpc'], I('M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z', 'M9 12l2 2 4-4'), 'Facts to check before a loan is approved or paid.'],
  ['/accounts', 'Loan accounts', ['service', ...DESK, 'collector', 'collhead'], I('M3 7h18v11H3z', 'M3 11h18', 'M7 15h3'), 'Loans that are already paid out: EMIs, requests and papers still due.'],
  ['/projects', 'Builder projects', ['projects', 'legal', 'technical', ...DESK], I('M5 21V5l8-2v18', 'M13 9l6 2v10', 'M3 21h18', 'M8 8h2M8 12h2M8 16h2'), 'A builder is paid only as fast as the building goes up.'],
  ['/dealers', 'Dealers', ['projects', ...DESK], I('M4 16v-4l2-5h12l2 5v4z', 'M4 12h16', 'M7 19v-3M17 19v-3'), 'Money lent to vehicle dealers against the stock in their yard.'],
  ['/requests', 'Other requests', ['officer', 'service', 'projects', 'legal', 'technical', 'collhead', 'expert', ...DESK], I('M7 3h7l4 4v14H7z', 'M14 3v4h4', 'M10 12h5M10 16h5'), 'Kinds of request your own team set up, such as a loan for solar panels.'],
  ['/expert', 'Policy desk', ['expert'], I('M5 4h11a3 3 0 013 3v13H8a3 3 0 01-3-3z', 'M9 9h6M9 13h6'), 'Answer open questions and add circulars. A new limit reaches loan checks in seconds.'],
  ['/ask', 'Ask about policy', ALL, I('M4 5h16v11H9l-5 4z', 'M8 10h8'), 'Ask in your own words. Answers come only from the circulars.'],
  ['/map', 'Policy map', ALL, I('M12 7a2 2 0 100-4 2 2 0 000 4z', 'M6 21a2 2 0 100-4 2 2 0 000 4z', 'M18 21a2 2 0 100-4 2 2 0 000 4z', 'M12 7v4M6 17v-2l6-4 6 4v2'), 'How loans, rules, papers and approvers fit together.'],
  ['/records', 'Records', ['expert', 'collhead', ...DESK], I('M12 21a9 9 0 100-18 9 9 0 000 18z', 'M12 7v5l3 2'), 'Everything anyone did, in order. Nothing here can be changed quietly.'],
];
export const HOME = { officer: '/field', expert: '/expert', legal: '/checks', technical: '/checks', service: '/accounts', projects: '/projects', collector: '/accounts', collhead: '/accounts' };
export const face = name => h('span', { className: 'face', 'aria-hidden': 'true' }, name[0]);
export let crew = [], me = null;
export const holder = role => crew.find(u => u.role === role) || { name: 'Someone', title: '' };
const low = s => s.replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase());
export const job = role => low(holder(role).title);
const visit = to => { const next = new URL(to || '/desk', location.href), here = next.pathname === location.pathname; location.href = next; if (here) location.reload(); };
export async function become(u, to) { await api('/login', { user: u.id }); visit(to || HOME[u.role]); }
export async function header(allowed) {
  const user = await api('/me').catch(() => null);
  if (!user || (allowed && !allowed.includes(user.role))) { location.href = '/'; return new Promise(() => {}); }
  crew = (await api('/setup')).users; me = user;
  const here = PAGES.find(p => p[0] === location.pathname), icon = d => { const s = h('span', { style: 'display:contents' }); s.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`; return s; };
  const side = h('nav', { className: 'side', 'aria-label': 'Pages' }, h('a', { className: 'brand', href: '/' }, h('img', { src: '/web/icon.svg', alt: '' }), 'Saarathi'),
    PAGES.filter(p => !p[2] || p[2].includes(user.role)).sort((a, b) => (b[0] === HOME[user.role]) - (a[0] === HOME[user.role])).map(([href, text, , d]) => h('a', { className: 'go' + (location.pathname === href ? ' on' : ''), href, 'aria-current': location.pathname === href && 'page' }, icon(d), text)),
    h('div', { className: 'me' }, face(user.name), h('span', {}, h('strong', {}, user.name), h('br'), h('span', { className: 'soft', style: 'font-size:13px' }, user.title), h('br'), h('a', { href: '/' }, 'Switch person'))));
  document.body.classList.add('in');
  document.body.prepend(side, here ? h('header', { className: 'topbar', id: 'topbar' }, h('h1', {}, here[1]), h('p', {}, here[4])) : '');
  return user;
}
// ---- explaining a case
const CAN = (role, page) => { const p = PAGES.find(p => p[0] === page); return !p || !p[2] || p[2].includes(role); };
function goto(t, id) {  // where this person does this step
  const page = location.pathname;
  if (['/field', '/desk', '/checks', '/letter'].includes(page)) return t.role === 'officer' ? t.check ? `/checks#${id}/${t.check}` : `/field#${id}` : ['legal', 'technical'].includes(t.role) ? `/checks#${id}${t.check ? '/' + t.check : ''}` : `/desk#${id}`;
  return CAN(t.role, page) ? `${page}#${id}${t.check && !['/requests'].includes(page) ? '/' + t.check : ''}` : null;
}
const TICK = '✓';
export const road = steps => h('ol', { className: 'road' }, steps.map(s => h('li', { className: s.state, 'aria-current': s.state === 'now' && 'step' }, h('i', { 'aria-hidden': 'true' }, s.state === 'done' ? TICK : s.state === 'stopped' ? '✕' : ''), h('b', {}, s.label), s.who, h('span', { hidden: true }, s.state))));
export function story(s, id, note) {
  const turn = [...s.turn].sort((a, b) => (b.role === me.role) - (a.role === me.role)), mine = turn.some(t => t.role === me.role);
  return h('section', { className: 'story', 'aria-label': 'What is happening' }, s.steps.length > 0 && road(s.steps), h('div', { className: 'say' }, h('p', { className: 'big' }, s.now), h('p', { className: 'then' }, h('strong', {}, 'Next: '), s.then), note),
    h('div', { className: 'turns' }, turn.length ? turn.map(t => { const u = holder(t.role), my = t.role === me.role, to = goto(t, id);
      return h('div', { className: 'turn' + (my ? ' me' : '') }, face(u.name), h('div', {}, h('strong', {}, my ? 'Your turn' : `Waiting for ${u.name}`), h('br'), h('span', { className: my ? '' : 'soft' }, my ? t.do + '.' : `${u.title}. ${t.do}.`)),
        my && to && t.check && to !== location.pathname + location.hash && h('button', { className: 'main small', onclick: () => visit(to) }, 'Start'), !my && to && h('button', { className: 'small', title: 'Practice only: carry on as this person', onclick: go(() => become(u, to)) }, `Continue as ${u.name}`)); }) : h('div', { className: 'turn' }, h('span', { className: 'soft' }, 'Nobody has anything to do here now.')),
      !mine && turn.length > 0 && h('p', { className: 'soft small', style: 'padding:4px 24px 12px' }, `Nothing for you to do now, ${me.name}. You can still open and read everything.`)));
}
export function numbers(rows) {
  if (!rows.length) return null;
  return h('div', { className: 'nums' }, rows.map(n => { const low = n.key === 'cibil_score' ? 300 : 0, top = n.key === 'cibil_score' ? 900 : Math.max(n.limit * 1.25, n.actual * 1.1), at = x => Math.max(0, Math.min(100, 100 * (x - low) / (top - low)));
    return h('div', { className: 'num' + (n.ok ? '' : ' over') }, h('div', { className: 'top' }, h('span', { className: 'soft small' }, n.label), h('span', { className: 'chip ' + (n.ok ? 'ok' : 'warn') }, n.ok ? '● Fine' : n.most ? '▲ Too high' : '▲ Too low')), h('b', {}, `${n.actual}${n.unit}`),
      h('div', { className: 'scale', role: 'img', 'aria-label': `${n.actual}, limit ${n.limit}` }, h('span', { style: `width:${at(n.actual)}%` }), h('em', { style: `left:${at(n.limit)}%`, title: `Limit ${n.limit}${n.unit}` })), h('p', { className: 'small' }, n.says, ' ', h('span', { className: 'soft' }, n.rule))); }));
}
export const sec = (title, side, open, ...kids) => h('details', { className: 'sec', open: !!open }, h('summary', {}, title, side && (Array.isArray(side) ? h('span', { className: 'chip ' + side[1] }, side[0]) : h('span', { className: 'soft' }, side))), h('div', { className: 'body' }, kids));
// Who does what for one kind of step, with the present state marked. `why` says why this person can't act now.
export const path = (steps, state) => h('ol', { className: 'path' }, steps.map(s => { const u = holder(s.role); return h('li', { className: state != null && s.when.includes(state) ? 'now' : '' }, face(u.name), h('span', {}, h('strong', {}, s.role === me.role ? `${u.name} (you)` : u.name), h('span', { className: 'soft' }, `, ${low(u.title)}`), h('br'), h('span', { className: 'small' }, s.do + '.'))); }));
export function locked(k, asker, why) {
  const u = holder(asker), mine = asker === me.role;
  return h('div', { className: 'stack' }, h('div', { className: 'note' }, h('p', { style: 'font-size:19px;font-weight:500' }, why || (mine ? 'This can’t be started now.' : `Only ${u.name} can start this.`)), h('p', { className: 'soft', style: 'margin-top:6px' }, mine ? 'It opens by itself when the earlier step is finished.' : `${u.name} is the ${low(u.title)}. Different people ask, decide and pay, so that nobody can do it all alone.${k.path.some(s => s.role === me.role) ? ' It comes to you when it is your turn.' : ''}`),
    !mine && !why && h('button', { style: 'padding-left:0', onclick: go(() => become(u, location.pathname + location.hash)) }, `Continue as ${u.name}`)), h('div', {}, h('h2', {}, 'How it goes'), path(k.path)));
}
export const about = k => k.about ? h('p', { className: 'soft', style: 'margin:-12px 0 20px' }, k.about) : null;
// The list on the left: your turn first, then with others, then finished.
export function grouped(box, rows, empty) {
  const G = [['Your turn', rows.filter(r => r.mine)], ['With someone else', rows.filter(r => !r.mine && !r.over)], ['Finished', rows.filter(r => !r.mine && r.over)]].filter(g => g[1].length);
  box.className = ''; box.replaceChildren(...(G.length ? G.flatMap(([t, rs]) => [h('p', { className: 'group' }, t, h('span', {}, String(rs.length))), h('div', { className: 'list' }, rs.map(r => r.el))]) : [h('p', { className: 'note soft' }, empty)]));
}
export const empty = (title, text) => h('div', { className: 'empty' }, h('strong', {}, title), text);
const WORDS = { 'KYC': 'Know your customer: papers that prove who the customer is.', 'RERA': 'The government body that registers building projects and protects buyers.', 'CERSAI': 'The national register of mortgages. Filing there tells every lender that the property stands behind this loan.', 'CPC': 'The central team that checks papers and releases money.', 'EMI': 'The fixed amount the customer pays every month.', 'Loan to value': 'How much of the price we lend. 75% means the customer pays 25% from their own money.',
  'NOC': 'A letter from the earlier lender saying nothing is owed to them any more.', 'e-NACH': 'The customer’s permission for the EMI to leave their bank account by itself every month.', 'RC': 'The vehicle’s registration certificate.', 'GST': 'Tax added to a fee.', 'circular': 'A written rule from head office. Every limit here comes from one.', 'Mortgage': 'The customer keeps the property, but we can claim it if the loan is not repaid.', 'Outside policy': 'At least one number breaks a limit. It can still go ahead, but only if two people sign.', 'Credit score': 'A number from 300 to 900 that shows how well someone repaid loans before. Higher is better.', 'Balance': 'What the customer still has to repay.', 'Settle': 'Ending a loan for less than what is owed.' };
export function words(box) {  // explains the hard words that are really on this page
  box.querySelector('.words')?.closest('details').remove();
  const text = box.textContent, has = Object.entries(WORDS).filter(([w]) => new RegExp(`(^|[^A-Za-z])${w}`, w === w.toUpperCase() ? '' : 'i').test(text));
  if (has.length) box.append(sec('Words used here', String(has.length), false, h('dl', { className: 'words' }, has.map(([w, m]) => h('div', {}, h('dt', {}, w.startsWith('e-') ? w : w[0].toUpperCase() + w.slice(1)), h('dd', {}, m))))));
}

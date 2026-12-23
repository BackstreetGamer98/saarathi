import { $, h, api, toast, go, money, meter, header, checkState } from '/web/kural.js';
const user = await header(['projects', 'legal', 'technical', 'credit', 'senior', 'cpc']), setup = await api('/setup');
const who = id => setup.users.find(u => u.id === id)?.name ?? id;
const TEAM = { projects: 'project finance officer', legal: 'legal officer', credit: 'credit manager', senior: 'senior credit head' };
let [open, key] = location.hash.slice(1).split('/'), p = null;
const mine = x => x.waiting_for.includes(user.role), day = d => d.split('-').reverse().join('/');
const box = (label, i) => h('label', { className: 'soft small' }, label, i);
const rows = pairs => h('div', { className: 'list' }, pairs.filter(Boolean).map(([a, b, cls]) => h('div', { className: 'row' }, a, h('span', { className: 'v ' + (cls || '') }, b))));
const back = title => [h('button', { style: 'padding-left:0', onclick: () => { key = null; open === 'new' ? start() : draw(); } }, '‹ ' + (p?.name || 'Back')), h('h1', { style: 'margin-bottom:20px' }, title)];
async function list() {
  const all = await api('/projects');
  all.sort((a, b) => mine(b) - mine(a));
  $('#list').replaceChildren(...all.map(x => h('button', { className: 'row' + (x.id === open ? ' on' : ''), onclick: go(() => pick(x.id)) }, h('span', {}, x.name, h('br'), h('span', { className: 'soft small' }, `${x.builder}, ${x.city}`)), h('span', { className: 'small v ' + (x.stopped ? 'bad' : mine(x) ? 'warn' : 'soft') }, x.stopped ? 'Stopped' : mine(x) ? 'To do' : { rejected: 'Not accepted', finished: 'Fully paid' }[x.state] || (x.ready ? 'Checked' : 'In progress')))),
    user.role === 'projects' ? h('button', { className: 'row', style: 'color:var(--accent)', onclick: add }, 'Add a project') : all.length ? '' : h('p', { className: 'row soft' }, 'No projects yet. The project finance officer adds them.'));
}
const start = () => { p = null; open = ''; history.replaceState(null, '', '/projects'); $('#case').replaceChildren(h('p', { className: 'soft' }, 'Choose a project.')); };
async function pick(id, k = null) { open = id; key = k; p = await api('/projects/' + id); await list(); draw(); }
const act = fn => go(async () => { try { p = await fn(); } catch (e) { if (p) { p = await api('/projects/' + open).catch(() => p); draw(); } throw e; } open = p.id; await list(); draw(); });
const make = (f, v) => f.kind === 'choice' ? h('select', { 'aria-label': f.label }, h('option', { value: '' }, 'Choose'), f.options.map(o => h('option', { selected: o === v }, o))) : h('input', { type: f.kind === 'date' ? 'date' : 'text', inputMode: ['text', 'date'].includes(f.kind) ? 'text' : 'numeric', value: v ?? '', 'aria-label': f.label });
const grid = (fields, inputs, d = {}) => h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:end' }, fields.map(f => box(f.label, inputs[f.key] = make(f, d[f.key]))));
const read = inputs => Object.fromEntries(Object.entries(inputs).map(([a, i]) => [a, i.value]));
function add() {
  p = null; open = 'new'; const i = {}, F = [['name', 'Project name'], ['builder', 'Builder'], ['city', 'Town or city'], ['flats', 'Number of flats']].map(([key, label]) => ({ key, label, kind: key === 'flats' ? 'number' : 'text' }));
  $('#case').replaceChildren(h('h1', { style: 'margin-bottom:20px' }, 'New project'), h('div', { className: 'stack' }, h('div', {}, h('button', { className: 'quiet', onclick: () => { const v = { name: 'Sai Heights', builder: 'Sai Constructions', city: 'Coimbatore', flats: 80 }; for (const k in v) i[k].value = v[k]; } }, 'Practice project')), grid(F, i), h('div', {}, h('button', { className: 'main', onclick: act(() => api('/projects', read(i))) }, 'Add the project'))));
}
function draw() {
  history.replaceState(null, '', '#' + open + (key ? '/' + key : ''));
  if (key === 'work') return work();
  if (key) return item(p.kinds.find(k => k.key === key));
  const S = p.stopped, state = k => { const it = p.items[k.key]; return !it ? [k.open ? 'Not started' : k.key === 'payment' ? 'After the loan is approved' : '', k.open ? 'warn' : 'soft'] : k.key === 'payment' && it.state === 'cleared' ? ['Ready to release', 'warn'] : checkState({ ...it, before_approval: true }); };
  $('#case').replaceChildren(h('h1', {}, p.name), h('p', { className: 'soft small', style: 'margin:4px 0 20px' }, `${p.builder}, ${p.city}, ${p.flats} flats`), ...[
    S && h('div', { className: 'note', style: 'margin-bottom:20px' }, h('p', { className: 'bad' }, h('strong', {}, '▲ Stopped')), h('p', {}, `${who(S.by)}, ${day(S.on)}: ${S.reason}`), h('p', { className: 'soft small' }, 'No payments, and no approvals or payments on home loans for flats here.')),
    p.limit && rows([['Project loan', money(p.limit)], ['Paid out', money(p.released)], ['Left', money(p.left)], ['Work certified', p.work ? `${p.work.done}%, visited ${day(p.work.visited)}` : 'Not yet', p.work ? '' : 'warn'], p.state === 'approved' && ['Most that can be paid now', money(p.most_now)]]),
    h('h2', { className: p.limit ? 'gap' : '' }, 'Checks and decisions'),
    h('div', { className: 'list' }, p.kinds.map(k => { const [t, cls] = state(k); return h('button', { className: 'row', disabled: !p.items[k.key] && !(k.open && k.filled_by === user.role), onclick: () => { key = k.key; draw(); } }, k.label, h('span', { className: 'small ' + cls }, t)); }),
      h('button', { className: 'row', disabled: user.role !== 'technical' || !['new', 'approved'].includes(p.state), onclick: () => { key = 'work'; draw(); } }, 'Building work', h('span', { className: 'small soft' }, p.work ? `${p.work.done}% certified` : 'Not certified yet'))),
    p.paid.length > 0 && h('div', { className: 'gap' }, h('h2', {}, 'Payments released'), rows(p.paid.map(x => [`${day(x.on)}, at ${x.work}% of the work`, money(x.amount)]))),
    p.homes.length > 0 && h('div', { className: 'gap' }, h('h2', {}, 'Home loans here'), rows(p.homes.map(x => [x.name, x.case_id]))),
    stopper()].filter(Boolean));
}
function stopper() {
  const S = p.stopped; if (!['projects', 'legal', 'technical', 'credit', 'senior'].includes(user.role) || ['rejected', 'finished'].includes(p.state) || S && user.role !== 'senior') return null;
  const why = h('textarea', { placeholder: 'Reason', 'aria-label': 'Reason' });
  return h('details', { className: 'gap', open: !!S }, h('summary', { style: 'cursor:pointer' }, S ? 'Restart this project' : 'Stop this project'), h('div', { className: 'stack', style: 'margin-top:10px' }, why, h('div', {}, h('button', { className: 'quiet', onclick: act(() => api(`/projects/${open}/${S ? 'restart' : 'stop'}`, { reason: why.value })) }, S ? 'Restart' : 'Stop the project'))));
}
const details = (k, d) => rows(k.fields.filter(f => d[f.key] !== '').map(f => [f.label, f.kind.startsWith('money') ? money(d[f.key]) : f.kind === 'date' ? day(d[f.key]) : String(d[f.key])]));
function item(k) {
  const it = p.items[k.key], s = h('div', { className: 'stack' }), fills = k.filled_by === user.role && k.open, decides = it && (it.state === 'first' ? 'senior' : k.role) === user.role;
  if (!it && !fills) { key = null; return draw(); }
  if (it?.action) s.append(h('div', { className: 'note' }, h('p', { className: checkState({ ...it, before_approval: true })[1] }, h('strong', {}, checkState({ ...it, before_approval: true })[0])), h('p', {}, `${it.action}. ${who(it.decided_by)}${it.second ? ` and ${who(it.second)}` : ''}.`), it.reason && h('p', { className: 'soft' }, it.reason)));
  if (fills && it?.state !== 'cleared' || fills && k.key === 'rera') s.append(form(k, it));
  else s.append(meter(it.state === 'first' ? it.final_result : it.result), it.final && it.final.amount !== it.data.amount ? rows([['Approved amount', money(it.final.amount)]]) : '', details(k, it.data));
  if (decides && it.state === 'checked') decide(k, it, s);
  if (decides && it.state === 'first') sign(k, s);
  if (k.key === 'payment' && it?.state === 'cleared' && user.role === 'cpc') s.append(h('div', {}, h('button', { className: 'main', onclick: () => confirm(`Release ${money(it.final.amount)} to ${p.builder}?`) && act(async () => { const r = await api(`/projects/${open}/release`, { rev: p.rev }); key = null; toast('Release recorded. The existing payment system still sends the money.'); return r; })() }, `Release ${money(it.final.amount)}`)));
  $('#case').replaceChildren(...back(k.label), s);
}
function form(k, it) {
  const inputs = {}, save = act(() => api(`/projects/${open}/items/${k.key}`, read(inputs))), ready = it?.state === 'checked';
  const fill = good => go(async () => { const v = await api(`/projects/${open}/practice/${k.key}?good=${good}`); for (const a in inputs) inputs[a].value = v[a] ?? ''; await save(); });
  return h('div', { className: 'stack' }, h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: fill(true) }, 'Practice details in order'), h('button', { className: 'quiet', onclick: fill(false) }, 'Practice details with a problem')),
    k.key === 'payment' && p.most_now > 0 && h('p', { className: 'soft' }, `The certified work allows up to ${money(p.most_now)} now.`), grid(k.fields, inputs, it?.data),
    h('div', {}, h('button', { className: ready ? 'quiet' : 'main', onclick: save }, ready ? 'Check again' : it?.state === 'cleared' ? 'Check RERA again' : k.role === user.role ? 'Check against policy' : `Check and send to the ${TEAM[k.role]}`)), ready && meter(it.result), ready && k.role !== user.role && h('p', { className: 'note ok' }, `● Sent to the ${TEAM[k.role]}.`));
}
function decide(k, it, into) {
  let choice = null; const bad = it.result.hard.length > 0, clears = a => !['hold', 'reject'].includes(a.kind);
  const why = h('textarea', { placeholder: 'Reason', 'aria-label': 'Reason' }), value = h('input', { inputMode: 'numeric', placeholder: 'Approved amount (₹)', 'aria-label': 'Approved amount (₹)', hidden: true }), btn = h('button', { className: 'main', disabled: true }, 'Choose an answer');
  btn.onclick = () => { if (choice.kind === 'reject' && k.key !== 'payment' && !confirm('Are you sure? This check can not be opened again.')) return; act(async () => { const r = await api(`/projects/${open}/items/${k.key}/decide`, { action: choice.name, rev: p.rev, reason: why.value, value: choice.kind === 'value' ? parseInt(value.value.replace(/\D/g, '')) || 0 : null }); toast(r.items[k.key]?.state === 'first' ? 'Signed. The senior credit head must also sign.' : 'Saved.'); key = null; return r; })(); };
  into.append(h('div', { className: 'list', role: 'radiogroup', 'aria-label': 'Answer' }, k.actions.map(a => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'radio', name: 'a', disabled: bad && clears(a), style: 'width:20px;min-height:20px', onchange: () => { choice = a; value.hidden = a.kind !== 'value'; btn.disabled = false; btn.textContent = clears(a) ? 'Sign' : 'Save this answer'; } }),
    h('span', {}, a.label, bad && clears(a) && h('span', { className: 'bad small' }, h('br'), 'Not possible while a basic rule is not met'))))), value, why, h('div', {}, btn));
}
function sign(k, into) {
  const why = h('textarea', { placeholder: 'Reason, if you send it back', 'aria-label': 'Reason' }), say = action => act(async () => { const r = await api(`/projects/${open}/items/${k.key}/decide`, { action, rev: p.rev, reason: why.value }); key = null; toast('Saved.'); return r; });
  into.append(why, h('div', { className: 'bar' }, h('button', { className: 'main', onclick: say('AGREE') }, 'Agree and sign'), h('button', { className: 'quiet', onclick: say('SEND_BACK') }, 'Send it back')));
}
function work() {
  const inputs = {}; if (user.role !== 'technical') { key = null; return draw(); }
  $('#case').replaceChildren(...back('Building work'), h('div', { className: 'stack' }, p.work && h('p', { className: 'soft' }, `${p.work.done}% certified by ${who(p.work.by)} after a visit on ${day(p.work.visited)}.`) || '',
    h('div', {}, h('button', { className: 'quiet', onclick: go(async () => { const v = await api(`/projects/${open}/practice/work`); for (const a in inputs) inputs[a].value = v[a]; }) }, 'Practice visit')), grid(p.work_fields, inputs), h('div', {}, h('button', { className: 'main', onclick: act(async () => { const r = await api(`/projects/${open}/work`, read(inputs)); key = null; toast('Certified.'); return r; }) }, 'Certify the work'))));
}
await go(async () => { await list(); if (open) await pick(open, key); else start(); })();

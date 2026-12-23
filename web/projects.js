import { $, h, api, toast, go, money, header, checkState } from '/web/kural.js';
import { box, day, grid, read, rows, steps } from '/web/items.js';
const user = await header(['projects', 'legal', 'technical', 'credit', 'senior', 'cpc']), setup = await api('/setup');
const who = id => setup.users.find(u => u.id === id)?.name ?? id;
let [open, key] = location.hash.slice(1).split('/'), p = null;
const mine = x => x.waiting_for.includes(user.role);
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
function item(k) {
  const s = steps(k, { p, url: '/projects/' + open, user, who, act, back: () => key = null, hint: k => k.key === 'payment' && p.most_now > 0 ? `The certified work allows up to ${money(p.most_now)} now.` : '',
    release: { key: 'payment', ask: it => `Release ${money(it.final.amount)} to ${p.builder}?`, done: 'Release recorded. The existing payment system still sends the money.' } });
  if (!s) { key = null; return draw(); }
  $('#case').replaceChildren(...back(k.label), s);
}
function work() {
  const inputs = {}; if (user.role !== 'technical') { key = null; return draw(); }
  $('#case').replaceChildren(...back('Building work'), h('div', { className: 'stack' }, p.work && h('p', { className: 'soft' }, `${p.work.done}% certified by ${who(p.work.by)} after a visit on ${day(p.work.visited)}.`) || '',
    h('div', {}, h('button', { className: 'quiet', onclick: go(async () => { const v = await api(`/projects/${open}/practice/work`); for (const a in inputs) inputs[a].value = v[a]; }) }, 'Practice visit')), grid(p.work_fields, inputs), h('div', {}, h('button', { className: 'main', onclick: act(async () => { const r = await api(`/projects/${open}/work`, read(inputs)); key = null; toast('Certified.'); return r; }) }, 'Certify the work'))));
}
await go(async () => { await list(); if (open) await pick(open, key); else start(); })();

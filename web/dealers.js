import { $, h, api, toast, go, money, header, story, locked, about, sec, words, grouped, empty, holder, path, mine as own } from '/web/saarathi.js';
import { box, day, grid, read, rows, state, steps } from '/web/items.js';
const user = await header(['projects', 'credit', 'senior', 'cpc']), setup = await api('/setup');
const who = id => setup.users.find(u => u.id === id)?.name ?? id;
let [open, key] = location.hash.slice(1).split('/'), p = null;
const mine = x => x.waiting_for.includes(user.role);
async function list() {
  const all = await api('/dealers');
  const list = $('#list');
  grouped(list, all.map(x => ({ mine: mine(x), over: ['rejected', 'finished'].includes(x.state), el: h('button', { className: 'row' + (x.id === open ? ' on' : ''), onclick: go(() => pick(x.id)) }, h('span', {}, x.name, h('br'), h('span', { className: 'soft small' }, `${x.sells}, ${x.city}`)), h('span', { className: 'small v ' + (x.stopped || x.late ? 'bad' : mine(x) ? 'warn' : 'soft') }, x.stopped ? 'Stopped' : x.late ? 'Overdue' : mine(x) ? 'To do' : x.state === 'rejected' ? 'Not accepted' : money(x.owed))) })), 'No dealers yet. The finance officer adds them.');
  if (user.role === 'projects') list.append(h('button', { className: 'quiet', style: 'width:100%;margin-top:16px', onclick: add }, 'Add a dealer'));
}
const start = () => { p = null; open = ''; history.replaceState(null, '', '/dealers'); $('#case').replaceChildren(empty('Choose a dealer', 'It will show what the dealer owes and what can be lent.')); };
async function pick(id, k = null) { open = id; key = k; p = await api('/dealers/' + id); await list(); draw(); }
const act = fn => go(async () => { try { p = await fn(); } catch (e) { if (p) { p = await api('/dealers/' + open).catch(() => p); draw(); } throw e; } open = p.id; await list(); draw(); });
function add() {
  p = null; open = 'new'; const i = {}, F = [{ key: 'name', label: "Dealer's name", kind: 'text' }, { key: 'city', label: 'Town or city', kind: 'text' }, { key: 'sells', label: 'What they sell', kind: 'choice', options: ['Commercial vehicles', 'Cars', 'Tractors', 'Construction equipment'] }];
  $('#case').replaceChildren(h('h1', { style: 'margin-bottom:20px' }, 'New dealer'), h('div', { className: 'stack' }, h('div', {}, h('button', { className: 'quiet', onclick: () => { const v = { name: 'Sri Balaji Motors', city: 'Madurai', sells: 'Commercial vehicles' }; for (const k in v) i[k].value = v[k]; } }, 'Practice dealer')), grid(F, i), h('div', {}, h('button', { className: 'main', onclick: act(() => api('/dealers', read(i))) }, 'Add the dealer'))));
}
function draw() {
  history.replaceState(null, '', '#' + open + (key ? '/' + key : ''));
  if (key) { const k = p.kinds.find(k => k.key === key), s = steps(k, { p, url: '/dealers/' + open, user, who, act, back: () => key = null, hint: k => k.key === 'advance' ? `${money(p.free)} of the limit is free.` : '', release: { key: 'advance', ask: it => `Release ${money(it.final.amount)} to ${p.name}?`, done: 'Release recorded. The existing payment system still sends the money.' } });
    $('#case').replaceChildren(h('button', { style: 'padding-left:0', onclick: () => { key = null; draw(); } }, '‹ ' + p.name), h('h1', { style: 'margin-bottom:20px' }, k.label), about(k) || '', s ? h('div', { className: 'stack' }, s, sec('How this goes', 'Who does what', false, path(k.path, p.items[k.key]?.state ?? ''))) : locked(k, k.filled_by, k.open ? '' : k.key === 'advance' ? p.limit ? 'The limit is fully used, so no new advance can be given.' : 'An advance can be given only after the dealer has a limit.' : 'This can’t be started now.')); return words($('#case')); }
  const S = p.stopped, say = k => { const it = p.items[k.key]; return !it ? [k.open ? 'Not started' : k.key === 'advance' ? p.limit ? 'The limit is fully used' : 'After the limit is approved' : '', 'soft'] : it.state === 'cleared' && k.key === 'advance' ? ['Ready to release', 'warn'] : state(it); };
  $('#case').replaceChildren(h('h1', {}, p.name), h('p', { className: 'soft small', style: 'margin:4px 0 20px' }, `${p.sells}, ${p.city}`), story(p.story, open), ...[
    S && h('div', { className: 'note', style: 'margin-bottom:20px' }, h('p', { className: 'bad' }, h('strong', {}, '▲ Stopped')), h('p', {}, `${who(S.by)}, ${day(S.on)}: ${S.reason}`), h('p', { className: 'soft small' }, 'No new advances. What is owed must still be paid back.')),
    p.limit && rows([['Limit', money(p.limit)], ['Owed now', money(p.owed)], ['Free', money(p.free)]]),
    h('h2', { className: p.limit ? 'gap' : '' }, 'Decisions'), h('div', { className: 'list' }, p.kinds.map(k => { const [t, cls] = say(k); return h('button', { className: 'row', 'data-mine': own(p.story, k.key), onclick: () => { key = k.key; draw(); } }, h('span', {}, k.label, h('span', { className: 'soft small' }, h('br'), k.about)), h('span', { className: 'small ' + cls }, t)); })),
    p.advances.length > 0 && h('div', { className: 'gap' }, h('h2', {}, 'Advances'), h('div', { className: 'list' }, [...p.advances].reverse().map(advance))),
    practise(), stopper()].filter(Boolean)); words($('#case'));
}
function advance(a) {
  const i = h('input', { inputMode: 'numeric', value: a.left, 'aria-label': `Amount paid back on advance ${a.id}`, style: 'width:150px' });
  return h('div', { className: 'row' }, h('span', {}, `${money(a.amount)}`, h('span', { className: 'small ' + (a.late ? 'bad' : a.left ? 'soft' : 'ok') }, h('br'), !a.left ? '● Paid back' : a.late ? `${money(a.left)} left, ${-a.days_left} days late` : `${money(a.left)} left, due in ${a.days_left} days`)),
    a.left > 0 && user.role === 'cpc' && h('span', { className: 'bar', style: 'flex-wrap:nowrap' }, i, h('button', { className: 'quiet', onclick: act(async () => { const r = await api(`/dealers/${open}/paid-back`, { rev: p.rev, advance: a.id, amount: parseInt(i.value.replace(/\D/g, '')) || 0 }); toast('Saved.'); return r; }) }, 'Paid back')));
}
function practise() {
  if (user.role !== 'projects' || !p.advances.some(a => a.left)) return null;
  const n = h('input', { inputMode: 'numeric', value: 30, 'aria-label': 'Days' });
  return h('details', { className: 'gap' }, h('summary', { style: 'cursor:pointer' }, 'Practise: let days go by'), h('div', { className: 'note', style: 'margin-top:10px;display:grid;grid-template-columns:1fr auto;gap:14px;align-items:end' }, box('Days', n), h('button', { className: 'quiet', onclick: act(() => api(`/dealers/${open}/days`, { days: parseInt(n.value) || 0 })) }, 'Move ahead')));
}
function stopper() {
  const S = p.stopped; if (!['projects', 'credit', 'senior'].includes(user.role) || p.state === 'rejected' || S && user.role !== 'senior') return null;
  const why = h('textarea', { placeholder: 'Reason', 'aria-label': 'Reason' });
  return h('details', { className: 'gap', open: !!S }, h('summary', { style: 'cursor:pointer' }, S ? 'Restart this dealer' : 'Stop this dealer'), h('div', { className: 'stack', style: 'margin-top:10px' }, why, h('div', {}, h('button', { className: 'quiet', onclick: act(() => api(`/dealers/${open}/${S ? 'restart' : 'stop'}`, { reason: why.value })) }, S ? 'Restart' : 'Stop the dealer'))));
}
await go(async () => { await list(); if (open) await pick(open, key); else start(); })();

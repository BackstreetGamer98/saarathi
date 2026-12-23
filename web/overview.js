import { $, h, api, go, money, header, PEOPLE } from '/web/kural.js';
const user = await header(['credit', 'senior', 'cpc']), WAIT = { credit: 'Credit decision', senior: 'Senior approval', terms: 'Terms to be read', final: 'Final check', building: 'Paid in stages' };
const wait = n => n < 1 ? 'Just now' : n < 48 ? `${Math.round(n)} hour${Math.round(n) === 1 ? '' : 's'}` : `${Math.round(n / 24)} days`;
const card = (label, big, sub, more) => h('div', { className: 'note' }, h('p', { className: 'soft small' }, label), h('p', { style: 'font-size:28px;font-weight:600;letter-spacing:-.02em;margin:6px 0' }, big), h('p', { className: 'soft small' }, sub), more);
await go(async () => {
  const d = await api('/overview'), find = h('input', { placeholder: 'Find a customer or case', 'aria-label': 'Find a customer or case' }), list = h('div', { className: 'list' });
  const pct = d.target ? Math.min(100, Math.round(100 * d.released / d.target)) : 0;
  const draw = () => { const q = find.value.trim().toLowerCase(), rows = d.cases.filter(c => !q || `${c.name} ${c.case_id} ${c.loan}`.toLowerCase().includes(q));
    list.replaceChildren(...(rows.length ? rows.map(c => h('a', { className: 'row', href: '/desk#' + c.case_id }, h('span', {}, c.name, h('span', { className: 'soft small' }, h('br'), `${c.loan}, ${money(c.amount)}`)), h('span', { className: 'v small' }, h('span', { className: c.late ? 'warn' : 'soft' }, c.checks_left ? 'Being checked' : WAIT[c.stage], `, ${wait(c.hours)}`), c.why.length > 0 && h('span', { className: 'warn' }, h('br'), c.why.join(', '))))) : [h('p', { className: 'row soft' }, 'Nothing is waiting.')])); };
  find.oninput = draw; draw();
  $('#app').append(h('h1', { style: 'margin-bottom:20px' }, 'Overview'), h('div', { style: 'display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-bottom:28px' }, card('Open cases', String(d.cases.length), d.cases.length ? `${d.late} waiting more than two days. Average ${wait(d.average_hours).toLowerCase()}` : 'Nothing is waiting'),
    card('Money released this month', money(d.released), d.target ? `${pct}% of a practice target of ${money(d.target)}` : 'No target set', d.target && h('div', { role: 'img', 'aria-label': `${pct} percent`, style: 'height:6px;background:#e8e8ed;border-radius:3px;margin-top:10px' }, h('div', { style: `height:6px;width:${pct}%;background:var(--accent);border-radius:3px` }))),
    card('Whose turn it is', String(Object.values(d.waiting).reduce((a, b) => a + b, 0)), Object.entries(d.waiting).map(([k, n]) => `${{ credit: 'Credit manager' }[k] || PEOPLE[k][0].toUpperCase() + PEOPLE[k].slice(1)} ${n}`).join(', ') || 'Nobody is waiting')),
    h('div', { className: 'bar', style: 'justify-content:space-between;margin-bottom:12px' }, h('h2', { style: 'margin:0' }, 'Most urgent first'), h('div', { style: 'width:300px' }, find)), list);
})();

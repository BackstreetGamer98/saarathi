import { ours, $, h, api, go, money, header } from '/web/saarathi.js';
import { rows } from '/web/items.js';
await header(['officer', 'credit', 'senior', 'cpc', 'service']);
await go(async () => {
  const L = await api(`/cases/${location.hash.slice(1)}/letter`), f = L.fee;
  $('#app').className = 'wrap narrow'; $('#app').append(h('div', { className: 'bar no-print', style: 'justify-content:space-between;margin-bottom:20px' }, h('button', { style: 'padding-left:0', onclick: () => history.back() }, '‹ Back'), h('button', { className: 'main', onclick: () => print() }, 'Print')),
    h('p', { className: 'soft' }, 'Sundaram Finance'), h('h1', { style: 'margin:4px 0 16px' }, 'Sanction letter'), h('p', { className: 'soft small' }, `${L.number}, ${new Date(L.date * 1000).toLocaleDateString('en-IN', { day: 'numeric', month: 'long', year: 'numeric' })}`), h('p', { style: 'margin:20px 0' }, `Dear ${L.name}, your ${L.loan.toLowerCase()} is approved on these terms.`),
    rows([['Amount approved', h('strong', {}, money(L.amount))], L.asked !== L.amount && ['Amount you asked for', money(L.asked)], ['Yearly interest rate', `${L.rate}%`], ['Repay over', `${L.months} months`], ['EMI, about', money(L.emi)], ...(f ? [[`Processing fee (${f.pct}%)`, money(f.fee)], ['GST on the fee', money(f.tax)], ['You receive', h('strong', {}, money(f.net))]] : [['Processing fee', 'To be told before you sign']])]),
    !L.stages.length ? '' : h('div', { className: 'gap' }, h('h2', {}, 'Paid in stages'), rows(L.stages.map(s => [`${s.name}, at ${s.work}% of the work`, money(s.amount)]))), h('div', { className: 'gap' }, h('h2', {}, 'Before the money is paid'), h('div', { className: 'list' }, L.conditions.map(c => h('p', { className: 'row' }, c)))),
    h('p', { className: 'soft small gap' }, `${ours ? 'Check every figure before you give this letter.' : 'Practice letter with made-up figures.'} Reference ${L.reference}.`), h('div', { className: 'gap no-print' }, h('h2', {}, 'Message for the customer'), h('p', { className: 'note' }, L.sms), h('p', { className: 'soft small', style: 'margin-top:8px' }, 'Saarathi does not send messages. Copy it into your own system.')));
})();
addEventListener('hashchange', () => location.reload());  // never leave one customer's paper on screen under another's number

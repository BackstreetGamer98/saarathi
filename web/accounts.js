import { $, h, api, toast, go, money, meter, speak, header } from '/web/kural.js';
const user = await header(['service', 'credit', 'senior', 'cpc']), setup = await api('/setup');
const who = id => setup.users.find(u => u.id === id)?.name ?? id;
const STATE = { checked: ['Not decided', 'warn'], waiting: ['Waiting for more', 'warn'], first: ['Needs the senior head', 'warn'], approved: ['Tell the customer', 'warn'], agreed: ['Waiting for the payment', 'warn'], done: ['● Done', 'ok'], declined: ['▲ Declined', 'bad'], refused: ['The customer said no', 'soft'], withdrawn: ['Withdrawn', 'soft'] };
const OPEN = ['checked', 'waiting', 'first', 'approved', 'agreed'];
let [open, key] = location.hash.slice(1).split('/'), c = null;
const mine = x => x.waiting_for.includes(user.role);
async function list() {
  const all = await api('/accounts');
  all.sort((a, b) => mine(b) - mine(a));
  $('#list').replaceChildren(...(all.length ? all.map(x => h('button', { className: 'row' + (x.case_id === open ? ' on' : ''), onclick: go(() => pick(x.case_id)) }, h('span', {}, x.name, h('br'), h('span', { className: 'soft small' }, x.loan)), h('span', { className: 'small v ' + (mine(x) || x.overdue ? 'warn' : 'soft') }, mine(x) ? 'To do' : x.state !== 'open' ? 'Closed' : x.overdue ? `${x.overdue} EMI overdue` : money(x.balance)))) : [h('p', { className: 'row soft' }, 'No accounts yet. A loan gets one when its money has been released.')]));
}
async function pick(id, k = null) { open = id; key = k; c = await api('/accounts/' + id); await list(); draw(); }
const act = fn => go(async () => { try { c = await fn(); } catch (e) { c = await api('/accounts/' + open).catch(() => c); draw(); throw e; } await list(); draw(); });
const at = k => c.requests.find(q => q.kind === k && OPEN.includes(q.state));
const box = (label, i) => h('label', { className: 'soft small' }, label, i);
const rows = pairs => h('div', { className: 'list' }, pairs.filter(Boolean).map(([a, b, cls]) => h('div', { className: 'row' }, a, h('span', { className: 'v ' + (cls || '') }, b))));
const day = d => d.split('-').reverse().join('/');
function draw() {
  history.replaceState(null, '', '#' + open + (key ? '/' + key : ''));
  if (key) return request(c.kinds.find(k => k.key === key));
  const a = c.account, past = c.requests.filter(q => !OPEN.includes(q.state));
  $('#case').replaceChildren(h('h1', {}, c.name), h('p', { className: 'soft small', style: 'margin:4px 0 20px' }, `${c.loan}, ${c.case_id}`), ...[
    a.state === 'open' ? null : h('div', { className: 'stack', style: 'margin-bottom:28px' }, h('p', { className: 'note ok' }, h('strong', {}, a.state === 'closed' ? '● Closed early' : '● Paid in full')),
      h('h2', { style: 'margin:0' }, 'Papers to return'), h('p', { className: a.return_by ? 'soft' : 'warn' }, a.return_by ? `By ${day(a.return_by)}` : 'No circular says by when. Ask the policy expert.'),
      h('div', { className: 'list' }, c.closing.map(i => h('label', { className: 'row', style: 'justify-content:flex-start' }, h('input', { type: 'checkbox', checked: i.done, disabled: user.role !== 'cpc', style: 'width:20px;min-height:20px', onchange: e => act(() => api(`/accounts/${open}/papers`, { item: i.item, done: e.target.checked }))() }), i.label)))),
    rows([['Balance', money(a.balance)], a.state === 'open' && ['EMI', money(a.emi)], ['Interest rate', `${a.rate}% a year, ${a.floating ? 'floating' : 'fixed'}`], a.state === 'open' && ['Months left', `${a.left} of ${a.months}`], a.state === 'open' && ['Overdue', a.overdue ? `${a.overdue} EMI` : 'Nothing', a.overdue ? 'warn' : ''], a.state === 'open' && ['Paid on time, in a row', `${a.clean} months`], a.blocked && ['Changes', 'Blocked until the KYC is updated', 'bad']]),
    h('h2', { className: 'gap' }, 'Requests'),
    h('div', { className: 'list' }, c.kinds.map(k => { const q = at(k.key), [t, cls] = q ? STATE[q.state] : ['', '']; return h('button', { className: 'row', disabled: !q && (user.role !== 'service' || a.state !== 'open' && k.key !== 'complaint'), onclick: () => { key = k.key; draw(); } }, k.label, h('span', { className: 'small ' + cls }, q ? t : '›')); })),
    past.length > 0 && h('details', { className: 'gap' }, h('summary', { style: 'cursor:pointer' }, `Earlier requests (${past.length})`), h('div', { className: 'list', style: 'margin-top:10px' }, past.map(q => h('div', { className: 'row' }, h('span', {}, c.kinds.find(k => k.key === q.kind).label, h('span', { className: 'soft small' }, h('br'), [q.action, q.reason].filter(Boolean).join('. '))), h('span', { className: 'small v ' + STATE[q.state][1] }, STATE[q.state][0]))))),
    user.role === 'service' && a.state === 'open' && months(a)].filter(Boolean));
}
function months(a) {
  const paid = h('input', { inputMode: 'numeric', value: Math.min(24, a.left), 'aria-label': 'Months paid on time' }), missed = h('input', { inputMode: 'numeric', value: 0, 'aria-label': 'Then EMIs missed' });
  return h('details', { className: 'gap' }, h('summary', { style: 'cursor:pointer' }, 'Practise: let months go by'), h('div', { className: 'note', style: 'margin-top:10px;display:grid;grid-template-columns:1fr 1fr auto;gap:14px;align-items:end' }, box('Months paid on time', paid), box('Then EMIs missed', missed), h('button', { className: 'quiet', onclick: act(() => api(`/accounts/${open}/months`, { paid: parseInt(paid.value) || 0, missed: parseInt(missed.value) || 0 })) }, 'Move ahead')));
}
function deal(q) {
  const o = q.offer; if (!o) return null;
  return rows(q.kind === 'close' ? [['Balance', money(o.balance)], [`Closing charge (${o.charge_pct}%)`, money(o.charge)], ['GST on the charge', money(o.tax)], ['To pay', h('strong', {}, money(o.total))], ['Valid until', day(o.until)]]
    : [q.kind === 'rate' && ['Interest rate', `${o.old_rate}% → ${o.rate}%`], ['EMI', o.emi === o.old_emi ? `${money(o.emi)}, no change` : `${money(o.old_emi)} → ${money(o.emi)}`], ['Months left', `${c.account.left} → ${o.left}`], q.kind === 'emi' ? ['Extra the customer pays in all', money(o.more), 'warn'] : ['Saved in all', money(o.less), 'ok']]);
}
const details = (k, q) => rows(k.fields.map(f => [f.label, f.kind === 'money0' ? money(q.data[f.key]) : f.kind === 'date' ? day(q.data[f.key]) : String(q.data[f.key])]));
function request(k) {
  const q = at(k.key), head = [h('button', { style: 'padding-left:0', onclick: () => { key = null; draw(); } }, '‹ ' + c.name), h('h1', { style: 'margin-bottom:20px' }, k.label)];
  if (!q && user.role !== 'service') { key = null; return draw(); }
  const s = h('div', { className: 'stack' }), turn = q?.turn === user.role;
  if (!q || ['checked', 'waiting'].includes(q.state) && user.role === 'service') s.append(form(k, q));
  else {
    s.append(...[!turn && h('p', { className: 'note soft' }, `${STATE[q.state][0]}.`), q.action && h('div', { className: 'note' }, h('p', {}, `${q.action}. ${who(q.decided_by)}${q.second ? ` and ${who(q.second)}` : ''}.`), q.reason && h('p', { className: 'soft' }, q.reason), q.why_two && h('p', { className: 'warn small' }, q.why_two + '.')),
      ['checked', 'first'].includes(q.state) && meter(q.outside), deal(q)].filter(Boolean));
    if (q.state === 'first' || q.state === 'checked') s.append(details(k, q));
    if (turn && q.state === 'checked') decide(k, q, s);
    if (turn && q.state === 'first') sign(q, s);
    if (turn && q.state === 'approved') tell(q, s);
    if (turn && q.state === 'agreed') s.append(h('div', {}, h('button', { className: 'main', onclick: () => confirm(`Has ${money(q.offer.total)} arrived in full?`) && act(async () => { const r = await api(`/accounts/${open}/close`, { rev: q.rev, amount: q.offer.total }); key = null; toast('The loan is closed.'); return r; })() }, `${money(q.offer.total)} received, close the loan`)));
  }
  if (q && user.role === 'service' && q.state !== 'first') s.append(h('div', {}, h('button', { style: 'padding-left:0', onclick: act(async () => { const r = await api(`/accounts/${open}/requests/${k.key}/withdraw`, { rev: q.rev }); key = null; return r; }) }, 'Withdraw this request')));
  $('#case').replaceChildren(...head, s);
}
function form(k, q) {
  const inputs = {}, d = q?.data || {}, wide = f => f.kind === 'note' ? 'grid-column:1/-1' : '';
  const make = f => inputs[f.key] = f.kind === 'choice' ? h('select', { 'aria-label': f.label }, h('option', { value: '' }, 'Choose'), f.options.map(o => h('option', { selected: o === d[f.key] }, o)))
    : f.kind === 'note' ? h('textarea', { 'aria-label': f.label, value: d[f.key] ?? '' }) : h('input', { type: f.kind === 'date' ? 'date' : 'text', inputMode: f.kind === 'date' ? '' : 'decimal', value: d[f.key] ?? '', 'aria-label': f.label });
  const save = act(() => api(`/accounts/${open}/requests/${k.key}`, Object.fromEntries(Object.entries(inputs).map(([a, i]) => [a, i.value]))));
  const fill = good => go(async () => { const v = await api(`/accounts/${open}/requests/${k.key}/practice?good=${good}`); for (const a in inputs) inputs[a].value = v[a] ?? ''; await save(); });
  const ready = q?.state === 'checked', after = h('div', { className: 'stack' });
  const grid = h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px' }, k.fields.map(f => h('label', { className: 'soft small', style: wide(f) }, f.label, make(f))));
  grid.addEventListener('input', () => ready && after.replaceChildren(h('p', { className: 'soft' }, 'You changed something. Check it again first.')));
  if (ready) { after.append(...[meter(q.result), deal(q)].filter(Boolean)); if (k.role === 'service') decide(k, q, after); else after.append(h('p', { className: 'note ok' }, '● Sent to the credit manager.')); }
  return h('div', { className: 'stack' }, q?.state === 'waiting' && h('div', { className: 'note' }, h('p', { className: 'warn' }, h('strong', {}, `○ ${q.second || q.action === '' ? 'Sent back' : q.action}`)), h('p', {}, `${who(q.decided_by)}: ${q.reason}`)),
    h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: fill(true) }, 'Practice details in order'), h('button', { className: 'quiet', onclick: fill(false) }, 'Practice details with a problem')), grid,
    h('div', {}, h('button', { className: ready ? 'quiet' : 'main', onclick: save }, ready ? 'Check again' : k.role === 'service' ? 'Check against policy' : 'Check and send to the credit manager')), after);
}
function decide(k, q, into) {
  let choice = null; const bad = q.result.hard.length > 0, clears = a => !['hold', 'reject'].includes(a.kind), said = k.key === 'complaint' ? 'What you will tell the customer' : 'Reason';
  const why = h('textarea', { placeholder: said, 'aria-label': said }), value = h('input', { inputMode: 'decimal', placeholder: k.value_label, 'aria-label': k.value_label, hidden: true }), btn = h('button', { className: 'main', disabled: true }, 'Choose an answer');
  btn.onclick = act(async () => { const r = await api(`/accounts/${open}/requests/${k.key}/decide`, { action: choice.name, rev: q.rev, reason: why.value, value: choice.kind === 'value' ? parseFloat(value.value.replace(/,/g, '')) || 0 : null }); const now = r.requests.find(x => x.id === q.id); toast(now.state === 'first' ? 'Signed. The senior head must also sign.' : 'Saved.'); if (now.turn !== user.role) key = null; return r; });
  into.append(h('div', { className: 'list', role: 'radiogroup', 'aria-label': 'Answer' }, k.actions.map(a => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'radio', name: 'a', disabled: bad && clears(a), style: 'width:20px;min-height:20px', onchange: () => { choice = a; value.hidden = a.kind !== 'value'; btn.disabled = false; btn.textContent = a.kind === 'reject' ? 'Save this answer' : 'Sign'; } }),
    h('span', {}, a.label, bad && clears(a) && h('span', { className: 'bad small' }, h('br'), 'Not possible while a basic rule is not met'))))), value, why, h('div', {}, btn));
}
function sign(q, into) {
  const why = h('textarea', { placeholder: 'Reason, if you send it back', 'aria-label': 'Reason' }), say = action => act(async () => { const r = await api(`/accounts/${open}/requests/${q.kind}/decide`, { action, rev: q.rev, reason: why.value }); key = null; toast('Saved.'); return r; });
  into.append(why, h('div', { className: 'bar' }, h('button', { className: 'main', onclick: say('AGREE') }, 'Agree and sign'), h('button', { className: 'quiet', onclick: say('SEND_BACK') }, 'Send it back')));
}
function tell(q, into) {
  const W = q.words, say = agreed => act(async () => { const r = await api(`/accounts/${open}/requests/${q.kind}/answer`, { rev: q.rev, agreed }); key = null; toast(agreed ? q.kind === 'close' ? 'Saved. The CPC team records the payment.' : 'The change is made.' : 'Saved. Nothing has changed.'); return r; });
  into.append(h('h2', { style: 'margin:0' }, 'Explain this to the customer'), h('p', { style: 'font-size:20px;line-height:1.6' }, W.en), h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: () => speak(W[W.language], setup.speech_tags[W.language]) }, `Read it aloud${W.language === 'en' ? '' : ` in ${setup.languages[W.language]}`}`), h('button', { className: 'main', onclick: say(true) }, 'The customer agreed'), h('button', { className: 'quiet', onclick: say(false) }, 'The customer said no')));
}
speechSynthesis.getVoices();
await go(async () => { await list(); if (open) await pick(open, key); else $('#case').append(h('p', { className: 'soft' }, 'Choose an account.')); })();

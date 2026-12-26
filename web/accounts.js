import { ours, connected, $, h, api, toast, go, money, meter, speak, header, story, path, locked, about, sec, words, grouped, empty, holder, mine as own } from '/web/saarathi.js';
const user = await header(['service', 'credit', 'senior', 'cpc', 'collector', 'collhead']), setup = await api('/setup');
const who = id => setup.users.find(u => u.id === id)?.name ?? id;
const STATE = { checked: ['Not decided', 'warn'], waiting: ['Waiting for more', 'warn'], first: ['Needs the senior head', 'warn'], approved: ['Signed, now to do', 'warn'], agreed: ['Waiting for the CPC team', 'warn'], done: ['● Done', 'ok'], declined: ['▲ Declined', 'bad'], refused: ['▲ Did not happen', 'soft'], withdrawn: ['Withdrawn', 'soft'] };
const OPEN = ['checked', 'waiting', 'first', 'approved', 'agreed'];
let [open, key] = location.hash.slice(1).split('/'), c = null;
const collects = ['collector', 'collhead'].includes(user.role), TEAM = { service: 'service officer', collector: 'collections officer', collhead: 'collections head', credit: 'credit manager', senior: 'senior credit head', cpc: 'CPC team' };
const mine = x => x.waiting_for.includes(user.role);
async function list() {
  const all = await api('/accounts');
  all.sort((a, b) => collects ? b.overdue - a.overdue : 0);
  grouped($('#list'), all.map(x => ({ mine: mine(x) || user.role === 'collector' && x.overdue > 0, over: x.state !== 'open', el: h('button', { className: 'row' + (x.case_id === open ? ' on' : ''), onclick: go(() => pick(x.case_id)) }, h('span', {}, x.name, h('br'), h('span', { className: 'soft small' }, x.loan)), h('span', { className: 'small v ' + (mine(x) || x.overdue || x.late ? 'warn' : 'soft') }, mine(x) && !(user.role === 'cpc' && x.late) ? 'To do' : x.late ? 'Paper late' : x.state !== 'open' ? 'Closed' : x.overdue ? `${x.overdue} EMI${x.overdue > 1 ? 's' : ''} overdue` : money(x.balance))) })), 'No accounts yet. A loan gets one when its money has been released.');
}
async function pick(id, k = null) { open = id; key = k; c = await api('/accounts/' + id); await list(); draw(); }
const act = fn => go(async () => { try { c = await fn(); } catch (e) { c = await api('/accounts/' + open).catch(() => c); draw(); throw e; } await list(); draw(); });
const at = k => c.requests.find(q => q.kind === k && OPEN.includes(q.state));
const box = (label, i) => h('label', { className: 'soft small' }, label, i);
const rows = pairs => h('div', { className: 'list' }, pairs.filter(Boolean).map(([a, b, cls]) => h('div', { className: 'row' }, a, h('span', { className: 'v ' + (cls || '') }, b))));
const day = d => d.split('-').reverse().join('/');
function draw() {
  history.replaceState(null, '', '#' + open + (key ? '/' + key : ''));
  if (key === 'call') return call();
  if (key) return request(c.kinds.find(k => k.key === key));
  const a = c.account, past = c.requests.filter(q => !OPEN.includes(q.state));
  $('#case').replaceChildren(h('h1', {}, c.name), h('p', { className: 'soft', style: 'margin:4px 0 20px' }, `${c.loan}, ${c.case_id}`), story(c.story, open), ...[
    a.state === 'open' ? null : h('div', { className: 'stack', style: 'margin-bottom:28px' }, h('p', { className: 'note ok' }, h('strong', {}, { closed: '● Closed early', settled: '● Settled for less than the balance', finished: '● Paid in full' }[a.state])),
      h('h2', { style: 'margin:0' }, 'Papers to return'), h('p', { className: a.return_by ? 'soft' : 'warn' }, a.return_by ? `By ${day(a.return_by)}` : 'No circular says by when. Ask the policy expert.'),
      h('div', { className: 'list' }, c.closing.map(i => h('label', { className: 'row', style: 'justify-content:flex-start' }, h('input', { type: 'checkbox', checked: i.done, disabled: user.role !== 'cpc', style: 'width:20px;min-height:20px', onchange: e => act(() => api(`/accounts/${open}/papers`, { item: i.item, done: e.target.checked }))() }), i.label)))),
    rows([['Balance', money(a.balance)], a.state === 'open' && ['EMI', money(a.emi)], ['Interest rate', `${a.rate}% a year, ${a.floating ? 'floating' : 'fixed'}`], a.state === 'open' && ['Months left', `${a.left} of ${a.months}`], a.state === 'open' && ['Overdue', a.overdue ? `${money(a.due)}, ${a.dpd} days` : 'Nothing', a.overdue ? 'warn' : ''], a.state === 'open' && ['Paid on time, in a row', `${a.clean} months`], a.promise != null && ['Promise to pay', 'By next month'], a.broken > 0 && ['Broken promises', String(a.broken), 'warn'], a.hardship && ['The customer asked for help', 'Legal steps are stopped', 'warn'], a.notice_at != null && ['Legal notice', `Delivered ${30 * (a.run - a.notice_at)} days ago`, 'warn'], a.possession && ['Property or vehicle', 'Taken. Goes back if the dues are paid', 'bad'],
      a.reviewed && a.state === 'open' && ['Yearly review', a.review_due ? 'Due now' : a.reviewed_at ? a.run === a.reviewed_at ? 'Done this month' : `Done ${a.run - a.reviewed_at} months ago` : 'Not due yet', a.review_due ? 'warn' : ''], a.frozen.length > 0 && ['New money', `Stopped after the ${a.frozen.includes('review') ? 'yearly review' : 'credit score check'}`, 'warn'],
      a.blocked && ['Changes', 'Blocked until the KYC is updated', 'bad']]),
    a.state === 'open' && a.after.length > 0 && after(a),
    ...(collects ? [missed(), steps('service', 'Requests')] : [steps('service', 'Requests'), missed()]),
    past.length > 0 && sec('Earlier requests', String(past.length), false, h('div', { className: 'list' }, past.map(q => h('div', { className: 'row' }, h('span', {}, c.kinds.find(k => k.key === q.kind).label, h('span', { className: 'soft small' }, h('br'), [q.action, q.reason].filter(Boolean).join('. '))), h('span', { className: 'small v ' + STATE[q.state][1] }, STATE[q.state][0]))))),
    ['service', 'collector'].includes(user.role) && a.state === 'open' && connected.includes('emis') && h('div', { className: 'note' }, h('p', { className: 'soft small', style: 'margin-bottom:10px' }, 'EMIs paid and missed, as your own system has them.'), h('button', { className: 'quiet', onclick: act(async () => { const r = await api(`/accounts/${open}/emis`, {}); toast(r.said); return r; }) }, 'Get the EMIs')), !ours && ['service', 'collector'].includes(user.role) && a.state === 'open' && months(a)].filter(Boolean)); words($('#case'));
}
function steps(asker, title, first) {
  const a = c.account;
  return h('div', { className: 'gap' }, h('h2', {}, title), h('div', { className: 'list' }, first || '', c.kinds.filter(k => k.asker === asker && (k.key !== 'possession' || a.secured)).map(k => { const q = at(k.key), [t, cls] = q ? STATE[q.state] : ['', '']; return h('button', { className: 'row', 'data-mine': own(c.story, k.key), onclick: () => { key = k.key; draw(); } }, h('span', {}, k.label, h('span', { className: 'soft small' }, h('br'), k.about)), h('span', { className: 'small ' + (q ? cls : 'soft'), style: 'white-space:nowrap' }, q ? t : user.role === asker ? '›' : `${holder(asker).name} starts this`)); })));
}
function after(a) {
  const say = p => p.got ? [`● Received ${day(p.got.on)}`, 'ok'] : p.days_left == null ? ['No circular says by when', 'warn'] : p.late ? [`${-p.days_left} days late${p.reminded ? `, ${p.reminded} reminder${p.reminded > 1 ? 's' : ''}` : ''}`, 'bad'] : [`Due in ${p.days_left} days`, 'soft'];
  const send = (p, got) => act(() => api(`/accounts/${open}/after`, { key: p.key, got }));
  return h('div', { className: 'gap' }, h('h2', {}, 'Papers still due'), h('div', { className: 'list' }, a.after.map(p => { const [t, cls] = say(p); return h('div', { className: 'row' }, h('span', {}, p.label, h('span', { className: 'small ' + cls }, h('br'), t)), user.role === 'cpc' && !p.got && h('span', { className: 'bar', style: 'flex-wrap:nowrap' }, h('button', { onclick: send(p, false) }, 'Reminder sent'), h('button', { className: 'quiet', onclick: send(p, true) }, 'Received'))); })));
}
function missed() {
  const a = c.account;
  if (!a.overdue && !c.requests.some(q => OPEN.includes(q.state) && c.kinds.find(k => k.key === q.kind).asker === 'collector')) return null;
  return h('div', {}, steps('collector', 'Missed EMIs', user.role === 'collector' && a.overdue ? h('button', { className: 'row', 'data-mine': own(c.story, 'call'), onclick: () => { key = 'call'; draw(); } }, 'Call the customer', h('span', { className: 'soft' }, '›')) : null),
    a.contacts.length > 0 && h('details', { style: 'margin-top:14px' }, h('summary', { style: 'cursor:pointer' }, `Calls and visits (${a.contacts.length})`), h('div', { className: 'list', style: 'margin-top:10px' }, [...a.contacts].reverse().map(x => h('div', { className: 'row' }, h('span', {}, x.how === 'visit' ? 'Visit' : 'Call', h('span', { className: 'soft small' }, h('br'), `${day(x.on)}, ${x.hour}:00, ${who(x.by)}`)), h('span', { className: 'small v' }, x.outcome))))));
}
function call() {
  if (!c.call) { key = null; return draw(); }
  const hour = h('input', { inputMode: 'numeric', value: new Date().getHours(), 'aria-label': 'Hour of the call (24-hour clock)' }), what = h('select', { 'aria-label': 'What happened' }, h('option', { value: '' }, 'Choose'), c.outcomes.map(o => h('option', {}, o))), W = c.call;
  $('#case').replaceChildren(h('button', { style: 'padding-left:0', onclick: () => { key = null; draw(); } }, '‹ ' + c.name), h('h1', { style: 'margin-bottom:20px' }, 'Call the customer'), h('div', { className: 'stack' }, h('p', { style: 'font-size:17px;line-height:1.6' }, W.en),
    h('div', {}, h('button', { className: 'quiet', onclick: () => speak(W[W.language], setup.speech_tags[W.language]) }, `Read it aloud${W.language === 'en' ? '' : ` in ${setup.languages[W.language]}`}`)),
    h('p', { className: 'soft' }, 'Speak only to the customer. If someone else answers, say nothing about the loan.'),
    h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:end' }, box('Hour of the call (24-hour clock)', hour), box('What happened', what)),
    h('div', {}, h('button', { className: 'main', onclick: act(async () => { const r = await api(`/accounts/${open}/call`, { hour: parseInt(hour.value), outcome: what.value }); key = null; toast(what.value === 'In difficulty' ? 'Saved. The service officer will look at a lower EMI, and legal steps are stopped.' : 'Saved.'); return r; }) }, 'Save the call'))));
}
function months(a) {
  const paid = h('input', { inputMode: 'numeric', value: Math.min(24, a.left), 'aria-label': 'Months paid on time' }), missed = h('input', { inputMode: 'numeric', value: 0, 'aria-label': 'Then EMIs missed' });
  return sec('Practise: let months go by', '', false, h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr auto;gap:14px;align-items:end' }, box('Months paid on time', paid), box('Then EMIs missed', missed), h('button', { className: 'quiet', onclick: act(() => api(`/accounts/${open}/months`, { paid: parseInt(paid.value) || 0, missed: parseInt(missed.value) || 0 })) }, 'Move ahead')));
}
function deal(q) {
  const o = q.offer; if (!o || q.kind === 'visit') return null;
  if (q.kind === 'debit') return rows([['To collect', money(o.amount)], ['On', day(o.on)]]);
  if (q.kind === 'settle') return rows([['Balance', money(o.balance)], ['The customer pays', h('strong', {}, money(o.total))], ['Not asked for', money(o.less), 'warn'], ['Valid until', day(o.until)]]);
  if (q.kind === 'notice' || q.kind === 'possession') return rows([['Overdue', money(o.due), 'warn'], ['Balance', money(o.balance)]]);
  return rows(q.kind === 'close' ? [['Balance', money(o.balance)], [`Closing charge (${o.charge_pct}%)`, money(o.charge)], ['GST on the charge', money(o.tax)], ['To pay', h('strong', {}, money(o.total))], ['Valid until', day(o.until)]]
    : q.kind === 'increase' ? [['Extra money', h('strong', {}, money(o.extra))], ['Balance', `${money(c.account.balance)} → ${money(o.balance)}`], ['EMI', `${money(o.old_emi)} → ${money(o.emi)}`, 'warn'], ['Months left', String(o.left)]]
    : [q.kind === 'rate' && ['Interest rate', `${o.old_rate}% → ${o.rate}%`], ['EMI', o.emi === o.old_emi ? `${money(o.emi)}, no change` : `${money(o.old_emi)} → ${money(o.emi)}`], ['Months left', `${c.account.left} → ${o.left}`], q.kind === 'emi' ? ['Extra the customer pays in all', money(o.more), 'warn'] : ['Saved in all', money(o.less), 'ok']]);
}
const details = (k, q) => rows(k.fields.map(f => [f.label, ['money', 'money0'].includes(f.kind) ? money(q.data[f.key]) : f.kind === 'date' ? day(q.data[f.key]) : String(q.data[f.key])]));
function request(k) {
  const q = at(k.key), head = [h('button', { style: 'padding-left:0', onclick: () => { key = null; draw(); } }, '‹ ' + c.name), h('h1', { style: 'margin-bottom:20px' }, k.label), about(k) || ''], shut = c.account.state !== 'open' && k.key !== 'complaint';
  if (!q && (user.role !== k.asker || shut)) { $('#case').replaceChildren(...head, locked(k, k.asker, shut ? 'This loan is finished, so this can’t be started any more.' : '')); return words($('#case')); }
  const s = h('div', { className: 'stack' }), turn = q?.turn === user.role;
  if (!q || ['checked', 'waiting'].includes(q.state) && user.role === k.asker) s.append(form(k, q));
  else {
    s.append(...[!turn && path(k.path, q.state), q.action && h('div', { className: 'note' }, h('p', {}, `${q.action}. ${who(q.decided_by)}${q.second ? ` and ${who(q.second)}` : ''}.`), q.reason && h('p', { className: 'soft' }, q.reason), q.why_two && h('p', { className: 'warn small' }, q.why_two + '.')),
      ['checked', 'first'].includes(q.state) && meter(q.outside), deal(q)].filter(Boolean));
    if (q.state === 'first' || q.state === 'checked') s.append(details(k, q));
    if (turn && q.state === 'checked') decide(k, q, s);
    if (turn && q.state === 'first') sign(q, s);
    if (turn && q.state === 'approved') tell(k, q, s);
    if (turn && q.state === 'agreed' && q.kind === 'increase') s.append(h('div', {}, h('button', { className: 'main', onclick: () => confirm(`Release ${money(q.offer.extra)} to ${c.name}?`) && act(async () => { const r = await api(`/accounts/${open}/pay-more`, { rev: q.rev }); key = null; toast('Release recorded. The existing payment system still sends the money.'); return r; })() }, `Release ${money(q.offer.extra)}`)));
    else if (turn && q.state === 'agreed') s.append(h('div', {}, h('button', { className: 'main', onclick: () => confirm(`Has ${money(q.offer.total)} arrived in full?`) && act(async () => { const r = await api(`/accounts/${open}/close`, { kind: q.kind, rev: q.rev, amount: q.offer.total }); key = null; toast(q.kind === 'settle' ? 'The loan is settled.' : 'The loan is closed.'); return r; })() }, `${money(q.offer.total)} received, close the loan`)));
  }
  if (q && user.role === k.asker && q.state !== 'first') s.append(h('div', {}, h('button', { style: 'padding-left:0', onclick: act(async () => { const r = await api(`/accounts/${open}/requests/${k.key}/withdraw`, { rev: q.rev }); key = null; return r; }) }, 'Withdraw this request')));
  if (turn || !q) s.append(sec('How this goes', 'Who does what', false, path(k.path, q?.state ?? '')));
  $('#case').replaceChildren(...head, s); words($('#case'));
}
function form(k, q) {
  const inputs = {}, d = q?.data || {}, wide = f => f.kind === 'note' ? 'grid-column:1/-1' : '';
  const make = f => inputs[f.key] = f.kind === 'choice' ? h('select', { 'aria-label': f.label }, h('option', { value: '' }, 'Choose'), f.options.map(o => h('option', { selected: o === d[f.key] }, o)))
    : f.kind === 'note' ? h('textarea', { 'aria-label': f.label, value: d[f.key] ?? '' }) : h('input', { type: f.kind === 'date' ? 'date' : 'text', inputMode: f.kind === 'date' ? '' : 'decimal', value: d[f.key] ?? '', 'aria-label': f.label });
  const save = act(() => api(`/accounts/${open}/requests/${k.key}`, Object.fromEntries(Object.entries(inputs).map(([a, i]) => [a, i.value]))));
  const fill = good => go(async () => { const v = await api(`/accounts/${open}/requests/${k.key}/practice?good=${good}`); for (const a in inputs) inputs[a].value = v[a] ?? ''; await save(); });
  const ready = q?.state === 'checked', after = h('div', { className: 'stack' });
  const grid = h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:end' }, k.fields.map(f => h('label', { className: 'soft small', style: wide(f) }, f.label, make(f))));
  grid.addEventListener('input', () => ready && after.replaceChildren(h('p', { className: 'soft' }, 'You changed something. Check it again first.')));
  if (ready) { after.append(...[meter(q.result), deal(q)].filter(Boolean)); if (k.role === k.asker) decide(k, q, after); else after.append(h('p', { className: 'note ok' }, `● Sent to the ${TEAM[k.role]}.`)); }
  return h('div', { className: 'stack' }, q?.state === 'waiting' && h('div', { className: 'note' }, h('p', { className: 'warn' }, h('strong', {}, `○ ${q.second || q.action === '' ? 'Sent back' : q.action}`)), h('p', {}, `${who(q.decided_by)}: ${q.reason}`)),
    h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: fill(true) }, 'Practice details in order'), h('button', { className: 'quiet', onclick: fill(false) }, 'Practice details with a problem')), grid,
    h('div', {}, h('button', { className: ready ? 'quiet' : 'main', onclick: save }, ready ? 'Check again' : k.role === k.asker ? 'Check against policy' : `Check and send to the ${TEAM[k.role]}`)), after);
}
function decide(k, q, into) {
  let choice = null; const bad = q.result.hard.length > 0, clears = a => !['hold', 'reject'].includes(a.kind), said = k.key === 'complaint' ? 'What you will tell the customer' : 'Reason';
  const why = h('textarea', { placeholder: said, 'aria-label': said }), value = h('input', { inputMode: 'decimal', placeholder: k.value_label, 'aria-label': k.value_label, hidden: true }), btn = h('button', { className: 'main', disabled: true }, 'Choose an answer');
  btn.onclick = act(async () => { const r = await api(`/accounts/${open}/requests/${k.key}/decide`, { action: choice.name, rev: q.rev, reason: why.value, value: choice.kind === 'value' ? parseFloat(value.value.replace(/,/g, '')) || 0 : null }); const now = r.requests.find(x => x.id === q.id); toast(now.state === 'first' ? 'Signed. The senior credit head must also sign.' : 'Saved.'); if (now.turn !== user.role) key = null; return r; });
  into.append(h('div', { className: 'list', role: 'radiogroup', 'aria-label': 'Answer' }, k.actions.map(a => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'radio', name: 'a', disabled: bad && clears(a), style: 'width:20px;min-height:20px', onchange: () => { choice = a; value.hidden = a.kind !== 'value'; btn.disabled = false; btn.textContent = a.kind === 'reject' ? 'Save this answer' : 'Sign'; } }),
    h('span', {}, a.label, bad && clears(a) && h('span', { className: 'bad small' }, h('br'), 'Not possible while a basic rule is not met'))))), value, why, h('div', {}, btn));
}
function sign(q, into) {
  const why = h('textarea', { placeholder: 'Reason, if you send it back', 'aria-label': 'Reason' }), say = action => act(async () => { const r = await api(`/accounts/${open}/requests/${q.kind}/decide`, { action, rev: q.rev, reason: why.value }); key = null; toast('Saved.'); return r; });
  into.append(why, h('div', { className: 'bar' }, h('button', { className: 'main', onclick: say('AGREE') }, 'Agree and sign'), h('button', { className: 'quiet', onclick: say('SEND_BACK') }, 'Send it back')));
}
function tell(k, q, into) {
  const W = q.words, say = agreed => act(async () => { const r = await api(`/accounts/${open}/requests/${q.kind}/answer`, { rev: q.rev, agreed }); key = null; toast(!agreed ? 'Saved.' : ['close', 'settle', 'increase'].includes(q.kind) ? 'Saved. The CPC team records the payment.' : 'Saved. The account is up to date.'); return r; });
  into.append(h('h2', { style: 'margin:0' }, 'Explain this to the customer'), h('p', { style: 'font-size:17px;line-height:1.6' }, W.en), h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: () => speak(W[W.language], setup.speech_tags[W.language]) }, `Read it aloud${W.language === 'en' ? '' : ` in ${setup.languages[W.language]}`}`), h('button', { className: 'main', onclick: say(true) }, k.answers[0]), h('button', { className: 'quiet', onclick: say(false) }, k.answers[1])));
}
speechSynthesis.getVoices();
await go(async () => { await list(); if (open) await pick(open, key); else $('#case').append(empty('Choose an account', 'It will show how the loan is going and what can be done.')); })();

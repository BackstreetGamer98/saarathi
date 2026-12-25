import { $, h, api, toast, go, money, meter, header, checkState, checkDetails, PEOPLE, story, words, grouped, empty, about, mine as own } from '/web/saarathi.js';
const user = await header(['legal', 'technical', 'officer', 'cpc']), setup = await api('/setup');
const who = id => setup.users.find(u => u.id === id)?.name ?? id;
import { documentPart } from '/web/documents.js';
let [open, key] = location.hash.slice(1).split('/'), c = null;
const mine = x => x.waiting_for.includes(user.role);
async function list() {
  const all = (await api('/cases')).filter(x => mine(x) || x.check_roles.includes(user.role));
  grouped($('#list'), all.map(x => ({ mine: mine(x), over: ['released', 'rejected'].includes(x.stage), el: h('button', { className: 'row' + (x.case_id === open ? ' on' : ''), onclick: go(() => pick(x.case_id)) }, h('span', {}, x.name, h('br'), h('span', { className: 'soft small' }, `${x.loan}, ${money(x.amount)}`)), h('span', { className: 'small ' + (mine(x) ? 'warn' : 'soft') }, mine(x) ? 'To do' : 'Nothing to do')) })), 'No loans to check yet. A field officer sends the first one.');
}
async function pick(id, k = null) { open = id; key = k; c = await api('/cases/' + id); await list(); draw(); }
const act = fn => go(async () => { c = await fn(); await list(); draw(); });
const place = () => history.replaceState(null, '', '#' + open + (key ? '/' + key : ''));
const box = (label, i) => h('label', { className: 'soft small' }, label, i);
function draw() {
  place();
  const k = c.checks.find(x => x.key === key), part = c.parts.find(p => !p.paid), f = n => c.session.fields.find(x => x.key === n)?.value;
  if (k) return $('#case').replaceChildren(h('button', { style: 'padding-left:0', onclick: () => { key = null; draw(); } }, '‹ ' + c.name), h('h1', { style: 'margin-bottom:20px' }, k.label), about(k) || '', ...[k.key === 'file' && k.reason && k.state === 'todo' && h('p', { className: 'note soft', style: 'margin-bottom:16px' }, `Fixed by the field officer. It was sent back because: ${k.reason}`), k.key === 'file' && k.state === 'waiting' && user.role === 'officer' ? fix(k) : k.turn === user.role && k.role === user.role && k.open ? form(k) : checkDetails(k, who)].filter(Boolean));
  if (key === 'work' && part) return $('#case').replaceChildren(h('button', { style: 'padding-left:0', onclick: () => { key = null; draw(); } }, '‹ ' + c.name), h('h1', { style: 'margin-bottom:6px' }, `${part.name}: building work`), work(part));
  const working = user.role === 'technical' && part && !c.project && ['final', 'building'].includes(c.stage);
  $('#case').replaceChildren(...[h('h1', {}, c.name), h('p', { className: 'soft', style: 'margin:4px 0 20px' }, `${c.session.loan}, ${c.case_id}`), story(c.story, c.case_id),
    h('div', { className: 'list' }, ...[['Property', f('property_kind')], ['Value given by the customer', money(f('asset_value'))], ['Loan asked for', money(f('loan_amount'))]].filter(x => x[1]).map(([a, b]) => h('div', { className: 'row' }, a, h('span', { className: 'v' }, b)))),
    c.project && h('p', { className: 'note ' + (c.project_problem ? 'bad' : 'soft'), style: 'margin-top:16px' }, c.project_problem || `Part of the project ${c.project}. Its building work is certified on the project.`), user.role === 'legal' && c.can_link && link(),
    h('div', { className: 'gap' }, documentPart(c, user, r => { c = r; draw(); })), h('h2', { className: 'gap' }, 'Checks'),
    h('div', { className: 'list' }, c.checks.map(x => { const [t, cls] = checkState(x); return h('button', { className: 'row', 'data-mine': own(c.story, x.key), onclick: () => { key = x.key; draw(); } }, h('span', {}, x.label, h('span', { className: 'soft small' }, h('br'), x.about, x.role !== user.role && ` Done by the ${PEOPLE[x.role]}.`)), h('span', { className: 'small ' + cls }, t)); }),
      working ? h('button', { className: 'row', 'data-mine': own(c.story, 'work'), onclick: () => { key = 'work'; draw(); } }, h('span', {}, 'Building work', h('span', { className: 'soft small' }, h('br'), `Next: ${part.name.toLowerCase()}, ${part.work_needed}% of the work`)), h('span', { className: 'small ' + (part.ready ? 'soft' : 'warn') }, part.ready ? 'Certified' : 'To do')) : '')].filter(Boolean)); words($('#case'));
}
function fix(k) {
  return h('div', { className: 'stack' }, h('div', { className: 'note' }, h('p', { className: 'warn' }, h('strong', {}, '○ The CPC team sent this file back')), h('p', {}, `${who(k.decided_by)}: ${k.reason}`)), checkDetails({ ...k, action: '', reason: '' }, who),
    h('div', {}, h('button', { className: 'main', onclick: act(async () => { const r = await api(`/cases/${open}/fixed`, {}); key = null; toast('Sent to the CPC team again.'); return r; }) }, 'I have fixed it')));
}
function link() {
  const pick = h('select', { 'aria-label': 'Project' }, h('option', { value: '' }, 'Choose')), d = h('details', { style: 'margin-top:16px' }, h('summary', { style: 'cursor:pointer' }, "This flat is in a builder's project"), h('div', { className: 'bar', style: 'margin-top:10px;flex-wrap:nowrap' }, pick, h('button', { className: 'quiet', style: 'white-space:nowrap', onclick: act(async () => { const r = await api(`/cases/${open}/project`, { project: pick.value }); toast('The project\'s title, opinion and RERA were checked for this loan.'); return r; }) }, 'Use its checks')));
  go(async () => pick.append(...(await api('/projects')).filter(x => x.ready).map(x => h('option', { value: x.id }, `${x.name}, ${x.builder}`))))();
  return d;
}
function form(k) {
  const inputs = {}, d = k.data || {};
  const make = f => inputs[f.key] = f.kind === 'choice' ? h('select', { 'aria-label': f.label }, h('option', { value: '' }, 'Choose'), f.options.map(o => h('option', { selected: o === d[f.key] }, o)))
    : h('input', { type: f.kind === 'date' ? 'date' : 'text', inputMode: f.kind === 'number' || f.kind === 'money' ? 'numeric' : 'text', value: d[f.key] ?? '', 'aria-label': f.label });
  const read = () => Object.fromEntries(Object.entries(inputs).map(([a, i]) => [a, i.value]));
  const save = act(() => api(`/cases/${open}/checks/${k.key}`, read()));
  const fill = good => go(async () => { const v = await api(`/cases/${open}/checks/${k.key}/practice?good=${good}`); for (const a in inputs) inputs[a].value = v[a] ?? ''; await save(); });
  const ready = k.state === 'checked';
  const grid = h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:end' }, k.fields.map(f => box(f.label, make(f))));
  const answer = ready ? h('div', { className: 'stack' }) : null;
  grid.addEventListener('input', () => { if (answer) answer.replaceChildren(h('p', { className: 'soft' }, 'You changed something. Check it again before you decide.')); });
  if (ready) decide(k, answer);
  return h('div', { className: 'stack' }, k.state === 'waiting' && h('div', { className: 'note' }, h('p', { className: 'warn' }, h('strong', {}, `○ ${k.action || 'Sent back'}`)), h('p', {}, `${who(k.decided_by)}: ${k.reason}`)),
    h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: fill(true) }, 'Practice details in order'), h('button', { className: 'quiet', onclick: fill(false) }, 'Practice details with a problem')), grid,
    h('div', {}, h('button', { className: ready ? 'quiet' : 'main', onclick: save }, ready ? 'Check again' : 'Check against policy')), ready && meter(k.result), answer);
}
function decide(k, into) {
  let choice = null;
  const bad = k.result.hard.length > 0, two = k.result.issues.length > 0 || k.result.not_covered.length > 0 || !!k.result.two;
  const why = h('textarea', { placeholder: 'Reason', 'aria-label': 'Reason' }), value = h('input', { inputMode: 'numeric', placeholder: 'Accepted value', 'aria-label': 'Accepted value', hidden: true }), btn = h('button', { className: 'main', disabled: true }, 'Choose an answer');
  const clears = a => !['hold', 'reject'].includes(a.kind);
  const paint = () => { const a = k.actions.find(x => x.name === choice); btn.disabled = !a; value.hidden = a?.kind !== 'value'; why.placeholder = a?.kind === 'conditions' ? 'Conditions to meet before the money is released' : 'Reason'; btn.textContent = !a ? 'Choose an answer' : clears(a) && two ? 'Sign and send to senior head' : a.kind === 'reject' ? 'Reject' : 'Save'; };
  btn.onclick = () => { const a = k.actions.find(x => x.name === choice); if (a.kind === 'reject' && !confirm('Reject this? The loan can then only be turned down.')) return; act(async () => { const r = await api(`/cases/${open}/checks/${k.key}/decide`, { action: choice, rev: k.rev, reason: why.value, value: a.kind === 'value' ? parseInt(value.value.replace(/\D/g, '')) || 0 : null }); toast('Saved.'); key = null; return r; })(); };
  into.append(h('div', { className: 'list', role: 'radiogroup', 'aria-label': 'Answer' }, k.actions.map(a => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'radio', name: 'a', disabled: bad && clears(a), style: 'width:20px;min-height:20px', onchange: () => { choice = a.name; paint(); } }),
    h('span', {}, a.label, clears(a) && bad ? h('span', { className: 'bad small' }, h('br'), 'Not possible while a basic rule is not met') : clears(a) && two && h('span', { className: 'warn small' }, h('br'), 'Two people must sign'))))), value, why, h('div', {}, btn));
}
function work(p) {
  const done = h('input', { inputMode: 'numeric', value: p.work?.done ?? '', 'aria-label': 'Work done (%)' }), day = h('input', { type: 'date', value: p.work?.visited ?? '', 'aria-label': 'Date of the site visit' });
  return h('div', { className: 'stack' }, h('p', { className: 'soft' }, `${money(p.amount)} can be released once ${p.work_needed}% of the work is done.`),
    p.work && h('p', { className: p.ready ? 'ok' : 'warn' }, p.ready ? `● ${p.work.done}% certified. The CPC team can release this payment.` : `▲ ${p.work.done}% is not enough for this payment.`),
    h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:end' }, box('Work done (%)', done), box('Date of the site visit', day)),
    h('div', {}, h('button', { className: 'main', onclick: act(async () => { const r = await api(`/cases/${open}/work`, { part: p.part, done: parseInt(done.value) || 0, visited: day.value }); toast('Saved.'); return r; }) }, 'Certify the work')));
}
await go(async () => { await list(); if (open) await pick(open, key); else $('#case').append(empty('Choose a loan', 'It will show what has to be checked, and why.')); })();

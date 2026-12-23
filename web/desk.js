import { $, h, api, toast, go, show, money, meter, why, header, checkState, checkDetails, found } from '/web/kural.js';
const user = await header(['credit', 'senior', 'cpc']), setup = await api('/setup');
const who = id => setup.users.find(u => u.id === id)?.name ?? id;
const WAIT = { credit: 'Credit decision', senior: 'Senior approval', terms: 'Terms to be read', final: 'Final check', building: 'Paid in stages', released: 'Released', rejected: 'Not approved' };
const MINE = { credit: ['credit'], senior: ['senior'], cpc: ['terms', 'final', 'building'] }[user.role];
const asked = x => x.account_waiting_for.includes(user.role);
const todo = x => asked(x) || user.role === 'senior' && x.waiting_for.includes('senior') || MINE.includes(x.stage) && !x.checks_left && !(x.stage === 'building' && x.waiting_for.includes('technical'));
let open = location.hash.slice(1), c = null;
async function list() {
  const all = await api('/cases');
  all.sort((a, b) => todo(b) - todo(a));
  $('#list').replaceChildren(...(all.length ? all.map(x => h('button', { className: 'row' + (x.case_id === open ? ' on' : ''), onclick: asked(x) ? () => location.href = '/accounts#' + x.case_id : go(() => pick(x.case_id)) }, h('span', {}, x.name, h('br'), h('span', { className: 'soft small' }, `${x.loan}, ${money(x.amount)}`)), h('span', { className: 'small ' + (todo(x) ? 'warn' : 'soft') }, asked(x) ? 'Account request' : user.role === 'cpc' && x.queue && x.stage === 'final' ? `${x.queue} file` : x.waiting_for.includes('senior') && x.stage !== 'senior' ? 'Check to sign' : x.checks_left ? 'Being checked' : WAIT[x.stage]))) : [h('p', { className: 'row soft' }, 'No cases yet. A field officer sends the first one.')]));
}
async function pick(id) { open = id; history.replaceState(null, '', '#' + id); c = await api('/cases/' + id); await list(); draw(); }
const act = fn => go(async () => { c = await fn(); await list(); draw(); });
function draw() {
  const s = c.session, e = s.eligibility;
  $('#case').replaceChildren(h('h1', {}, c.name), h('p', { className: 'soft small', style: 'margin:4px 0 20px' }, `${s.loan}, ${c.case_id}, ${(c.checks_left.length && c.stage === 'credit' ? 'Being checked' : WAIT[c.stage]).toLowerCase()}`), ...[
    c.project_problem && h('p', { className: 'note bad', style: 'margin-bottom:16px' }, '▲ ' + c.project_problem), sign(), step(), property(), c.evidence.files.length > 0 && h('div', { className: 'gap' }, h('h2', {}, "Customer's papers"), found(c.evidence)), note(), h('div', { className: 'gap' }, h('h2', {}, 'Policy'), meter(e)), why(e.why),
    h('div', { className: 'gap' }, h('h2', {}, `Customer's details, spoken in ${setup.languages[s.language]}`), h('div', { className: 'list' }, s.fields.map(f => h('div', { className: 'row' }, h('span', {}, f.label, h('span', { className: 'soft small' }, h('br'), f.source === 'typed' ? 'Typed by the officer' : 'Said by the customer, confirmed by the officer')), h('span', { className: 'v' }, show(f)))),
      h('div', { className: 'row' }, 'Credit score (practice)', h('span', { className: 'v' }, String(s.bureau.score))), e.ltv != null && h('div', { className: 'row' }, 'Loan to value', h('span', { className: 'v' }, e.ltv + '%')), e.foir != null && h('div', { className: 'row' }, 'Share of income going to EMIs', h('span', { className: 'v' }, e.foir + '%')), e.turnover_pct != null && h('div', { className: 'row' }, 'Loan against yearly sales', h('span', { className: 'v' }, e.turnover_pct + '%')))),
    c.similar.length > 0 && h('div', { className: 'gap' }, h('h2', {}, 'Similar past cases'), h('p', { className: 'soft small', style: 'margin:-8px 0 10px' }, 'Computer-made practice history, not real loans.'), h('div', { className: 'list' }, c.similar.map(p => h('div', { className: 'row small' }, h('span', {}, p.action[0].toUpperCase() + p.action.slice(1), p.differences.length > 0 && h('span', { className: 'soft' }, h('br'), p.differences.map(d => `${d.what}: ${d.then}${d.now != null ? `, now ${d.now}` : ''}`).join('; '))), h('span', { className: 'soft v' }, p.outcome))))),
    h('details', { className: 'gap' }, h('summary', { style: 'cursor:pointer' }, 'History'), h('div', { className: 'list', style: 'margin-top:10px' }, c.history.map(x => h('div', { className: 'row small' }, h('span', {}, x.what), h('span', { className: 'soft v' }, `${who(x.who)}, ${new Date(x.at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`)))))].filter(Boolean));
}
function note() {
  const N = c.visit_note, may = user.role === 'credit' && c.stage === 'credit'; if (!N && !may) return null;
  const t = h('textarea', { placeholder: 'Paste the note from a visit to the customer', 'aria-label': 'Visit note', value: N?.text || '' });
  return h('div', { className: 'gap' }, h('h2', {}, 'Visit note'), h('div', { className: 'stack' }, N && h('div', { className: 'note' }, h('p', {}, N.text), h('p', { className: 'soft small' }, who(N.by))), N && (N.rows.length > 0 || N.flags.length > 0) && h('div', { className: 'list' }, N.rows.map(r => h('div', { className: 'row small' }, h('span', {}, h('span', { className: r.ok ? 'ok' : 'warn' }, r.ok ? '● ' : '▲ '), r.what), h('span', { className: 'v ' + (r.ok ? 'soft' : 'warn') }, r.ok ? 'Note and form agree' : `Note: ${r.note}, form: ${r.form}`))), N.flags.map(f => h('p', { className: 'row small' }, h('span', {}, h('span', { className: f.good ? 'ok' : 'warn' }, f.good ? '● ' : '▲ '), f.text)))),
    may && h('details', {}, h('summary', { style: 'cursor:pointer' }, N ? 'Change the note' : 'Add a note'), h('div', { className: 'stack', style: 'margin-top:10px' }, t, h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: act(() => api(`/cases/${c.case_id}/note`, { note: t.value })) }, 'Read the note'), h('button', { onclick: go(async () => t.value = (await api(`/cases/${c.case_id}/practice-note`)).note) }, 'Practice note'))))));
}
function property() {
  if (!c.checks.length) return null;
  return h('div', { className: 'gap' }, h('h2', {}, 'Checks'), h('div', { className: 'list' }, c.checks.map(k => { const [t, cls] = checkState(k); return h('details', { className: 'row', style: 'display:block' }, h('summary', { style: 'cursor:pointer' }, `${k.label} `, h('span', { className: 'small ' + cls }, t)), h('div', { style: 'margin-top:12px' }, checkDetails(k, who))); }),
    c.project && h('div', { className: 'row' }, "Builder's project", h('span', { className: 'v' }, c.project)), c.valued && h('div', { className: 'row' }, 'Accepted value', h('span', { className: 'v' }, money(c.valued)))));
}
function sign() {
  const k = user.role === 'senior' && c.checks.find(k => k.state === 'first' && k.open);
  if (!k) return null;
  const why = h('textarea', { placeholder: 'Reason, if you send it back', 'aria-label': 'Reason' }), say = action => act(() => api(`/cases/${c.case_id}/checks/${k.key}/decide`, { action, rev: k.rev, reason: why.value }));
  return h('div', { className: 'stack', style: 'margin-bottom:28px' }, h('h2', { style: 'margin:0' }, `${k.label}: needs your signature`), checkDetails(k, who), why, h('div', { className: 'bar' }, h('button', { className: 'main', onclick: say('AGREE') }, 'Agree and sign'), h('button', { className: 'quiet', onclick: say('SEND_BACK') }, 'Send it back')));
}
function step() {
  if (c.stage === 'credit' || c.stage === 'senior') return decision();
  if (c.stage === 'rejected') return h('div', { className: 'note' }, h('p', { className: 'bad' }, h('strong', {}, 'Not approved')), h('p', {}, c.reason));
  const L = c.sanction;
  const head = h('div', { className: 'note' }, h('p', { className: 'ok' }, h('strong', {}, `● Approved: ${money(L.sanctioned_amount)} for ${L.tenure_months} months`)), h('p', { className: 'small' }, h('a', { href: '/letter#' + c.case_id }, 'Sanction letter')), c.fee && h('p', { className: 'soft small' }, `Fee and tax ${money(c.fee.fee + c.fee.tax)}. The customer receives ${money(c.fee.net)}.`), h('p', { className: 'soft small' }, `Practice rate ${L.rate_pct}% a year. Signed by ${who(c.decided_by)}${c.first_signature ? ` after ${who(c.first_signature.by)}` : ''}.`));
  if (c.stage === 'released') return h('div', { className: 'stack' }, head, h('div', { className: 'note' }, h('p', { className: 'ok' }, h('strong', {}, '● Release recorded')), h('p', { className: 'small' }, `Reference ${c.release_ref}. The existing payment system still sends the money.`)));
  return h('div', { className: 'stack' }, head, c.stage === 'terms' && h('p', { className: 'warn' }, '○ The field officer still has to read the terms to the customer.'), user.role === 'cpc' && (c.stage === 'building' ? h('div', { className: 'stack' }, h('h2', { style: 'margin:0' }, 'Payments'), payments()) : final()));
}
function decision() {
  const first = c.first_signature, turn = c.stage === user.role;
  if (c.checks_left.length && c.stage === 'credit' && user.role !== 'credit') return h('p', { className: 'note soft' }, 'Waiting for: ' + c.checks_left.join(', ') + '.');
  if (!turn) return h('p', { className: 'note soft' }, c.stage === 'credit' ? 'Waiting for the credit manager.' : 'Waiting for the senior credit head.');
  let choice = first?.action ?? c.suggested, tags = [];
  const OWN = { name: 'OWN_TERMS', label: 'Approve a different amount or period', kind: 'approve_modified' }, choices = [...c.actions.filter(a => a.kind !== 'reject'), OWN, ...c.actions.filter(a => a.kind === 'reject')];
  const amount = h('input', { inputMode: 'numeric', value: first?.amount ?? c.asked.amount, 'aria-label': 'Amount (₹)' }), months = h('input', { inputMode: 'numeric', value: first?.months ?? c.asked.months, 'aria-label': 'Months' }), own = h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px', hidden: true }, h('label', { className: 'soft small' }, 'Amount (₹)', amount), h('label', { className: 'soft small' }, 'Months', months));
  const stuck = a => c.checks_left.length > 0 && a.kind !== 'reject';
  const why = h('textarea', { placeholder: 'Reason', 'aria-label': 'Reason' }), btn = h('button', { className: 'main' });
  const paint = () => { const a = choices.find(a => a.name === choice); own.hidden = choice !== 'OWN_TERMS'; btn.disabled = !a || stuck(a); btn.textContent = !a ? 'Choose a decision' : stuck(a) ? 'Waiting for the checks' : a.outside_policy && !first ? 'Sign and send to senior head' : a.kind === 'reject' ? 'Reject this loan' : 'Approve'; };
  btn.onclick = act(() => api(`/cases/${c.case_id}/decide`, { action: choice, version: c.version, reason: why.value, tags, ...(choice === 'OWN_TERMS' ? { amount: parseInt(amount.value.replace(/\D/g, '')) || 0, months: parseInt(months.value) || 0 } : {}) })); paint();
  return h('div', { className: 'stack' }, c.checks_left.length > 0 && h('p', { className: 'note warn' }, `○ Before you can approve, these must be cleared: ${c.checks_left.join(', ')}.`), first && h('div', { className: 'note' }, h('p', {}, h('strong', {}, `${who(first.by)} signed first: `), choices.find(a => a.name === first.action)?.label, first.amount ? `: ${money(first.amount)} over ${first.months} months` : ''), h('p', { className: 'soft' }, first.reason)),
    h('div', { className: 'list', role: 'radiogroup', 'aria-label': 'Decision' }, choices.map(a => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'radio', name: 'd', checked: a.name === choice, style: 'width:20px;min-height:20px', onchange: () => { choice = a.name; paint(); } }),
      h('span', {}, a.label, a.outside_policy && h('span', { className: 'warn small' }, h('br'), first ? 'Outside policy' : 'Outside policy: two people must sign'), a.name === c.suggested && h('span', { className: 'soft small' }, h('br'), 'Suggested. Learned from practice data, so judge it yourself.'))))),
    c.suggest_senior && !first && h('p', { className: 'soft small' }, 'Saarathi suggests a senior look at this one.'), own, h('div', { className: 'bar' }, c.reasons.map(t => { const b = h('button', { className: 'small', 'aria-pressed': 'false', style: 'min-height:36px;padding:6px 12px;border:1px solid var(--line);border-radius:18px;background:#fff;color:var(--ink)', onclick: () => { const on = !tags.includes(t); tags = on ? [...tags, t] : tags.filter(x => x !== t); b.setAttribute('aria-pressed', on); b.style.borderColor = on ? 'var(--accent)' : 'var(--line)'; b.style.color = on ? 'var(--accent)' : 'var(--ink)'; } }, t); return b; })), why, h('div', {}, btn));
}
function final() {
  const { papers: P, ids: I, extra, old_loan: old } = c.papers.shape, d = c.papers.data || {}, inputs = {}, box = h('div', { className: 'stack' });
  const put = v => { for (const k in inputs) { const [p, i] = k.split('.'); const x = v[p]?.[i]; if (x) inputs[k].value = x; } if (v.old_loan) loan.value = v.old_loan; };
  const mk = (p, i, label, type = 'text') => (inputs[`${p}.${i}`] = h('input', { type, 'aria-label': `${P[p]}: ${label}`, value: d[p]?.[i] || '' }));
  const loan = h('select', { 'aria-label': old }, [['', 'Choose'], ['none', 'No earlier loan'], ['closed', 'Closed, NOC received'], ['open', 'Still open']].map(([v, t]) => h('option', { value: v, selected: v === (d.old_loan || '') }, t)));
  const save = act(() => { const out = { old_loan: loan.value }; for (const k in inputs) { const [p, i] = k.split('.'); (out[p] ??= {})[i] = inputs[k].value; } return api(`/cases/${c.case_id}/papers`, out); });
  const fill = m => go(async () => { put(await api(`/cases/${c.case_id}/practice-papers?matching=${m}`, {})); await save(); });
  box.append(h('h2', {}, 'Final check'), h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: fill(true) }, 'Practice papers that match'), h('button', { className: 'quiet', onclick: fill(false) }, 'Practice papers with a mistake')),
    ...Object.entries(P).map(([p, name]) => { const file = h('input', { type: 'file', accept: '.pdf,.txt', hidden: true, onchange: go(async () => { const f = new FormData(); f.append('paper', file.files[0]); put({ [p]: await api('/read-paper', f) }); toast('Numbers read from the file. Check them against the paper.'); }) });
      return h('div', { className: 'note' }, h('div', { className: 'bar', style: 'justify-content:space-between' }, h('strong', {}, name), h('button', { onclick: () => file.click() }, 'Read a file'), file), h('div', { style: 'display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:10px' }, Object.entries(I[p]).map(([i, l]) => h('label', { className: 'soft small' }, l, mk(p, i, l))), extra.filter(x => x.paper === p).map(x => h('label', { className: 'soft small' }, x.label, mk(p, x.key, x.label, x.type))))); }),
    old && h('label', { className: 'soft small' }, old, loan), h('div', {}, h('button', { className: 'quiet', onclick: save }, 'Check the papers')));
  if (c.papers.started) box.append(h('div', { className: 'list' }, c.papers.checks.map(x => h('div', { className: 'row' }, h('span', {}, h('span', { className: x.ok ? 'ok' : 'bad' }, x.ok ? '● ' : '▲ '), x.what), h('span', { className: 'v small ' + (x.ok ? 'soft' : 'bad') }, x.detail)))));
  const mortgage = c.checks.find(k => k.key === 'mortgage'), after = c.session.loan === 'Balance transfer loan', held = mortgage && !after && mortgage.state !== 'cleared';
  if (mortgage) box.append(h('p', { className: 'note ' + (mortgage.state === 'cleared' ? 'ok' : held ? 'warn' : 'soft') }, mortgage.state === 'cleared' ? '● The legal officer confirmed the mortgage.' : held ? '○ Waiting for the legal officer to confirm the mortgage.' : 'The mortgage is registered after the present lender is paid and gives up the title deeds.'));
  if (c.conditions.length) box.append(h('div', { className: 'list' }, c.conditions.map(i => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'checkbox', checked: i.done, style: 'width:20px;min-height:20px', onchange: e => act(() => api(`/cases/${c.case_id}/condition`, { item: i.key, done: e.target.checked }))() }), 'Condition met. ' + i.label))));
  const file = c.checks.find(k => k.key === 'file'), [ft, fc] = checkState(file);
  box.append(h('div', { className: 'list' }, h('a', { className: 'row', href: `/checks#${c.case_id}/file` }, h('span', {}, 'File check', h('span', { className: 'soft small' }, h('br'), 'Signatures, stamps, empty boxes and pages')), h('span', { className: 'small ' + fc }, ft === 'Not started' ? 'To do ›' : ft))));
  const ready = file.state === 'cleared' && c.papers.passed && c.stage === 'final' && c.checklist.every(i => i.done) && c.conditions.every(i => i.done) && !held;
  box.append(h('div', { className: 'list' }, c.checklist.map(i => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'checkbox', checked: i.done, style: 'width:20px;min-height:20px', onchange: e => act(() => api(`/cases/${c.case_id}/tick`, { item: i.id, done: e.target.checked }))() }), i.label))),
    c.parts.length ? payments(ready) : h('div', {}, h('button', { className: 'main', disabled: !ready, onclick: () => confirm(`Release ${money(c.fee?.net ?? c.sanction.sanctioned_amount)} for ${c.name}?${c.fee?.fee ? ` ${money(c.fee.fee + c.fee.tax)} is taken off for the fee and tax.` : ''}`) && act(() => api(`/cases/${c.case_id}/release`, {}))() }, 'Release the money')));
  return box;
}
function payments(ready = true) {
  const next = c.parts.find(p => !p.paid);
  return h('div', { className: 'stack' }, h('div', { className: 'list' }, c.parts.map(p => h('div', { className: 'row' }, h('span', {}, p.name, h('span', { className: 'soft small' }, h('br'), p.work ? `${p.work.done}% of the work certified, ${p.work_needed}% needed` : `Needs ${p.work_needed}% of the work done`)), h('span', { className: 'v' }, money(p.amount), h('br'), h('span', { className: 'small ' + (p.paid ? 'ok' : p.ready ? 'warn' : 'soft') }, p.paid ? '● Released' : p.ready ? 'Ready to release' : 'Not yet'))))),
    next && h('div', {}, h('button', { className: 'main', disabled: !ready || !next.ready, onclick: () => confirm(`Release ${money(next.amount)} for ${c.name}?`) && act(() => api(`/cases/${c.case_id}/release?part=${next.part}`, {}))() }, `Release ${money(next.amount)}`)), next && !next.ready && h('p', { className: 'soft small' }, `The technical officer certifies the ${next.name.toLowerCase()} first${c.project ? ", on the builder's project" : ''}.`));
}
await go(async () => { await list(); if (open) await pick(open); else $('#case').append(h('p', { className: 'soft' }, 'Choose a case.')); })();

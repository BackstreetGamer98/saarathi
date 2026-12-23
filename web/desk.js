import { $, h, api, toast, go, show, money, meter, why, header } from '/web/kural.js';
const user = await header(['credit', 'senior', 'cpc']), setup = await api('/setup');
const who = id => setup.users.find(u => u.id === id)?.name ?? id;
const WAIT = { credit: 'Credit decision', senior: 'Senior approval', terms: 'Terms to be read', final: 'Final check', released: 'Released', rejected: 'Not approved' };
const MINE = { credit: ['credit'], senior: ['senior'], cpc: ['terms', 'final'] }[user.role];
let open = location.hash.slice(1), c = null;
async function list() {
  const all = await api('/cases');
  all.sort((a, b) => MINE.includes(b.stage) - MINE.includes(a.stage));
  $('#list').replaceChildren(...(all.length ? all.map(x => h('button', { className: 'row' + (x.case_id === open ? ' on' : ''), onclick: go(() => pick(x.case_id)) }, h('span', {}, x.name, h('br'), h('span', { className: 'soft small' }, `${x.loan}, ${money(x.amount)}`)), h('span', { className: 'small ' + (MINE.includes(x.stage) ? 'warn' : 'soft') }, WAIT[x.stage]))) : [h('p', { className: 'row soft' }, 'No cases yet. A field officer sends the first one.')]));
}
async function pick(id) { open = id; history.replaceState(null, '', '#' + id); c = await api('/cases/' + id); await list(); draw(); }
const act = fn => go(async () => { c = await fn(); await list(); draw(); });
function draw() {
  const s = c.session, e = s.eligibility;
  $('#case').replaceChildren(h('h1', {}, c.name), h('p', { className: 'soft small', style: 'margin:4px 0 20px' }, `${s.loan}, ${c.case_id}, ${WAIT[c.stage].toLowerCase()}`), ...[
    step(), h('div', { className: 'gap' }, h('h2', {}, 'Policy'), meter(e)), why(e.why),
    h('div', { className: 'gap' }, h('h2', {}, `Customer's details, spoken in ${setup.languages[s.language]}`), h('div', { className: 'list' }, s.fields.map(f => h('div', { className: 'row' }, h('span', {}, f.label, h('span', { className: 'soft small' }, h('br'), f.source === 'typed' ? 'Typed by the officer' : 'Said by the customer, confirmed by the officer')), h('span', { className: 'v' }, show(f)))),
      h('div', { className: 'row' }, 'Credit score (practice)', h('span', { className: 'v' }, String(s.bureau.score))), e.ltv != null && h('div', { className: 'row' }, 'Loan to value', h('span', { className: 'v' }, e.ltv + '%')), e.foir != null && h('div', { className: 'row' }, 'Share of income going to EMIs', h('span', { className: 'v' }, e.foir + '%')), e.turnover_pct != null && h('div', { className: 'row' }, 'Loan against yearly sales', h('span', { className: 'v' }, e.turnover_pct + '%')))),
    c.similar.length > 0 && h('div', { className: 'gap' }, h('h2', {}, 'Similar past cases'), h('p', { className: 'soft small', style: 'margin:-8px 0 10px' }, 'Computer-made practice history, not real loans.'), h('div', { className: 'list' }, c.similar.map(p => h('div', { className: 'row small' }, h('span', {}, p.action[0].toUpperCase() + p.action.slice(1)), h('span', { className: 'soft v' }, p.outcome))))),
    h('details', { className: 'gap' }, h('summary', { style: 'cursor:pointer' }, 'History'), h('div', { className: 'list', style: 'margin-top:10px' }, c.history.map(x => h('div', { className: 'row small' }, h('span', {}, x.what), h('span', { className: 'soft v' }, `${who(x.who)}, ${new Date(x.at * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`)))))].filter(Boolean));
}
function step() {
  if (c.stage === 'credit' || c.stage === 'senior') return decision();
  if (c.stage === 'rejected') return h('div', { className: 'note' }, h('p', { className: 'bad' }, h('strong', {}, 'Not approved')), h('p', {}, c.reason));
  const L = c.sanction;
  const head = h('div', { className: 'note' }, h('p', { className: 'ok' }, h('strong', {}, `● Approved: ${money(L.sanctioned_amount)} for ${L.tenure_months} months`)), h('p', { className: 'soft small' }, `Practice rate ${L.rate_pct}% a year. Signed by ${who(c.decided_by)}${c.first_signature ? ` after ${who(c.first_signature.by)}` : ''}.`));
  if (c.stage === 'released') return h('div', { className: 'stack' }, head, h('div', { className: 'note' }, h('p', { className: 'ok' }, h('strong', {}, '● Release recorded')), h('p', { className: 'small' }, `Reference ${c.release_ref}. The existing payment system still sends the money.`)));
  return h('div', { className: 'stack' }, head, c.stage === 'terms' && h('p', { className: 'warn' }, '○ The field officer still has to read the terms to the customer.'), user.role === 'cpc' && final());
}
function decision() {
  const first = c.first_signature, turn = c.stage === user.role;
  if (!turn) return h('p', { className: 'note soft' }, c.stage === 'credit' ? 'Waiting for the credit manager.' : 'Waiting for the senior credit head.');
  let choice = first?.action ?? c.suggested;
  const why = h('textarea', { placeholder: 'Reason', 'aria-label': 'Reason' }), btn = h('button', { className: 'main' });
  const paint = () => { const a = c.actions.find(a => a.name === choice); btn.disabled = !a; btn.textContent = !a ? 'Choose a decision' : a.outside_policy && !first ? 'Sign and send to senior head' : a.kind === 'reject' ? 'Reject this loan' : 'Approve'; };
  btn.onclick = act(() => api(`/cases/${c.case_id}/decide`, { action: choice, version: c.version, reason: why.value })); paint();
  return h('div', { className: 'stack' }, first && h('div', { className: 'note' }, h('p', {}, h('strong', {}, `${who(first.by)} signed first: `), c.actions.find(a => a.name === first.action)?.label), h('p', { className: 'soft' }, first.reason)),
    h('div', { className: 'list', role: 'radiogroup', 'aria-label': 'Decision' }, c.actions.map(a => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'radio', name: 'd', checked: a.name === choice, style: 'width:20px;min-height:20px', onchange: () => { choice = a.name; paint(); } }),
      h('span', {}, a.label, a.outside_policy && h('span', { className: 'warn small' }, h('br'), first ? 'Outside policy' : 'Outside policy: two people must sign'), a.name === c.suggested && h('span', { className: 'soft small' }, h('br'), 'Suggested. Learned from practice data, so judge it yourself.'))))),
    c.suggest_senior && !first && h('p', { className: 'soft small' }, 'Saarathi suggests a senior look at this one.'), why, h('div', {}, btn));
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
  box.append(h('div', { className: 'list' }, c.checklist.map(i => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'checkbox', checked: i.done, style: 'width:20px;min-height:20px', onchange: e => act(() => api(`/cases/${c.case_id}/tick`, { item: i.id, done: e.target.checked }))() }), i.label))),
    h('div', {}, h('button', { className: 'main', disabled: !(c.papers.passed && c.stage === 'final' && c.checklist.every(i => i.done)), onclick: () => confirm(`Release ${money(c.sanction.sanctioned_amount)} for ${c.name}?`) && act(() => api(`/cases/${c.case_id}/release`, {}))() }, 'Release the money')));
  return box;
}
await go(async () => { await list(); if (open) await pick(open); else $('#case').append(h('p', { className: 'soft' }, 'Choose a case.')); })();

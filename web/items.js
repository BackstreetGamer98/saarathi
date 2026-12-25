// The check, decide and sign steps shared by the builder project and dealer pages.
import { h, api, toast, go, money, meter, checkState } from '/web/saarathi.js';
export const TEAM = { projects: 'finance officer', legal: 'legal officer', collhead: 'collections head', cpc: 'CPC team', credit: 'credit manager', senior: 'senior credit head' };
export const day = d => d.split('-').reverse().join('/');
export const box = (label, i) => h('label', { className: 'soft small' }, label, i);
export const rows = pairs => h('div', { className: 'list' }, pairs.filter(Boolean).map(([a, b, cls]) => h('div', { className: 'row' }, a, h('span', { className: 'v ' + (cls || '') }, b))));
const make = (f, v) => f.kind === 'choice' ? h('select', { 'aria-label': f.label }, h('option', { value: '' }, 'Choose'), f.options.map(o => h('option', { selected: o === v }, o))) : h('input', { type: f.kind === 'date' ? 'date' : 'text', inputMode: ['text', 'date'].includes(f.kind) ? 'text' : 'numeric', value: v ?? '', 'aria-label': f.label });
export const grid = (fields, inputs, d = {}) => h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px;align-items:end' }, fields.map(f => box(f.label, inputs[f.key] = make(f, d[f.key]))));
export const read = inputs => Object.fromEntries(Object.entries(inputs).map(([a, i]) => [a, i.value]));
export const state = it => checkState({ ...it, before_approval: true });
export const details = (k, d) => rows(k.fields.filter(f => d[f.key] !== '').map(f => [f.label, f.kind.startsWith('money') ? money(d[f.key]) : f.kind === 'date' ? day(d[f.key]) : String(d[f.key])]));

// x: { p (the record), url, user, who, act, back(), hint(k), release: {key, label(it), ask(it), done} }
export function steps(k, x) {
  const { p, user } = x, it = p.items[k.key], s = h('div', { className: 'stack' }), fills = k.filled_by === user.role && k.open, decides = it && (it.state === 'first' ? 'senior' : k.role) === user.role;
  if (!it && !fills) return null;
  if (it?.action) s.append(h('div', { className: 'note' }, h('p', { className: state(it)[1] }, h('strong', {}, state(it)[0])), h('p', {}, `${it.action}. ${x.who(it.decided_by)}${it.second ? ` and ${x.who(it.second)}` : ''}.`), it.reason && h('p', { className: 'soft' }, it.reason)));
  if (fills && (it?.state !== 'cleared' || k.open)) s.append(form(k, it, x));
  else s.append(meter(it.state === 'first' ? it.final_result : it.result), it.final && it.final.amount !== it.data.amount ? rows([['Approved amount', money(it.final.amount)]]) : '', details(k, it.data));
  if (decides && it.state === 'checked') decide(k, it, s, x);
  if (decides && it.state === 'first') sign(k, s, x);
  const R = x.release;
  if (k.key === R.key && it?.state === 'cleared' && user.role === 'cpc') s.append(h('div', {}, h('button', { className: 'main', onclick: () => confirm(R.ask(it)) && x.act(async () => { const r = await api(`${x.url}/release`, { rev: p.rev }); x.back(); toast(R.done); return r; })() }, `Release ${money(it.final.amount)}`)));
  return s;
}
function form(k, it, x) {
  const inputs = {}, save = x.act(() => api(`${x.url}/items/${k.key}`, read(inputs))), ready = it?.state === 'checked';
  const fill = good => go(async () => { const v = await api(`${x.url}/practice/${k.key}?good=${good}`); for (const a in inputs) inputs[a].value = v[a] ?? ''; await save(); });
  return h('div', { className: 'stack' }, !x.noPractice && h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: fill(true) }, 'Practice details in order'), h('button', { className: 'quiet', onclick: fill(false) }, 'Practice details with a problem')),
    x.hint(k) && h('p', { className: 'soft' }, x.hint(k)), grid(k.fields, inputs, it?.data),
    h('div', {}, h('button', { className: ready ? 'quiet' : 'main', onclick: save }, ready ? 'Check again' : it?.state === 'cleared' ? 'Check again' : k.role === x.user.role ? 'Check against policy' : `Check and send to the ${TEAM[k.role]}`)), ready && meter(it.result), ready && k.role !== x.user.role && h('p', { className: 'note ok' }, `● Sent to the ${TEAM[k.role]}.`));
}
function decide(k, it, into, x) {
  let choice = null; const bad = it.result.hard.length > 0, clears = a => !['hold', 'reject'].includes(a.kind);
  const why = h('textarea', { placeholder: 'Reason', 'aria-label': 'Reason' }), value = h('input', { inputMode: 'numeric', placeholder: 'Approved amount (₹)', 'aria-label': 'Approved amount (₹)', hidden: true }), btn = h('button', { className: 'main', disabled: true }, 'Choose an answer');
  btn.onclick = () => { if (choice.kind === 'reject' && k.key !== x.release.key && !confirm('Are you sure? This can not be opened again.')) return; x.act(async () => { const r = await api(`${x.url}/items/${k.key}/decide`, { action: choice.name, rev: x.p.rev, reason: why.value, value: choice.kind === 'value' ? parseInt(value.value.replace(/\D/g, '')) || 0 : null }); toast(r.items[k.key]?.state === 'first' ? 'Signed. The senior credit head must also sign.' : 'Saved.'); x.back(); return r; })(); };
  into.append(h('div', { className: 'list', role: 'radiogroup', 'aria-label': 'Answer' }, k.actions.map(a => h('label', { className: 'row', style: 'cursor:pointer;justify-content:flex-start' }, h('input', { type: 'radio', name: 'a', disabled: bad && clears(a), style: 'width:20px;min-height:20px', onchange: () => { choice = a; value.hidden = a.kind !== 'value'; btn.disabled = false; btn.textContent = clears(a) ? 'Sign' : 'Save this answer'; } }),
    h('span', {}, a.label, bad && clears(a) && h('span', { className: 'bad small' }, h('br'), 'Not possible while a basic rule is not met'))))), value, why, h('div', {}, btn));
}
function sign(k, into, x) {
  const why = h('textarea', { placeholder: 'Reason, if you send it back', 'aria-label': 'Reason' }), say = action => x.act(async () => { const r = await api(`${x.url}/items/${k.key}/decide`, { action, rev: x.p.rev, reason: why.value }); x.back(); toast('Saved.'); return r; });
  into.append(why, h('div', { className: 'bar' }, h('button', { className: 'main', onclick: say('AGREE') }, 'Agree and sign'), h('button', { className: 'quiet', onclick: say('SEND_BACK') }, 'Send it back')));
}

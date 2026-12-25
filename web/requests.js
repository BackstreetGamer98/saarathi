import { $, h, api, toast, go, header, story, path, sec, words, grouped, empty, holder } from '/web/saarathi.js';
import { box, grid, read, rows, steps } from '/web/items.js';
const user = await header(), setup = await api('/setup'), who = id => setup.users.find(u => u.id === id)?.name ?? id;
let S = await api('/setups'), open = location.hash.slice(1), p = null;
const boss = ['expert', 'senior'].includes(user.role), STATE = { waiting: ['Waiting to be turned on', 'warn'], on: ['● In use', 'ok'], off: ['Turned off', 'soft'] };
const kindOf = f => ({ ...f, kind: f.kind === 'yesno' ? 'choice' : f.kind });
async function list() {
  const all = await api('/requests'); S = await api('/setups');
  const can = S.setups.filter(s => s.state === 'on' && s.fills === user.role);
  const box = $('#list');
  grouped(box, all.map(x => ({ mine: x.turn === user.role, over: x.state !== 'open', el: h('button', { className: 'row' + (x.id === open ? ' on' : ''), onclick: go(() => pick(x.id)) }, h('span', {}, x.about, h('span', { className: 'soft small' }, h('br'), x.name)), h('span', { className: 'small v ' + (x.turn === user.role ? 'warn' : 'soft') }, x.turn === user.role ? 'To do' : { open: `With ${holder(x.turn).name}`, approved: 'Approved', declined: 'Declined' }[x.state])) })), can.length ? 'No requests yet. Start one below.' : 'No requests for you yet.');
  if (can.length) box.append(h('p', { className: 'group' }, 'Start a new one'), h('div', { className: 'list' }, can.map(s => h('button', { className: 'row', style: 'color:var(--accent)', onclick: () => start(s) }, s.name))));
  if (boss) box.append(h('p', { className: 'group' }, 'Kinds of request'), h('div', { className: 'list' }, S.setups.map(s => h('button', { className: 'row' + (s.code === open ? ' on' : ''), onclick: () => about(s) }, h('span', {}, s.name, h('span', { className: 'soft small' }, h('br'), `${holder(s.fills).name} fills it in`)), h('span', { className: 'small v ' + STATE[s.state][1] }, STATE[s.state][0]))), user.role === 'expert' ? h('button', { className: 'row', style: 'color:var(--accent)', onclick: build }, 'Set up a new kind of request') : ''));
}
const act = fn => go(async () => { try { p = await fn(); } catch (e) { if (p) { p = await api('/requests/' + p.id).catch(() => p); draw(); } throw e; } open = p.id; await list(); draw(); });
async function pick(id) { p = await api('/requests/' + id); open = id; await list(); draw(); }
function draw() {
  history.replaceState(null, '', '#' + open); const k = p.kinds[0];
  $('#case').replaceChildren(h('h1', {}, p.about), h('p', { className: 'soft small', style: 'margin:4px 0 20px' }, `${k.label}, ${p.id}`), story(p.story, p.id), steps(k, { p, url: '/requests/' + p.id, user, who, act, back: () => {}, hint: () => '', noPractice: true, release: { key: k.key } }) || '', sec('How this goes', 'Who does what', false, path(k.path, p.items[k.key]?.state ?? ''))); words($('#case'));
}
function start(s) {
  p = null; open = ''; const i = {}, name = h('input', { 'aria-label': 'Who or what it is about' });
  $('#case').replaceChildren(h('h1', { style: 'margin-bottom:20px' }, s.name), h('div', { className: 'stack' }, box('Who or what it is about', name), grid(s.fields.map(kindOf), i), h('div', {}, h('button', { className: 'main', onclick: act(async () => { const r = await api('/requests', { code: s.code, about: name.value, data: read(i) }); toast('Sent.'); return r; }) }, 'Check and send'))));
}
const ruleRows = s => s.rules.length ? h('div', { className: 'list' }, s.rules.map(r => h('div', { className: 'row' }, h('span', {}, r.label, h('span', { className: 'small ' + (r.circular ? 'soft' : 'warn') }, h('br'), r.circular || 'No circular, so two people must always sign')), h('span', { className: 'small soft v' }, r.must ? 'Can’t be signed away' : 'The senior head may allow it')))) : h('p', { className: 'note warn' }, 'No rules, so two people must always sign.');
function about(s) {
  open = s.code; p = null; const i = {}, out = h('div'), on = async v => { await api(`/setups/${s.code}/switch`, { on: v }); toast(v ? 'Turned on.' : 'Turned off.'); await list(); about(S.setups.find(x => x.code === s.code)); };
  $('#case').replaceChildren(h('h1', {}, s.name), h('p', { className: STATE[s.state][1], style: 'margin:4px 0 20px' }, STATE[s.state][0]), h('div', { className: 'stack' }, rows([['Filled in by', S.fills[s.fills]], ['Decided by', S.decides[s.decides]], ['Set up by', who(s.by)]]), h('h2', { style: 'margin:0' }, 'Rules'), ruleRows(s), h('h2', { style: 'margin:0' }, 'Try it'), grid(s.fields.map(kindOf), i),
    h('div', {}, h('button', { className: 'quiet', onclick: go(async () => { const { meter } = await import('/web/saarathi.js'); out.replaceChildren(meter(await api(`/setups/${s.code}/test`, read(i)))); }) }, 'Check these details')), out,
    user.role === 'senior' && s.state !== 'on' ? h('div', {}, h('button', { className: 'main', onclick: go(() => on(true)) }, 'Turn it on')) : s.state === 'on' ? h('div', {}, h('button', { className: 'quiet', onclick: go(() => on(false)) }, 'Turn it off')) : h('p', { className: 'soft' }, 'The senior credit head turns it on.')));
}
function build() {
  p = null; open = ''; let F = [{ label: '', kind: 'money0', options: '' }], R = [];
  const name = h('input', { 'aria-label': 'Name' }), pickOf = (o, l) => h('select', { 'aria-label': l }, h('option', { value: '' }, 'Choose'), Object.entries(o).map(([k, t]) => h('option', { value: k }, t))), fills = pickOf(S.fills, 'Filled in by'), decides = pickOf(S.decides, 'Decided by'), boxes = h('div', { className: 'stack' }), rules = h('div', { className: 'stack' });
  const line = (cols, ...kids) => h('div', { className: 'note', style: `display:grid;grid-template-columns:${cols};gap:10px;align-items:end` }, kids), inp = (o, k, l, more = {}) => box(l, h('input', { value: o[k] ?? '', 'aria-label': l, oninput: e => o[k] = e.target.value, onchange: () => k === 'label' && paint(), ...more })), sel = (o, k, l, opts) => box(l, h('select', { 'aria-label': l, onchange: e => { o[k] = e.target.value; paint(); } }, opts.map(([v, t]) => h('option', { value: v, selected: v === o[k] }, t))));
  const drop = (a, i) => h('button', { 'aria-label': 'Remove', onclick: () => { a.splice(i, 1); paint(); } }, 'Remove');
  function paint() {
    boxes.replaceChildren(...F.map((f, i) => line('2fr 1.4fr 2fr auto', inp(f, 'label', 'Name of the box'), sel(f, 'kind', 'Type', Object.entries(S.types)), f.kind === 'choice' ? inp(f, 'options', 'Choices, with commas') : h('span'), drop(F, i))));
    rules.replaceChildren(...R.map((r, i) => line('1.6fr 1.3fr 1fr 2fr auto auto', sel(r, 'field', 'Box', [['', 'Choose'], ...F.filter(f => f.label).map(f => [f.label, f.label])]), sel(r, 'op', 'Rule', Object.entries(S.ops)), inp(r, 'value', 'Value'), inp(r, 'circular', 'Circular number'), h('label', { className: 'soft small', style: 'padding-bottom:10px' }, h('input', { type: 'checkbox', checked: r.must, style: 'width:20px;min-height:20px', onchange: e => r.must = e.target.checked }), ' Must'), drop(R, i))));
  }
  paint();
  const sample = () => { name.value = 'Loan for solar panels'; fills.value = 'officer'; decides.value = 'credit'; F = [{ label: 'Cost of the panels', kind: 'money0' }, { label: 'Credit score', kind: 'count' }, { label: 'Owns the roof', kind: 'yesno' }]; R = [{ field: 'Credit score', op: '>=', value: '700', circular: 'PRACTICE/CR/2026/01', must: false }, { field: 'Owns the roof', op: '==', value: 'Yes', circular: '', must: true }]; paint(); };
  $('#case').replaceChildren(h('h1', { style: 'margin-bottom:20px' }, 'New kind of request'), h('div', { className: 'stack' }, h('div', {}, h('button', { className: 'quiet', onclick: sample }, 'Practice example')), h('div', { className: 'note', style: 'display:grid;grid-template-columns:2fr 1fr 1fr;gap:14px;align-items:end' }, box('Name', name), box('Filled in by', fills), box('Decided by', decides)),
    h('h2', { style: 'margin:8px 0 0' }, 'Boxes on the form'), boxes, h('div', {}, h('button', { onclick: () => { F.push({ label: '', kind: 'text' }); paint(); } }, 'Add a box')), h('h2', { style: 'margin:8px 0 0' }, 'Rules'), h('p', { className: 'soft small', style: 'margin:0' }, 'Name the circular each rule comes from. Without one, two people must always sign. “Must” means nobody can sign it away.'), rules, h('div', {}, h('button', { onclick: () => { R.push({ field: '', op: '<=', value: '', circular: '', must: false }); paint(); } }, 'Add a rule')),
    h('div', {}, h('button', { className: 'main', onclick: go(async () => { const r = await api('/setups', { name: name.value, fills: fills.value, decides: decides.value, fields: F, rules: R }); toast('Saved. The senior credit head can now turn it on.'); await list(); about(S.setups.find(s => s.code === r.code)); }) }, 'Save'))));
}
await go(async () => { open = open.split('/')[0]; await list(); if (open.startsWith('Q-')) await pick(open); else $('#case').append(empty('Choose a request', 'It will show what was asked, the rules it is checked against and who decides.')); })();

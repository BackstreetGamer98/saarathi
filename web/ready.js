// The Set up page: put in any file, look at what was read, agree, and see what is still left. `python run.py check` shows the same list.
import { ours, $, h, api, go, header, toast, holder } from '/web/saarathi.js';
const user = await header(), app = $('#app'), may = ['expert', 'senior'].includes(user.role);
const KIND = { customers: 'A list of customers', people: 'A list of your staff', rates: 'Interest rates', circular: 'A circular' };
const GO = { 'AI model': '/ai', Circulars: '/ask' };
const mark = ok => ok ? ['chip ok', '● Ready'] : ok === false ? ['chip bad', '▲ To do'] : ['chip soft', '○ Optional'];
const cards = h('div', { className: 'stack' }), list = h('div', { className: 'stack' });

// ---- put in files
async function look(file, waiting, card, kind) {
  card ??= cards.appendChild(h('section', { className: 'note stack' }));
  const name = file?.name || waiting, close = () => card.remove();
  card.replaceChildren(h('p', { role: 'status' }, h('strong', { style: 'font-weight:600' }, name), h('br'), h('span', { className: 'soft' }, 'Reading it on this computer.')));
  const f = new FormData(); if (file) f.append('file', file); else f.append('waiting', waiting); if (kind) f.append('kind', kind);
  let r; try { r = await api('/inbox/look', f); } catch (e) { return card.replaceChildren(top(name, null), h('p', { className: 'bad', role: 'alert' }, e.message), kind ? again() : '', h('div', {}, h('button', { onclick: close }, 'Close'))); }
  function again() { return h('label', { className: 'bar' }, h('span', { className: 'soft small' }, 'This file is'), h('select', { 'aria-label': 'What this file is', style: 'width:auto', onchange: e => e.target.value && look(file, waiting, card, e.target.value) }, h('option', { value: '' }, 'Choose'), Object.entries(KIND).map(([k, t]) => h('option', { value: k, selected: k === (r?.kind || kind) }, t)))); }
  function top(n, x) { return h('div', { className: 'bar', style: 'justify-content:space-between' }, h('span', {}, h('strong', { style: 'font-weight:600' }, n), x && h('span', { className: 'soft' }, KIND[x.kind] ? `  ${KIND[x.kind]}` : '')), r && r.kind !== 'paper' && again()); }
  const save = async body => { const x = await api('/inbox/save', { kind: r.kind, waiting: waiting || '', ...body }); if (x.wrong) return x.wrong;
    card.replaceChildren(...[h('p', { className: 'ok' }, `● ${name}: ${x.say}`), x.problems?.length > 0 && h('ul', { className: 'warn', style: 'margin:0;padding-left:20px' }, x.problems.map(p => h('li', {}, p))), h('div', {}, h('button', { onclick: close }, 'Close'))].filter(Boolean)); await status(); };
  const photo = r.photo && h('p', { className: 'warn small' }, '▲ This was read from a photo or a scan. Compare every value with the paper.');
  if (!KIND[r.kind]) return card.replaceChildren(top(name, r), h('p', {}, r.say), h('div', {}, h('button', { onclick: close }, 'Close')));
  const form = r.kind === 'circular' ? circular(r, save) : table(r, save);
  card.replaceChildren(top(name, r), ...[photo, r.say && h('p', { className: 'warn' }, r.say), ...form, h('div', { className: 'bar' }, form.button, h('button', { onclick: close }, 'Leave it out'))].filter(Boolean));
}
const press = (text, fn, wrong) => h('button', { className: 'main', onclick: async e => { e.target.disabled = true; wrong.textContent = ''; try { await fn(); } catch (x) { wrong.textContent = x.message; } e.target.disabled = false; } }, text);

function table(r, save) {
  const wrong = h('p', { className: 'bad', role: 'alert' }), rows = r.rows.map(x => ({ ...x })), said = [];
  const cell = (row, c) => { const opts = r.choices[c.key]; const set = e => row[c.key] = e.target.value;
    return opts ? h('select', { 'aria-label': c.label, style: 'min-width:120px', onchange: set }, h('option', { value: '' }, 'Choose'), opts.map(([v, t]) => h('option', { value: v, selected: v === row[c.key] }, t))) : h('input', { 'aria-label': c.label, value: row[c.key] || '', style: 'min-width:110px', oninput: set }); };
  const body = h('tbody'); const paint = () => body.replaceChildren(...rows.slice(0, 100).flatMap((row, i) => [h('tr', {}, r.columns.map(c => h('td', { style: 'padding:6px' }, cell(row, c))), h('td', { style: 'padding:6px' }, h('button', { className: 'small', 'aria-label': `Leave out line ${i + 1}`, onclick: () => { rows.splice(i, 1); said.length = 0; paint(); } }, 'Leave out'))), said[i] && h('tr', {}, h('td', { colSpan: r.columns.length + 1, className: 'bad small', style: 'padding:0 6px 8px' }, `▲ ${said[i]}`))].filter(Boolean)));
  paint();
  // one choice for every line where the file did not say
  const all = r.columns.filter(c => r.choices[c.key] && rows.some(x => !x[c.key])).map(c => h('label', { className: 'bar' }, h('span', { className: 'soft small' }, `${c.label} for the lines that have none`), h('select', { 'aria-label': `${c.label} for the lines that have none`, style: 'width:auto', onchange: e => { rows.forEach(x => { x[c.key] ||= e.target.value; }); paint(); } }, h('option', { value: '' }, 'Choose'), r.choices[c.key].map(([v, t]) => h('option', { value: v }, t)))));
  const out = [h('p', { className: 'soft small' }, `${rows.length} line${rows.length === 1 ? '' : 's'} read. Change anything that is wrong.${rows.length > 100 ? ' The first 100 are shown; all of them are saved.' : ''}`), ...all, h('div', { className: 'table still', style: 'overflow-x:auto' }, h('table', {}, h('thead', {}, h('tr', {}, r.columns.map(c => h('th', {}, c.label)), h('th', {}, ''))), body)),
    r.left_out.length > 0 && h('p', { className: 'soft small' }, `Not kept: ${r.left_out.join(', ')}. Saarathi has no place for these, and ID and phone numbers are never kept.`), r.problems.length > 0 && h('ul', { className: 'warn small', style: 'margin:0;padding-left:20px' }, r.problems.map(p => h('li', {}, p))), wrong];
  out.button = press({ customers: 'Give them to the officers', people: 'Save these people', rates: 'Use these rates' }[r.kind], async () => { if (!rows.length) throw new Error('There is no line left to save.'); const bad = await save({ rows }); if (bad) { said.length = 0; bad.forEach(b => said[b.row] = b.say); paint(); throw new Error(`${bad.length} line${bad.length > 1 ? 's need' : ' needs'} a change first. Nothing was saved yet.`); } }, wrong);
  return out;
}
function circular(r, save) {
  const wrong = h('p', { className: 'bad', role: 'alert' }), num = h('input', { value: r.number, placeholder: 'HO/CREDIT/2026/14', 'aria-label': 'Circular number' }), rep = h('input', { placeholder: 'Only if it replaces an older one', 'aria-label': 'Number it replaces' }), only = h('input', { type: 'checkbox', style: 'width:auto;min-height:0' });
  const area = h('select', { 'aria-label': 'What it is about' }, h('option', { value: '' }, 'Choose'), r.areas.map(a => h('option', { selected: a === r.area }, a))), text = h('textarea', { rows: 9, value: r.text, 'aria-label': 'Text of the circular' });
  const box = (t, i) => h('label', { style: 'display:grid;gap:5px' }, h('span', { className: 'soft small' }, t), i);
  const out = [r.limits.length > 0 && h('div', {}, h('p', { style: 'font-weight:600;margin-bottom:6px' }, `Saarathi found ${r.limits.length} limit${r.limits.length > 1 ? 's' : ''}. Are they right?`), h('div', { className: 'list' }, r.limits.map(l => h('div', { className: 'row' }, h('span', {}, l.what, h('br'), h('span', { className: 'soft small' }, l.sentence)), h('span', { className: 'v' }, l.value))))),
    h('div', { style: 'display:grid;grid-template-columns:1fr 1fr;gap:14px' }, box('Circular number', num), box(r.area ? 'What it is about. This is a guess, so check it' : 'What it is about', area), box('Replaces', rep), h('label', { className: 'bar', style: 'align-self:end' }, only, h('span', {}, 'Only managers may see it'))),
    h('details', { className: 'sec' }, h('summary', {}, 'Read or correct the text'), h('div', { className: 'body stack' }, text, h('p', { className: 'soft small' }, 'If a limit is missing above, its sentence may be written in a way Saarathi does not know. The guide docs/BUILD_ON_IT.md shows sentences it understands.'))), wrong];
  out.button = press('Use this circular', () => save({ circular: { number: num.value, area: area.value, replaces: rep.value, managers_only: only.checked, text: text.value } }), wrong);
  return out;
}
function drop() {
  const pick = h('input', { type: 'file', multiple: true, hidden: true, onchange: e => { [...e.target.files].forEach(f => look(f)); e.target.value = ''; } });
  const zone = h('button', { className: 'dropzone', onclick: () => pick.click(), ondragover: e => { e.preventDefault(); zone.classList.add('over'); }, ondragleave: () => zone.classList.remove('over'), ondrop: e => { e.preventDefault(); zone.classList.remove('over'); [...e.dataTransfer.files].forEach(f => look(f)); } }, h('strong', { style: 'font-weight:600' }, 'Put your files here'), h('span', { className: 'soft' }, 'Customers, staff, interest rates or circulars, as PDF, Word, Excel, CSV, text or a photo. Drop them here or click.'), h('span', { className: 'soft small' }, 'You see what was read before anything is saved.'));
  return h('div', {}, zone, pick);
}

// ---- what is left
async function change(mode) {
  if (!confirm(mode === 'company' ? 'Start again with your own data? The made-up customers are kept and you can go back.' : 'Go back to the made-up customers? Your own data is kept.')) return;
  await api('/ready/mode', { mode });
  app.replaceChildren(h('div', { className: 'note big', role: 'status' }, 'Saarathi is starting again. This page comes back by itself. The first time it can take a few minutes.'));
  await new Promise(r => setTimeout(r, 5000));
  for (let i = 0; i < 600; i++) { try { const s = await (await fetch('/api/setup')).json(); if (s.own === (mode === 'company')) { const boss = s.users.find(u => u.role === 'senior'); await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user: boss.id }) }); return location.reload(); } } catch {} await new Promise(r => setTimeout(r, 1500)); }
  app.replaceChildren(h('p', { className: 'note bad' }, 'Saarathi did not come back. Look at the window where it was started.'));
}
const status = go(async () => {
  const rows = await api('/ready'), left = rows.filter(r => r.ok === false).length;
  list.replaceChildren(h('h2', { style: 'margin:0' }, left ? `${left} thing${left > 1 ? 's' : ''} left to do` : ours ? 'Everything that is needed is ready' : 'What is ready'),
    h('div', { className: 'list' }, rows.map(r => { const [cls, text] = mark(r.ok); return h('div', { className: 'row', style: 'align-items:flex-start' }, h('span', { style: 'min-width:0' }, h('strong', { style: 'font-weight:600' }, r.what), h('br'), r.says, r.how && h('span', { className: 'soft small', style: 'display:block;margin-top:3px' }, r.how), GO[r.what] && h('a', { href: GO[r.what], className: 'small', style: 'display:block;margin-top:3px' }, 'Open')), h('span', { className: cls }, text)); })));
});
const boss = holder('senior').name;
app.replaceChildren(h('div', { className: 'stack' },
  ours ? may ? drop() : h('p', { className: 'note' }, `${holder('expert').name} or ${boss} can put in your company's files here.`)
    : h('div', { className: 'note' }, h('p', { className: 'big' }, 'Use your own data'), h('p', { className: 'soft', style: 'margin:4px 0 12px' }, 'Saarathi starts again without the made-up customers. Then you put in your files here: PDF, Word, Excel, photos, anything. You can come back to the made-up customers at any time.'), user.role === 'senior' ? h('button', { className: 'main', onclick: go(() => change('company')) }, 'Use my own data') : h('p', {}, `Only ${boss}, the senior credit head, can switch. Choose ${boss} under Switch person.`)),
  cards, list, ours && user.role === 'senior' && h('div', {}, h('button', { onclick: go(() => change('practice')) }, 'Go back to the made-up customers'))));
await status();
if (ours && may) for (const w of await api('/inbox')) look(null, w);

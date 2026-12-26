// The AI model page: which model helps Saarathi, if any. Only the senior head can change it. A key is typed here and never shown again.
import { $, h, api, go, toast, header, holder, become } from '/web/saarathi.js';
const user = await header();
let d = await api('/ai'), pick = d.cards.some(c => c.use === location.hash.slice(1)) ? location.hash.slice(1) : d.use, here = null, busy = '', wrong = '';
const mine = user.role === d.who, boss = holder(d.who), app = $('#app');
const HINT = { gemini: 'Make a key in Google AI Studio, with billing turned on, or ask your IT team for the company key.', claude: 'Your IT team makes it in the Claude Console.', local: 'Only if your server asks for one. Most do not.' };
const field = (label, input, hint) => h('label', { style: 'display:grid;gap:6px' }, h('span', { className: 'soft small' }, label), input, hint && h('span', { className: 'soft small' }, hint));
const values = () => ({ use: pick, model: $('#model')?.value || '', url: $('#url')?.value || '', key: $('#key')?.value || '' });
// Somebody else picked a row: say who chooses, and carry on as that person with the same row open.
const ask = c => h('div', { className: 'stack', style: 'padding:0 18px 18px 50px' }, c.use === 'local' && whatIsHere(), h('p', {}, `Only ${boss.name}, the ${boss.title.toLowerCase()}, can switch to this.`), h('div', {}, h('button', { type: 'button', className: 'main', title: 'Practice only: carry on as this person', onclick: go(() => become(boss, '/ai#' + c.use)) }, `Continue as ${boss.name}`)));
async function look() { const typed = values(); here = null; try { here = await api('/ai/here'); } catch { here = []; } if (pick !== 'local') return; if (here[0] && $('#model') && !typed.model) typed.url = here[0].url; draw(mine ? { ...typed, ...($('#model') ? { model: $('#model').value, key: $('#key').value } : {}) } : null); }
// Whether a local model is running on this computer, and how to get one.
function whatIsHere() {
  if (!here) return h('p', { className: 'soft small', role: 'status' }, 'Looking for a local model on this computer.');
  if (here.some(x => x.models.length)) return h('div', { className: 'stack', style: 'gap:8px' }, here.filter(x => x.models.length).map(x => h('div', {}, h('p', { className: 'ok small', style: 'margin-bottom:6px' }, `● ${x.name} is running here${mine ? '. Choose a model:' : `, with ${x.models.length} model${x.models.length > 1 ? 's' : ''}.`}`), mine && h('div', { className: 'bar chips' }, x.models.slice(0, 12).map(n => h('button', { type: 'button', className: 'pill', onclick: () => { $('#url').value = x.url; $('#model').value = n; } }, n))))));
  return h('div', { className: 'note', role: 'status' }, h('p', { className: 'warn' }, h('strong', { style: 'font-weight:600' }, here.length ? `${here[0].name} is running here, but it has no model yet.` : 'No local model is running on this computer.')), h('p', { className: 'soft small', style: 'margin:4px 0 8px' }, 'To add one to this computer:'),
    h('ol', { style: 'margin:0;padding-left:20px;display:grid;gap:5px' }, !here.length && h('li', {}, 'Install Ollama from ', h('a', { href: 'https://ollama.com/download', target: '_blank', rel: 'noopener' }, 'ollama.com'), ' and open it.'), h('li', {}, 'In Terminal, type ', h('code', {}, 'ollama pull gemma3:4b'), ' and wait until it finishes.'), h('li', {}, 'Come back here and press ', h('button', { type: 'button', className: 'small', onclick: look }, 'Look again'), '.')),
    mine && h('p', { className: 'soft small', style: 'margin-top:8px' }, 'If your company has its own model server, type its address below instead.'));
}
function form(c) {  // what this choice needs, under its own row
  const list = h('datalist', { id: 'models' });
  const find = ['gemini', 'local'].includes(c.use) && h('button', { type: 'button', className: 'quiet', style: 'white-space:nowrap', onclick: go(async () => { const names = await api('/ai/models', values()); list.replaceChildren(...names.map(n => h('option', { value: n }))); $('#model').focus();
    found.replaceChildren(...(names.length ? names.slice(0, 12).map(n => h('button', { type: 'button', className: 'pill', onclick: () => { $('#model').value = n; } }, n)) : [h('span', { className: 'soft small' }, 'No model is there yet. Install one first.')])); }) }, 'Find models'), found = h('div', { className: 'bar chips' });
  const key = c.asks_key && h('input', { id: 'key', type: 'password', autocomplete: 'off', spellcheck: false, placeholder: c.has_key ? 'A key is saved. Leave this empty to keep it' : c.use === 'local' ? 'Not needed for most' : 'Paste the key here' });
  return h('div', { className: 'stack', style: 'padding:4px 18px 18px 50px' },
    c.use === 'local' && whatIsHere(),
    c.use === 'local' && field('Address of the model', h('input', { id: 'url', value: c.url, spellcheck: false }), 'Ollama on this computer uses http://localhost:11434/v1. LM Studio uses http://localhost:1234/v1.'),
    key && field('API key', key, h('span', {}, HINT[c.use], ' It is kept on this computer only.')),
    c.has_key && c.asks_key && h('div', {}, h('button', { type: 'button', className: 'small', onclick: go(async () => { if (!confirm(`Remove the saved key for ${c.label}?`)) return; d = await api('/ai/forget', { use: c.use }); draw(); toast('The key was removed.'); }) }, 'Remove the saved key')),
    c.use !== 'off' && field('Model', h('div', { className: 'bar', style: 'flex-wrap:nowrap' }, h('input', { id: 'model', value: c.model, list: 'models', spellcheck: false, placeholder: 'Name of the model' }), find || null, list)), found);
}
async function save() {
  busy = 'on'; wrong = ''; const sent = values(); draw(sent);
  try { d = await api('/ai', sent); pick = d.use; toast(d.use === 'off' ? 'No AI model is used now.' : `${d.label} is in use. It read the test sentence in ${d.seconds} seconds.`); busy = ''; draw(); }
  catch (e) { busy = ''; wrong = e.message; draw(sent); }
}
function draw(typed) {
  const now = d.cards.find(c => c.use === d.use), c = d.cards.find(c => c.use === pick);
  app.replaceChildren(h('section', { className: 'stack' },
    h('div', { className: 'note', style: 'display:flex;gap:16px;align-items:center;justify-content:space-between' }, h('div', {}, h('p', { className: 'soft small' }, 'In use now'), h('p', { className: 'big', style: 'font-size:18px;font-weight:600' }, now.label, d.model && h('span', { className: 'soft', style: 'font-weight:400' }, `, ${d.model}`)), h('p', { className: 'soft small' }, now.where.split('. ')[0].replace(/\.$/, '') + '.')), h('span', { className: 'chip ' + (now.outside ? 'warn' : 'ok') }, now.outside ? 'Text leaves the company' : 'Text stays inside')),
    !mine && h('p', { className: 'note' }, `You are ${user.name}. ${boss.name}, the ${boss.title.toLowerCase()}, chooses the model, because it decides where customers’ words may go. Click any choice to read about it.`),
    h('form', { onsubmit: e => { e.preventDefault(); save(); } }, h('div', { className: 'list', role: 'radiogroup', 'aria-label': 'AI model' }, d.cards.map(x => h('div', { style: 'border-bottom:1px solid var(--line)' },
      h('label', { className: 'row', style: 'border:0;justify-content:flex-start;align-items:flex-start;cursor:pointer' }, h('input', { type: 'radio', name: 'use', checked: x.use === pick, disabled: !!busy, style: 'width:20px;min-height:20px;margin-top:2px;flex:none', onchange: () => { pick = x.use; wrong = ''; draw(); if (pick === 'local') look(); } }),
        h('span', { style: 'flex:1;min-width:0' }, h('strong', { style: 'font-weight:600' }, x.label), h('br'), h('span', { className: 'soft small' }, x.about), h('br'), h('span', { className: 'small ' + (x.outside ? 'warn' : 'ok') }, x.ready ? x.where : x.why)), x.use === d.use && h('span', { className: 'chip ok' }, 'In use')),
      x.use === pick && x.use !== d.use && !mine && ask(x), mine && x.use === pick && x.use !== 'off' && x.ready && form(x)))),
      mine && c.ready && !(pick === 'off' && d.use === 'off') && h('div', { className: 'stack', style: 'margin-top:16px' }, wrong && h('p', { className: 'note bad', role: 'alert' }, wrong), h('div', { className: 'bar' }, h('button', { className: 'main', disabled: !!busy || !c.ready }, busy ? 'Trying it with a made-up sentence' : c.use === 'off' ? 'Use no AI model' : 'Test it and use it'), h('span', { className: 'soft small' }, c.use === 'off' ? '' : 'It is used only if it reads a made-up sentence right.'))))),
    h('aside', { className: 'stack' }, h('div', { className: 'note' }, h('h2', { style: 'font-size:16px;margin:0 0 8px' }, 'What it helps with'), h('ul', { className: 'points' }, h('li', {}, 'Understanding what the customer said, when the built-in rules miss something. The officer still confirms every value.'), h('li', {}, 'Saying a policy answer in clearer words. The exact words of the circulars stay beside it.'))),
      h('div', { className: 'note' }, h('h2', { style: 'font-size:16px;margin:0 0 8px' }, 'What it can never do'), h('ul', { className: 'points' }, h('li', {}, 'Approve or reject a loan, or change a limit.'), h('li', {}, 'See the customer’s name, phone, PAN or Aadhaar number. They are hidden first. If hiding fails, nothing is sent. Another person’s name said in passing may get through.'), h('li', {}, 'Stop the work. If it does not answer, Saarathi goes on with its own rules.'))),
      d.cap != null && h('div', { className: 'note' }, h('p', { className: 'soft small' }, 'Spent this month, a high guess'), h('p', { className: 'big' }, `$${d.spent.toFixed(2)} of $${d.cap.toFixed(0)}`), h('p', { className: 'soft small' }, 'It stops at the limit. SAARATHI_MONTHLY_CAP_USD in .env changes it.'))));
  if (typed) for (const k of ['model', 'url', 'key']) if ($('#' + k)) $('#' + k).value = typed[k];
  if (busy) for (const e of app.querySelectorAll('form input, form button')) e.disabled = true;
}
draw(); if (pick === 'local') look();

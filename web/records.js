import { $, h, api, go, header } from '/web/kural.js';
import { box, rows } from '/web/items.js';
await header(['credit', 'senior', 'expert', 'collhead', 'cpc']);
const setup = await api('/setup'), who = id => setup.users.find(u => u.id === id)?.name ?? (id === 'kural' || id === 'system' || id === 'rlhf' || id === 'outcome-feed' ? 'Saarathi' : id);
const TABS = [['history', 'History'], ['learning', 'Suggestions'], ['whatif', 'Try a limit'], ['system', 'System']], page = h('section'), menu = h('div', { className: 'list' });
$('#app').className = 'wrap two'; $('#app').append(h('section', {}, h('h1', { style: 'margin-bottom:18px' }, 'Records'), menu), page);
const show = {
  async history() {
    const find = h('input', { placeholder: 'Find a case, a person or an event', 'aria-label': 'Find in the history' }), list = h('div', { className: 'list' }), check = h('p', { className: 'small', style: 'margin:0 0 14px' });
    const load = go(async () => { const d = await api('/records/history?q=' + encodeURIComponent(find.value)); check.className = 'small ' + (d.check.valid ? 'ok' : 'bad'); check.textContent = d.check.valid ? `● ${d.check.checked} entries checked. Nothing was changed or removed.` : '▲ The history was changed. Stop and find out why.';
      list.replaceChildren(...(d.rows.length ? d.rows.map(r => h('div', { className: 'row small' }, h('span', {}, r.what, h('span', { className: 'soft' }, h('br'), [r.name, r.case].filter(Boolean).join(', '))), h('span', { className: 'soft v' }, who(r.who), h('br'), new Date(r.at * 1000).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })))) : [h('p', { className: 'row soft' }, 'Nothing found.')])); });
    let t; find.oninput = () => { clearTimeout(t); t = setTimeout(load, 300); }; page.replaceChildren(h('h2', {}, 'History'), find, h('div', { style: 'height:14px' }), check, list); await load();
  },
  async learning() {
    const d = await api('/records/learning');
    page.replaceChildren(h('h2', {}, 'How good the suggestions are'), rows([['Decisions made by managers', String(d.decisions)], ['Same as the suggestion', d.decisions ? `${d.agreed} (${Math.round(100 * d.share)}%)` : '0'], ['Different from the suggestion', String(d.changed)], ['Loans whose result is known', String(d.results)], ['Examples it learned from', `${d.examples}, of which ${d.made_up} are made up`]]),
      h('p', { className: 'soft small', style: 'margin-top:14px' }, 'A loan’s result is noted after three months on its account. Suggestions never approve anything, and most of what they learned from is made up, so judge each loan yourself.'));
  },
  async whatif() {
    const all = await api('/records/limits'), loan = h('select', { 'aria-label': 'Loan' }, all.map(x => h('option', { value: x.app }, x.label))), limit = h('select', { 'aria-label': 'Limit' }), value = h('input', { inputMode: 'decimal', 'aria-label': 'New limit' }), out = h('div', { className: 'stack' });
    const fill = () => limit.replaceChildren(...all.find(x => x.app === loan.value).limits.map(l => h('option', { value: l.key }, l.label))); loan.onchange = fill; fill();
    const say = (name, c) => [name, c.all ? `${c.now ?? '?'} → ${c.then} of ${c.all}` : 'None yet'];
    page.replaceChildren(h('h2', {}, 'Try a different limit'), h('p', { className: 'soft', style: 'margin-bottom:14px' }, 'See how many past loans would be inside the limit. Nothing is changed: only a circular can change a limit.'),
      h('div', { className: 'note', style: 'display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px;align-items:end' }, box('Loan', loan), box('Limit', limit), box('New limit', value)), h('div', { style: 'margin:16px 0' }, h('button', { className: 'main', onclick: go(async () => { const r = await api('/records/what-if', { app: loan.value, limit: limit.value, value: parseFloat(value.value) });
        out.replaceChildren(rows([[r.limit, r.now == null ? `No circular → ${r.then}${r.unit}` : `${r.now}${r.unit} → ${r.then}${r.unit}`], say('Practice history inside the limit', r.practice), say('Your own cases inside the limit', r.real)])); }) }, 'Try it')), out);
  },
  async system() { page.replaceChildren(h('h2', {}, 'System'), rows((await api('/records/system')).map(x => [x.what, x.says, x.ok ? '' : 'warn']))); },
};
const draw = go(async () => { const at = show[location.hash.slice(1)] ? location.hash.slice(1) : 'history'; menu.replaceChildren(...TABS.map(([k, t]) => h('button', { className: 'row' + (k === at ? ' on' : ''), onclick: () => location.hash = k }, t))); await show[at](); });
addEventListener('hashchange', draw); await draw();

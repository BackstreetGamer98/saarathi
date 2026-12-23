// Saarathi beside another system. This page is Saarathi's own; plugin.js puts it in a panel there and does the typing on that page for it.
// Everything here is the same as on the big screens, because it is the same code. "Open full screen" shows the big screens themselves.
import { $, h, api, go, toast, story, numbers, money, load, me, face, crew, become } from '/web/kural.js';
import { documentPart, matchTitle } from '/web/documents.js';
const box = $('#panel'), site = new URLSearchParams(location.search).get('site') || '', tell = m => parent.postMessage({ saarathi: true, ...m }, site || location.origin);
const wide = to => tell({ do: 'wide', to });
let page = { host: '', name: '', values: {} }, cases = [], c = null, rows = [], map = {}, tab = 'case', teach = null, filled = new Set(), note = '';
const TABS = [['case', 'This case'], ['documents', 'Documents'], ['fill', 'Fill this page']];
const tidy = v => String(v ?? '').toLowerCase().replace(/[₹,\s.]/g, '');
function fill() {
  const left = rows.filter(r => r.value && !filled.has(r.key)), other = rows.filter(r => r.value && page.values[r.key] && tidy(page.values[r.key]) !== tidy(r.value));
  return h('div', { className: 'stack' }, h('p', { className: 'soft' }, 'Saarathi types the values into the boxes on the page beside this. It never presses Save.'),
    other.length > 0 && h('p', { className: 'note warn' }, `▲ ${other.length} box${other.length > 1 ? 'es' : ''} on the page say${other.length > 1 ? '' : 's'} something else than this case. Look at the orange lines before you save there.`),
    h('div', {}, h('button', { className: 'main', style: 'width:100%', onclick: () => tell({ do: 'fill', rows, map }) }, 'Fill the page')), note && h('p', { className: 'small', role: 'status' }, note),
    h('div', { className: 'list' }, rows.filter(r => r.value).map(r => { const there = page.values[r.key], bad = there && tidy(there) !== tidy(r.value);
      return h('button', { className: 'row' + (teach === r.key ? ' on' : ''), onclick: () => { teach = teach === r.key ? null : r.key; note = teach ? `Now click the box on the page for “${r.label}”.` : ''; tell({ do: 'teach', row: teach && r }); draw(); } }, h('span', {}, r.label, bad && h('span', { className: 'warn small' }, h('br'), `The page says ${there}`)), h('span', { className: 'v ' + (bad ? 'warn' : filled.has(r.key) || there ? 'ok' : 'soft') }, `${r.value} ${bad ? '▲' : filled.has(r.key) || there ? '●' : '○'}`)); })),
    left.length > 0 && filled.size > 0 && h('p', { className: 'soft small' }, 'For a line that was not filled, click it here and then click its box on the page. Saarathi remembers it for next time.'));
}
function draw() {
  const pick = h('select', { 'aria-label': 'Customer', onchange: e => go(() => open(e.target.value))() }, h('option', { value: '' }, cases.length ? 'Choose a customer' : 'No customers yet'), cases.map(x => h('option', { value: x.case_id, selected: x.case_id === c?.case_id }, `${x.name}, ${x.loan}, ${x.case_id.split('-').at(-1)}`)));
  const same = !c && page.name ? cases.filter(x => tidy(x.name) === tidy(page.name)) : [];
  box.replaceChildren(...[
    h('div', { className: 'panel-me' }, face(me.name), h('span', { style: 'flex:1' }, h('strong', {}, me.name), h('br'), h('span', { className: 'soft small' }, me.title)), h('button', { className: 'small', onclick: () => { signed(); } }, 'Switch person'), h('button', { className: 'quiet small', onclick: () => wide(c ? HOME(c) : '/today') }, 'Open full screen')),
    pick, same.length > 0 && h('div', { className: 'note' }, h('p', {}, `The page beside this shows ${page.name}.`), h('div', { className: 'bar', style: 'margin-top:8px' }, same.slice(0, 4).map(x => h('button', { className: 'quiet small', onclick: go(() => open(x.case_id)) }, `Open the ${x.loan.toLowerCase()}, ${x.case_id.split('-').at(-1)}`)))),
    !c && h('div', { className: 'stack' }, h('p', { className: 'soft' }, 'Choose a customer to see the case, read their documents, check policy and fill this page.'), h('div', { className: 'list' }, [['Today', '/today'], ...(me.role === 'officer' ? [['Start a new loan', '/field']] : []), ['Ask about policy', '/ask'], ['All of Saarathi', '/today']].slice(0, me.role === 'officer' ? 3 : 2).map(([t, to]) => h('button', { className: 'row', onclick: () => wide(to) }, t, h('span', { className: 'soft' }, '›'))))),
    c && h('nav', { className: 'tabs', 'aria-label': 'Parts' }, TABS.map(([k, t]) => h('button', { className: 'go' + (k === tab ? ' on' : ''), 'aria-pressed': String(k === tab), onclick: () => { tab = k; draw(); if (k === 'fill') tell({ do: 'read', rows, map }); } }, t))),
    c && tab === 'case' && h('div', {}, h('h1', {}, c.name), h('p', { className: 'soft', style: 'margin:3px 0 14px' }, `${c.session.loan} of ${money(c.asked.amount)}`), story(c.story, c.case_id),
      h('button', { className: 'row note', style: 'margin-bottom:22px', onclick: () => { tab = 'documents'; draw(); } }, 'Documents against policy', h('span', { className: 'chip ' + matchTitle(c.match)[1] }, matchTitle(c.match)[0])),
      c.numbers.length > 0 && [h('h2', {}, 'This loan in numbers'), numbers(c.numbers)]),
    c && tab === 'documents' && documentPart(c, me, r => { c = r; draw(); }), c && tab === 'fill' && fill()].filter(Boolean));
}
const HOME = x => ({ officer: `/field#${x.case_id}`, legal: `/checks#${x.case_id}`, technical: `/checks#${x.case_id}` }[me.role] || (['service', 'collector', 'collhead'].includes(me.role) && x.stage === 'released' ? `/accounts#${x.case_id}` : ['credit', 'senior', 'cpc'].includes(me.role) ? `/desk#${x.case_id}` : '/today'));
async function open(id) {
  filled = new Set(); note = ''; teach = null; page.values = {};
  c = id ? await api('/cases/' + id) : null; rows = id ? await api('/plugin/cases/' + encodeURIComponent(id)) : [];
  if (id) sessionStorage.panelCase = id; else delete sessionStorage.panelCase;
  draw(); if (id) tell({ do: 'read', rows, map });
}
async function signed() {  // who is using the panel
  tell({ do: 'hello' });
  const s = await api('/setup');
  box.replaceChildren(h('h1', {}, 'Who are you?'), h('p', { className: 'soft', style: 'margin:3px 0 16px' }, 'Practice sign-in. There are no passwords yet.'), h('div', { className: 'list' }, s.users.map(u => h('button', { className: 'row', style: 'justify-content:flex-start', onclick: go(async () => { await api('/login', { user: u.id }); location.reload(); }) }, face(u.name), h('span', {}, h('strong', {}, u.title), `, ${u.name}`)))));
}
addEventListener('message', e => {
  if (e.source !== parent || e.origin !== (site || location.origin) || !e.data?.saarathi) return;
  const m = e.data;
  if (m.page) { const news = m.page.host !== page.host; page = { ...page, ...m.page }; if (news && me) go(async () => { map = await api('/plugin/map?host=' + encodeURIComponent(page.host)); draw(); })(); else if (me && !c) draw(); }
  if (m.values) { page.values = m.values; if (tab === 'fill') draw(); }
  if (m.filled) { filled = new Set(m.filled); const n = rows.filter(r => r.value).length, left = n - filled.size; note = left ? `Filled ${filled.size} of ${n}. For the rest, click a line here, then its box on the page.` : 'All filled. Check them, then save the page yourself.'; draw(); }
  if (m.taught) go(async () => { const r = rows.find(r => r.key === m.taught.key); teach = null;
    if (!m.taught.ok) note = `“${r.label}” does not fit that box. Fill it by hand.`;
    else { filled.add(r.key); if (!m.taught.selector) note = 'Filled. This box has no name, so Saarathi can not remember it.'; else { await api('/plugin/map', { host: page.host, field: r.key, selector: m.taught.selector }); map[r.key] = m.taught.selector; note = `Saarathi will remember “${r.label}” on this page.`; } }
    tell({ do: 'read', rows, map }); draw(); })();
});
addEventListener('click', e => { const a = e.target.closest('a[href]'); if (a) { e.preventDefault(); wide(a.getAttribute('href')); } }, true);  // a big screen never opens inside the narrow panel
await go(async () => {
  if (!await load()) return signed();
  cases = await api('/cases'); tell({ do: 'hello' });
  if (sessionStorage.panelCase && cases.some(x => x.case_id === sessionStorage.panelCase)) await open(sessionStorage.panelCase); else draw();
})();

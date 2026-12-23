import { $, h, api, go, header } from '/web/kural.js';
await header();
await go(async () => {
  const m = await api('/policy-map'), C = Object.fromEntries(m.concepts.map(c => [c.id, c])), R = Object.fromEntries(m.rules.map(r => [r.id, r]));
  const link = id => h('a', { href: '#' + id }, C[id].label), unsorted = m.rules.filter(r => !r.sorted);
  const rows = (b, parent = null, depth = 0) => m.concepts.filter(c => c.branch === b && c.parent === parent).flatMap(c => [
    h('a', { className: 'row', href: '#' + c.id, style: `min-height:44px;padding:9px 16px 9px ${16 + depth * 20}px` }, c.label, c.rules.length > 0 && h('span', { className: 'soft small' }, String(c.rules.length))), ...rows(b, c.id, depth + 1)]);
  $('#tree').append(...Object.entries(m.branches).map(([b, name]) => h('details', { id: 'b-' + b, style: 'margin-bottom:12px' }, h('summary', { style: 'cursor:pointer;padding:8px 0;font-weight:600' }, name), h('div', { className: 'list' }, rows(b)))),
    unsorted.length > 0 && h('a', { href: '#unsorted' }, `Not sorted yet (${unsorted.length})`) || '');
  const ruleRow = r => h('div', { className: 'row', style: 'display:block' }, h('p', {}, r.text), h('p', { className: 'soft small' }, r.circular),
    r.replaced_by && h('p', { className: 'small' }, `Replaced by ${r.replaced_by}.`),
    m.facts.filter(f => f[0] === r.id).map(([, rel, to]) => h('p', { className: 'small' }, h('span', { className: 'soft' }, m.relations[rel].label + ' '), link(to))));
  function draw() {
    const id = decodeURIComponent(location.hash.slice(1)), c = C[id], box = $('#concept');
    document.querySelectorAll('#tree a.row').forEach(a => { const on = a.getAttribute('href') === '#' + id; a.style.background = on ? '#e9f1fa' : ''; on ? a.setAttribute('aria-current', 'true') : a.removeAttribute('aria-current'); });
    const down = m.policy_source === 'fallback' && h('p', { className: 'bad', style: 'margin-bottom:16px' }, 'The policy service is not answering. Backup limits are shown.');
    if (id === 'unsorted') return box.replaceChildren(...[down, h('h1', {}, 'Not sorted yet'), h('p', { className: 'soft', style: 'margin:4px 0 20px' }, 'Saarathi could not tell what these rules are about. Read them yourself.'), h('div', { className: 'list' }, unsorted.map(ruleRow))].filter(Boolean));
    if (!c) { $('#b-topic').open = true; return box.replaceChildren(...[down, h('p', { className: 'soft' }, 'Choose a category to see its rules and what it connects to. The number is how many rules it has.')].filter(Boolean)); }
    $('#b-' + c.branch).open = true;
    const groups = {};
    for (const [a, rel, b] of m.facts) { if (R[a]) continue; if (a === id) (groups[m.relations[rel].label] ??= []).push(b); if (b === id) (groups[m.relations[rel].back] ??= []).push(a); }
    const inside = m.concepts.filter(x => x.parent === id).map(x => x.id);
    if (inside.length) groups['Includes'] = inside;
    box.replaceChildren(...[down, h('p', { className: 'soft small' }, [m.branches[c.branch], ...c.path.slice(0, -1)].join(' → ')), h('h1', {}, c.label), c.about && h('p', { style: 'margin-top:8px' }, c.about),
      c.names.length > 0 && h('p', { className: 'soft small', style: 'margin-top:8px' }, 'Also called: ' + c.names.join(', ')),
      Object.keys(groups).length > 0 && h('div', { className: 'gap' }, h('h2', {}, 'Connections'), h('div', { className: 'list' }, Object.entries(groups).map(([k, ids]) => h('div', { className: 'row' }, h('span', { className: 'soft' }, k), h('span', { className: 'v' }, ids.flatMap((x, i) => [i > 0 && ', ', link(x)])))))),
      c.branch !== 'detail' && h('div', { className: 'gap' }, h('h2', {}, 'Rules'), c.rules.length ? h('div', { className: 'list' }, c.rules.map(x => ruleRow(R[x]))) : h('p', { className: 'note soft' }, 'No circular mentions this yet.'))].filter(Boolean));
  }
  addEventListener('hashchange', draw); draw();
})();

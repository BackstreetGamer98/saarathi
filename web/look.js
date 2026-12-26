// One loan to read, for people whose own pages do not show it. Whoever has the next step is named, and nothing can be decided here.
import { $, h, api, go, money, header, story, numbers, words } from '/web/saarathi.js';
import { documentPart } from '/web/documents.js';
const user = await header();
await go(async () => {
  const id = location.hash.slice(1), box = $('#app'); if (!/^CASE-/.test(id)) { location.href = '/today'; return; }
  const draw = c => { box.className = 'wrap'; box.replaceChildren(...[h('h1', {}, c.name), h('p', { className: 'soft', style: 'margin:4px 0 20px' }, `${c.session.loan} of ${money(c.asked.amount)}, ${c.case_id}`), story(c.story, id),
    c.numbers.length > 0 && h('div', { style: 'margin-bottom:32px' }, h('h2', {}, c.sanction ? 'The approved loan in numbers' : 'This loan in numbers'), numbers(c.numbers)), documentPart(c, user, draw)].filter(Boolean)); words(box); };
  draw(await api('/cases/' + id));
})();
addEventListener('hashchange', () => location.reload());

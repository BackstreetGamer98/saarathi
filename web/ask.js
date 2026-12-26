import { $, h, api, toast, go, header } from '/web/saarathi.js';
await header();
let asked = '', turn = 0;
const open = id => location.hash = encodeURIComponent(id);
// Turns **bold** and [circular number] into real elements; everything else stays plain text.
const rich = (text, ids) => text.split(/(\*\*[^*]+\*\*|\[[^\]]+\])/).map(p => p.startsWith('**') ? h('strong', {}, p.slice(2, -2)) : ids.includes(p.slice(1, -1)) ? h('button', { className: 'small', style: 'padding:0 2px;min-height:0', onclick: () => open(p.slice(1, -1)) }, p.slice(1, -1)) : p);
$('#ask').onsubmit = e => { e.preventDefault(); go(async () => {
  const q = $('#q').value.trim(), btn = $('#ask button'), box = $('#answer');
  if (q.length < 2) return;
  btn.disabled = true; box.replaceChildren(h('p', { className: 'soft' }, 'Looking through the circulars'));
  try { const r = await api('/brain/ask', { question: q }); asked = q; draw(r); } catch (e) { box.replaceChildren(); throw e; } finally { btn.disabled = false; }
})(); };
function draw(r) {
  const T = { sure: ['ok', '● Found in the circulars'], unsure: ['warn', '▲ Not a sure match. A policy expert will check it too.'], sent: ['warn', '○ No circular answers this. It was sent to the policy expert.'],
    outside: ['soft', '○ Only questions about lending policy can be answered here.'], blocked: ['bad', r.by_expert ? '▲ The policy expert has marked this question as not allowed.' : '▲ This looked like an attempt to trick the assistant. It was stopped and recorded.'] }[r.status];
  const lines = r.answer.split('\n').filter(l => l.trim());
  $('#answer').replaceChildren(h('div', { className: 'note stack' }, h('p', { className: T[0] }, h('strong', {}, T[1])), lines.map(l => h('p', {}, rich(l.replace(/^\s*[-*•]\s+/, ''), r.circulars))),
    r.quotes && h('details', { className: 'sec' }, h('summary', {}, 'The exact words of the circulars'), h('div', { className: 'body stack' }, r.quotes.split('\n').filter(l => l.trim()).map(l => h('p', {}, rich(l.replace(/^\s*[-*•]\s+/, ''), r.circulars))))),
    r.answer && h('p', { className: 'soft small' }, r.ai ? `Worded by ${r.by || 'an AI model'}. Its figures were checked against the circulars.` : 'Quoted from the circulars.', r.note && ` ${r.note}`),
    r.answer && h('div', {}, h('button', { onclick: go(async e => { e.target.disabled = true; try { await api('/brain/doubt', { question: asked, answer: r.answer.slice(0, 4000), confidence: r.confidence }); } catch (x) { e.target.disabled = false; throw x; } toast('Sent to the policy expert.'); }) }, 'This looks wrong'))));
}
async function list() {
  const mine = ++turn, q = $('#find').value.trim(), { circulars } = await api('/brain/circulars?q=' + encodeURIComponent(q));
  if (mine !== turn) return;
  const row = c => h('button', { className: 'row', onclick: () => open(c.circular_number) }, h('span', {}, c.file_name.replace(/^[0-9a-f]{8}_|\.(pdf|txt|md)$/g, '').replace(/^SME rule: /, ''), h('br'), h('span', { className: 'soft small' }, c.circular_number)), h('span', { className: 'small soft' }, c.status !== 'ACTIVE' ? 'Replaced' : c.access_tier === 'manager' ? 'Managers only' : ''));
  if (!circulars.length) return $('#list').replaceChildren(h('p', { className: 'note soft' }, 'No circular found.'));
  if (q) return $('#list').replaceChildren(h('div', { className: 'list' }, circulars.map(row)));
  const areas = Map.groupBy(circulars, c => c.department);
  $('#list').replaceChildren(...[...areas].map(([a, cs]) => h('details', { style: 'margin-bottom:12px' }, h('summary', { style: 'cursor:pointer;padding:8px 0;font-weight:600' }, `${a} (${cs.length})`), h('div', { className: 'list' }, cs.map(row)))));
}
async function route() {
  const id = decodeURIComponent(location.hash.slice(1));
  $('#find').hidden = !!id;
  if (!id) return list();
  const c = await api(`/brain/circular?id=${encodeURIComponent(id)}&q=${encodeURIComponent(asked)}`);
  $('#list').replaceChildren(h('button', { style: 'padding-left:0', onclick: () => location.hash = '' }, '‹ All circulars'), h('div', { className: 'note stack' }, h('div', {}, h('p', {}, h('strong', {}, c.title)), h('p', { className: 'soft small' }, `${c.circular_id}, ${c.department}`)),
    c.status !== 'ACTIVE' && h('p', { className: 'bad' }, '▲ Replaced. Do not use this circular.'), c.clauses.map(x => h('p', { style: 'white-space:pre-wrap' }, x.text)), c.total_chunks > c.clauses.length && h('p', { className: 'soft small' }, `Showing ${c.clauses.length} of ${c.total_chunks} parts, closest to your question first.`)));
}
let wait; $('#find').oninput = () => { clearTimeout(wait); wait = setTimeout(go(list), 300); };
addEventListener('hashchange', go(route)); await go(route)();

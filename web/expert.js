import { $, h, api, toast, go, header } from '/web/kural.js';
await header(['expert']);
const { areas } = await api('/brain'), when = t => new Date(t).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const TABS = { questions: 'Questions to check', add: 'Add a circular', circulars: 'Circulars', blocked: 'Blocked attempts' };
let d = null, timer;
const field = (label, el, hint) => h('label', { className: 'small soft' }, label, el, hint && h('span', {}, hint));
const area = () => h('select', {}, h('option', { value: '' }, 'Choose'), areas.map(a => h('option', {}, a)));
const number = () => h('input', { maxLength: 64, placeholder: 'PRACTICE/CV/2026/07' }), old = () => h('input', { maxLength: 64, placeholder: 'Leave empty if it replaces nothing' });
const LIMIT = 'A limit in this area is used in loan checks straight away.';
const load = async () => { d = await api('/brain/review'); };
const tab = () => TABS[location.hash.slice(1)] ? location.hash.slice(1) : 'questions';
function draw() {
  const t = tab(), n = { questions: d.tickets.length, blocked: d.incidents.length };
  $('#tabs').replaceChildren(...Object.entries(TABS).map(([k, label]) => h('a', { className: 'row', href: '#' + k, style: k === t ? 'background:#eaf2fc' : '', 'aria-current': k === t && 'page' }, label, n[k] > 0 && h('span', { className: 'soft small' }, String(n[k])))));
  $('#page').replaceChildren(h('h2', {}, TABS[t]), ...[PAGES[t]()].flat());
  clearTimeout(timer);
  if (t === 'circulars' && d.documents.some(x => ['QUEUED', 'PROCESSING'].includes(x.ingest_status))) timer = setTimeout(go(async () => { await load(); if (tab() === 'circulars') draw(); }), 2000);
}
const again = async text => { toast(text); await load(); draw(); };
const PAGES = {
  questions: () => d.tickets.length ? h('div', { className: 'list' }, d.tickets.map(t => h('button', { className: 'row', onclick: () => question(t) }, h('span', {}, t.canonical_query), h('span', { className: 'soft small v' }, t.ask_count > 1 ? `Asked ${t.ask_count} times` : when(t.created_at))))) : h('p', { className: 'note soft' }, 'Nothing to check. Questions that no circular answers come here.'),
  add() {
    const file = h('input', { type: 'file', accept: '.pdf,.txt,.md' }), typed = h('textarea', { maxLength: 4000, placeholder: 'The maximum loan-to-value (LTV) ratio for used commercial vehicles is 75% of the valuation.' }), q = h('input', { maxLength: 500, placeholder: 'What is the highest loan to value for a used truck?' });
    const num = number(), where = area(), rep = old(), only = h('input', { type: 'checkbox', style: 'width:20px;min-height:20px' }), byHand = h('div', { className: 'stack', hidden: true }, field('The rule', typed), field('A question it answers', q)), byFile = field('File (PDF or text)', file);
    const swap = h('button', { type: 'button', style: 'padding-left:0;justify-self:start', onclick: () => { byHand.hidden = !byHand.hidden; byFile.hidden = !byHand.hidden; swap.textContent = byHand.hidden ? 'Type a rule instead' : 'Use a file instead'; } }, 'Type a rule instead');
    const save = h('button', { className: 'main', onclick: go(async () => {
      if (!where.value) return toast('Choose an area.');
      if (byHand.hidden && !file.files[0]) return toast('Choose a file.');
      save.disabled = true;
      try {
        if (byHand.hidden) { const f = new FormData(); for (const [k, v] of Object.entries({ file: file.files[0], circular: num.value, area: where.value, managers_only: only.checked, replaces: rep.value.trim() })) f.append(k, v); await api('/brain/upload', f); }
        else await api('/brain/rule', { question: q.value, rule: typed.value, circular: num.value, area: where.value, managers_only: only.checked, replaces: rep.value.trim() });
      } finally { save.disabled = false; }
      await load(); location.hash = 'circulars'; toast(byHand.hidden ? 'File received. It is being read now.' : 'Rule added.');
    }) }, 'Add');
    return h('div', { className: 'note stack' }, byFile, byHand, swap, field('Circular number', num), field('Area', where, LIMIT), field('Replaces circular', rep), h('label', { className: 'bar' }, only, 'Managers only'), h('div', {}, save));
  },
  circulars: () => h('div', { className: 'list' }, d.documents.map(x => { const S = { INDEXED: ['ok', '● In use'], FAILED: ['bad', '▲ Not added'], QUEUED: ['soft', '○ Waiting'], PROCESSING: ['soft', '○ Being read'] }[x.ingest_status], gone = x.policy_status !== 'ACTIVE';
    return h('div', { className: 'row' }, h('span', {}, x.file_name.replace(/^[0-9a-f]{8}_/, ''), h('br'), h('span', { className: 'soft small' }, `${x.circular_number}, ${x.department}${x.access_tier === 'manager' ? ', managers only' : ''}`), x.error_message && h('p', { className: 'bad small' }, x.error_message)), h('span', { className: 'small v ' + (gone ? 'soft' : S[0]) }, gone ? 'Replaced' : S[1])); })),
  blocked: () => d.incidents.length ? h('div', { className: 'list' }, d.incidents.map(x => h('div', { className: 'row' }, h('span', {}, x.malicious_query, h('br'), h('span', { className: 'soft small' }, x.attack_type.replaceAll('_', ' '))), h('span', { className: 'soft small v' }, x.user_email.split('@')[0], h('br'), when(x.created_at))))) : h('p', { className: 'note soft' }, 'None. Attempts to trick the assistant, and files with hidden instructions, are listed here.'),
};
function question(t) {
  const text = h('textarea', { style: 'min-height:140px', maxLength: 4000 }), num = number(), where = area(), rep = old();
  const send = (approve, done) => go(async () => { if (approve && !where.value) return toast('Choose an area.'); await api('/brain/answer', { ticket: t.ticket_id, approve, answer: text.value, circular: num.value, area: where.value || 'Operations', replaces: rep.value.trim() }); await again(done); });
  $('#page').replaceChildren(h('button', { style: 'padding-left:0', onclick: draw }, '‹ All questions'), h('h2', {}, t.canonical_query), h('div', { className: 'stack' },
    h('div', { className: 'note' }, h('p', { className: 'soft small' }, 'Closest text found'), h('p', { style: 'white-space:pre-wrap' }, t.closest_rag_answer)),
    field('The right answer', text), field('Circular number', num), field('Area', where, LIMIT), field('Replaces circular', rep),
    h('div', { className: 'bar' }, h('button', { className: 'main', onclick: send(true, 'Answer added.') }, 'Approve this answer'), h('button', { className: 'quiet', onclick: () => confirm('Refuse this question from now on, for everyone?') && send(false, 'Saarathi will refuse this question from now on.')() }, 'Not a proper question'))));
}
addEventListener('hashchange', () => d && draw());
await go(async () => { try { await load(); draw(); } catch (e) { if (e.status === 401) throw e; $('#page').replaceChildren(h('p', { className: 'note bad' }, e.message)); } })();

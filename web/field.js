import { $, h, api, toast, go, show, meter, speak, header, MARK, money, found } from '/web/kural.js';
await header(['officer']);
const setup = await api('/setup'), app = $('#app');
let s = null, heard = '', editing = null, playing = false, mic = null;
const url = p => `/sessions/${s.id}${p}`;
const draw = (...kids) => app.replaceChildren(...kids.flat().filter(Boolean));

async function home() {
  s = null; heard = ''; editing = null; history.replaceState(null, '', '/field');
  const mine = await api('/cases');
  const STAGE = { credit: 'With credit manager', senior: 'With senior head', terms: 'Read the terms', final: 'Final check', building: 'Paid in stages', released: 'Money released', rejected: 'Not approved' };
  const [first, ...rest] = [...Map.groupBy(setup.loans, l => l.group)].map(([g, ls]) => h('div', { style: 'margin-bottom:28px' }, h('h2', {}, g), h('div', { className: 'list' }, ls.map(l => h('button', { className: 'row', onclick: () => language(l) }, l.label, h('span', { className: 'soft' }, '›'))))));
  draw(h('div', { className: 'half' }, h('section', {}, h('h1', { style: 'margin-bottom:20px' }, 'New loan'), first),
    h('section', { style: 'padding-top:54px' }, mine.length ? [h('h2', {}, 'Sent cases'), h('div', { className: 'list', style: 'margin-bottom:28px' }, mine.map(c => h('button', { className: 'row', onclick: go(() => caseScreen(c.case_id)) }, h('span', {}, c.name, h('br'), h('span', { className: 'soft small' }, `${c.loan}, ${money(c.amount)}`)), h('span', { className: c.stage === 'terms' || c.waiting_for.includes('officer') ? 'warn small' : 'soft small' }, c.waiting_for.includes('officer') ? c.stage === 'credit' ? 'Check the identity' : 'Fix the file' : c.checks_left ? 'Property checks' : STAGE[c.stage]))))] : null, rest)));
}
function language(loan) {
  draw(h('div', { className: 'narrow' }, h('button', { style: 'padding-left:0', onclick: go(home) }, '‹ All loans'), h('h1', {}, loan.label), h('p', { className: 'soft', style: 'margin:6px 0 20px' }, 'Which language does the customer speak?'),
    h('div', { className: 'list' }, Object.entries(setup.languages).map(([k, v]) => h('button', { className: 'row', onclick: go(async () => { s = await api('/sessions', { language: k, loan: loan.key }); keep(); ask(); }) }, v, h('span', { className: 'soft' }, '›'))))));
}
const keep = () => history.replaceState(null, '', '#' + s.id);

const inLang = () => s.language === 'en' ? 'aloud' : `aloud in ${setup.languages[s.language]}`;
function ask() {
  const say = setup.consent[s.language], tag = setup.speech_tags[s.language];
  let rec = null;
  const answer = (agreed, method, clip) => go(async () => {
    const f = new FormData(); f.append('agreed', agreed); f.append('method', method); if (clip) f.append('clip', clip, 'consent');
    s = await api(url('/consent'), f); talk();
  })();
  const paint = () => draw(h('div', { className: 'narrow' }, h('h1', {}, 'Ask for consent'), h('p', { style: 'font-size:22px;margin:20px 0 6px' }, setup.consent.en),
    h('button', { onclick: () => speak(say, tag) }, `Read it ${inLang()}`),
    h('div', { className: 'bar', style: 'margin-top:20px' },
      rec ? [h('p', { className: 'warn', style: 'width:100%' }, '● Recording the answer, 15 seconds at most'), h('button', { className: 'main', onclick: async () => answer(true, 'voice', await rec.stop()) }, 'Customer said yes'), h('button', { className: 'quiet', onclick: async () => { await rec.stop(); answer(false, 'voice'); } }, 'Customer said no')]
        : [h('button', { className: 'main', onclick: go(async () => { rec = await record(15000); paint(); }) }, 'Record the answer'), h('button', { className: 'quiet', onclick: () => answer(true, 'practice') }, 'Practise without a customer'), h('button', { onclick: () => answer(false, 'practice') }, 'Customer said no')])));
  paint();
}

async function record(max) {
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { throw new Error('The microphone is not available. Allow it in the browser, or practise without a customer.'); }
  const r = new MediaRecorder(stream), parts = []; r.ondataavailable = e => parts.push(e.data); r.start();
  const done = new Promise(ok => r.onstop = () => { stream.getTracks().forEach(t => t.stop()); ok(new Blob(parts, { type: r.mimeType })); });
  if (max) setTimeout(() => r.state === 'recording' && r.stop(), max);
  return { stop: () => { if (r.state === 'recording') r.stop(); return done; } };
}

const BOX = 'What the customer said';
function talk(changed = []) {
  const listening = s.status === 'listening', left = s.fields.filter(f => f.state !== 'green' || f.heard != null).length, ready = !left && s.bureau;
  const box = h('input', { placeholder: 'Type what the customer said', 'aria-label': BOX, onkeydown: e => e.key === 'Enter' && hear() });
  const hear = go(async () => { const t = box.value.trim(); if (t) said(await api(url('/said'), { text: t })); });
  const typing = document.activeElement?.getAttribute('aria-label') === BOX;
  const unsure = s.fields.some(f => f.state === 'amber' && f.heard == null);
  const left_ = h('section', { className: 'stack stay' }, h('h1', {}, s.loan),
    !listening && h('p', { className: 'soft' }, 'Saarathi is not listening. Click each line to fill it in.'),
    listening && s.next.text && h('div', {}, h('p', { className: 'soft small' }, 'Ask next'), h('p', { style: 'font-size:22px' }, s.next.text), h('button', { onclick: () => speak(s.next.say, setup.speech_tags[s.language]) }, `Read it ${inLang()}`)),
    listening && heard && h('p', { className: 'note small', role: 'status' }, heard),
    listening && h('div', { className: 'bar', style: 'flex-wrap:nowrap' }, box, h('button', { onclick: hear }, 'Add')),
    listening && h('div', { className: 'bar' }, setup.speech && h('button', { className: 'quiet', onclick: go(listen) }, mic ? '● Listening. Click to stop' : 'Listen'), !mic && s.next.key && h('button', { className: 'quiet', onclick: go(play) }, playing ? 'Stop' : `Play a practice conversation in ${setup.languages[s.language]}`)),
    papers(), meter(s.eligibility));
  const right = h('section', { className: 'stack' }, h('div', { className: 'list' }, s.fields.map(f => editing === f.key ? editor(f) : line(f, changed.includes(f.key))), bureau()),
    h('div', { className: 'bar', style: 'justify-content:space-between' }, h('span', { className: 'soft small' }, 'Click a line to change it.'), unsure ? h('button', { className: 'main', onclick: go(confirmAll) }, 'Confirm what I have checked')
      : h('button', { className: 'main', disabled: !ready, onclick: go(async () => { const r = await api(url('/send'), {}); toast(`Sent. Case ${r.case_id}. Now check the customer's identity.`); await caseScreen(r.case_id); }) }, ready ? 'Send to credit manager' : left ? `${left} still to fill in` : 'Add the credit score')));
  draw(h('div', { className: 'half' }, left_, right));
  if (editing) $('[data-edit]')?.focus(); else if (typing) box.focus();
}
function papers() {
  const E = s.evidence, file = h('input', { type: 'file', accept: '.pdf,.csv,.json,.xlsx,.docx,.txt', hidden: true, onchange: go(async () => { const f = new FormData(); f.append('paper', file.files[0]); got(await api(url('/paper'), f)); }) });
  const got = r => { s = r.session; toast(r.filled.length ? `Filled from the paper: ${r.filled.join(', ')}. Check each one.` : 'Read. It is compared with the form.'); talk(); };
  return h('details', { open: E.files.length > 0 }, h('summary', { style: 'cursor:pointer' }, `Customer's papers${E.files.length ? ` (${E.files.length})` : ''}`), h('div', { className: 'stack', style: 'margin-top:10px' }, found(E), h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: () => file.click() }, 'Read a file'), file, h('button', { onclick: go(async () => got(await api(url('/practice-paper'), {}))) }, 'Practice paper'), h('button', { onclick: go(async () => got(await api(url('/practice-paper?good=false'), {}))) }, 'One that differs')), h('p', { className: 'soft small' }, 'Bank statement, salary slip or credit report. The file is read here and not kept.')));
}
function line(f, fresh) {
  const [m, c, t] = MARK[f.heard != null ? 'red' : f.state];
  return h('button', { className: 'row' + (fresh ? ' fresh' : ''), onclick: () => { editing = f.key; talk(); } }, h('span', {}, f.label, f.heard != null && h('span', { className: 'bad small' }, h('br'), `Now heard: ${show(f, f.heard)}`)),
    h('span', { className: 'v' }, show(f), ' ', h('span', { className: c, title: t, role: 'img', 'aria-label': t }, m)));
}
function editor(f) {
  const start = f.heard ?? f.value ?? '';
  const i = f.kind === 'choice' ? h('select', { 'data-edit': '', 'aria-label': f.label }, h('option', { value: '' }, 'Choose'), f.options.map(v => h('option', { selected: v === start }, v))) : h('input', { 'data-edit': '', value: start, inputMode: f.kind === 'text' ? 'text' : 'decimal', 'aria-label': f.label });
  const save = go(async () => { s = await api(url('/field'), { key: f.key, value: i.value }); editing = null; talk([f.key]); });
  i.onkeydown = e => { if (e.key === 'Enter') save(); if (e.key === 'Escape') { editing = null; talk(); } };
  return h('div', { className: 'row', style: 'display:block' }, h('label', { className: 'soft small' }, f.label), i, h('div', { className: 'bar' }, h('button', { onclick: save }, h('strong', {}, 'Confirm')), h('button', { onclick: () => { editing = null; talk(); } }, 'Cancel')));
}
function bureau() {
  if (s.bureau && editing !== 'bureau') return h('button', { className: 'row', onclick: () => { editing = 'bureau'; talk(); } }, h('span', {}, 'Credit score', h('br'), h('span', { className: 'soft small' }, 'Practice score')), h('span', { className: 'v' }, String(s.bureau.score), ' ', h('span', { className: 'ok', role: 'img', 'aria-label': 'Confirmed' }, '●')));
  if (editing !== 'bureau') return h('button', { className: 'row', onclick: () => { editing = 'bureau'; talk(); } }, 'Credit score', h('span', { className: 'soft', role: 'img', 'aria-label': 'Not added yet' }, '○'));
  const i = h('input', { 'data-edit': '', value: s.bureau?.score ?? 742, inputMode: 'numeric', 'aria-label': 'Practice credit score' });
  return h('div', { className: 'row', style: 'display:block' }, h('label', { className: 'soft small' }, 'Practice credit score. A real version would ask the credit bureau.'), i, h('div', { className: 'bar' }, h('button', { onclick: go(async () => { s = await api(url('/bureau'), { score: parseInt(i.value) || 0 }); editing = null; talk(); }) }, h('strong', {}, 'Use this score')), h('button', { onclick: () => { editing = null; talk(); } }, 'Cancel')));
}
async function confirmAll() {
  for (const f of s.fields.filter(f => f.state === 'amber' && f.heard == null)) s = await api(url('/field'), { key: f.key, value: f.value });
  talk();
}
function said(r) { s = r.session; heard = r.understood.length ? `Understood: ${r.understood.join('; ')}` : 'That was heard, but it had nothing for the form.'; if (r.note) toast(r.note); talk(r.changed); }
async function play() {
  if (playing) { playing = false; return talk(); }
  playing = true; const id = s.id;
  for (const t of await api(url('/practice'))) {
    const r = await api(url('/said'), { text: t }).catch(e => { playing = false; throw e; });
    if (!playing || s?.id !== id) return;
    said(r); await new Promise(ok => setTimeout(ok, 1500));
    if (!playing || s?.id !== id) return;
  }
  playing = false; talk();
}
async function listen() {
  if (mic) { const m = mic; mic = null; m.stop(); return talk(); }
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { throw new Error('The microphone is not available. Allow it in the browser.'); }
  const ctx = new AudioContext(), an = ctx.createAnalyser(), buf = new Float32Array(an.fftSize); ctx.createMediaStreamSource(stream).connect(an);
  let r, spoke = 0, quiet = 0, queue = Promise.resolve();
  const begin = () => { const parts = [], n = r = new MediaRecorder(stream); spoke = quiet = 0; n.ondataavailable = e => parts.push(e.data);
    n.onstop = () => { if (n.keep) { const f = new FormData(); f.append('audio', new Blob(parts, { type: n.mimeType }), 'speech'); const u = url('/audio'); queue = queue.then(go(async () => said(await api(u, f)))); } }; n.start(); };
  begin();
  const t = setInterval(() => { an.getFloatTimeDomainData(buf); const loud = Math.sqrt(buf.reduce((a, x) => a + x * x, 0) / buf.length) > .012; if (loud) { spoke += 100; quiet = 0; } else quiet += 100; if (spoke > 300 && quiet > 900) { r.keep = true; r.stop(); begin(); } }, 100);
  mic = { stop() { clearInterval(t); r.keep = spoke > 300; r.stop(); stream.getTracks().forEach(x => x.stop()); ctx.close(); } };
  talk();
}
async function caseScreen(id) {
  const c = await api('/cases/' + id), T = c.terms;
  const mine = c.checks.find(k => k.turn === 'officer');
  draw(h('div', { className: 'narrow' }, h('button', { onclick: go(home) }, '‹ Back'), h('h1', {}, c.name), h('p', { className: 'soft small', style: 'margin:4px 0 20px' }, `${c.session.loan}, ${id}`),
    mine && h('div', { className: 'stack', style: 'margin-bottom:24px' }, h('p', { className: mine.key === 'file' ? 'warn' : '' }, mine.key === 'file' ? `The CPC team sent the file back: ${mine.reason}` : "The customer's identity must be checked before anyone can approve this loan."), h('div', {}, h('button', { className: c.stage === 'terms' ? 'quiet' : 'main', onclick: () => location.href = `/checks#${id}/${mine.key}` }, mine.key === 'file' ? 'See what to fix' : "Check the customer's identity"))),
    ...(c.stage === 'terms' && T ? [h('h2', {}, 'Explain this to the customer'), h('p', { style: 'font-size:20px;line-height:1.6' }, T.en),
      h('div', { className: 'bar gap' }, h('button', { className: 'quiet', onclick: () => speak(T[T.language], setup.speech_tags[T.language]) }, `Read it aloud${T.language === 'en' ? '' : ` in ${setup.languages[T.language]}`}`), h('button', { className: 'main', onclick: go(async () => { await api(`/cases/${id}/heard`, {}); toast('Saved. The CPC team can now check the papers.'); await home(); }) }, 'The customer heard and understood'))]
      : [h('p', {}, { credit: c.checks_left.length ? `Before it can be approved, these must be cleared: ${c.checks_left.join(', ')}.` : 'The credit manager is looking at this case.', building: `${c.parts.filter(p => p.paid).length} of ${c.parts.length} payments have been released. The next one needs ${c.parts.find(p => !p.paid)?.work_needed}% of the work done.`, senior: 'This case is outside policy, so the senior credit head is looking at it.', final: 'The CPC team is checking the papers.', released: `The money has been released. Reference ${c.release_ref}.`, rejected: `Not approved. ${c.reason || ''}` }[c.stage])])));
}
speechSynthesis.getVoices();
await go(async () => {
  if (location.hash.length > 1) try { s = await api('/sessions/' + encodeURIComponent(location.hash.slice(1))); if (!s.case_id) return s.status === 'new' ? ask() : talk(); } catch {}
  await home();
})();

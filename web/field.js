import { ours, connected, $, h, api, toast, BESIDE, chosenOne, go, show, meter, speak, header, MARK, money, story, numbers, road, sec, words, record, pickLanguage, visitNote } from '/web/saarathi.js';
import { documents, documentPart, policyMatch, matchTitle } from '/web/documents.js';
const user = await header(['officer']);
const setup = await api('/setup'), app = $('#app');
let s = null, heard = '', editing = null, playing = false, mic = null;
const url = p => `/sessions/${s.id}${p}`;
const draw = (...kids) => { $('#topbar').hidden = true; app.replaceChildren(...kids.flat().filter(Boolean)); scrollTo(0, 0); };
// Where the officer is in filling one form: always four steps, always in this order.
const way = at => road(['Language', 'Consent', 'Talk and check', 'Send'].map((label, i) => ({ label, who: ['', 'The customer says yes', 'Confirm every line', 'To the credit manager'][i], state: i < at ? 'done' : i === at ? 'now' : 'later' })));
const guide = (at, ...say) => h('section', { className: 'story' }, way(at), h('div', { className: 'say' }, say));

async function home() {
  s = null; heard = ''; editing = null; history.replaceState(null, '', '/field');
  const mine = (await api('/cases')).filter(c => c.officer === user.id), given = await api('/brought');
  const STAGE = { credit: 'With credit manager', senior: 'With senior head', terms: 'Read the terms', final: 'Final check', building: 'Paid in stages', released: 'Money released', rejected: 'Not approved' };
  const turn = c => c.stage === 'terms' || c.waiting_for.includes('officer'), todo = mine.filter(turn), rest_ = mine.filter(c => !turn(c));
  const row = c => h('button', { className: 'row', onclick: go(() => caseScreen(c.case_id)) }, h('span', {}, c.name, h('br'), h('span', { className: 'soft small' }, `${c.loan}, ${money(c.amount)}`)), h('span', { className: 'small ' + (turn(c) ? 'warn' : c.stage === 'released' ? 'ok' : c.stage === 'rejected' ? 'bad' : 'soft') }, c.waiting_for.includes('officer') ? c.stage === 'credit' ? 'Check the identity' : 'Fix the file' : c.checks_left ? 'Being checked' : STAGE[c.stage]));
  const [first, ...rest] = [...Map.groupBy(setup.loans, l => l.group)].map(([g, ls]) => h('div', {}, h('p', { className: 'group' }, g), h('div', { className: 'list' }, ls.map(l => h('button', { className: 'row', onclick: () => language(l) }, l.label, h('span', { className: 'soft' }, '›'))))));
  draw(h('div', { className: 'half' }, h('section', {}, h('h1', { style: 'margin-bottom:6px' }, 'Start a new loan'), h('p', { className: 'soft', style: 'margin-bottom:22px' }, 'What does the customer want to buy or do?'), first, rest),
    h('section', {}, h('h1', { style: 'margin-bottom:6px' }, 'Loans you sent'), h('p', { className: 'soft', style: 'margin-bottom:22px' }, todo.length ? `${todo.length} ${todo.length === 1 ? 'needs' : 'need'} you now.` : 'Nothing needs you now.'),
      given.length > 0 && [h('p', { className: 'group' }, 'Customers given to you', h('span', {}, String(given.length))), h('div', { className: 'list', style: 'margin-bottom:22px' }, given.map(g => h('button', { className: 'row', onclick: go(async () => { s = await api('/sessions/' + g.id); keep(); ask(); }) }, h('span', {}, g.name, h('br'), h('span', { className: 'soft small' }, [g.loan, g.number].filter(Boolean).join(', '))), h('span', { className: 'small warn' }, 'Not started'))))],
      todo.length > 0 && [h('p', { className: 'group' }, 'Your turn', h('span', {}, String(todo.length))), h('div', { className: 'list' }, todo.map(row))], rest_.length > 0 && [h('p', { className: 'group' }, 'With someone else, or finished', h('span', {}, String(rest_.length))), h('div', { className: 'list' }, rest_.map(row))], !mine.length && h('p', { className: 'note soft' }, 'When you send a loan, it appears here. You can follow it until the money is paid.'))));
  $('#topbar').hidden = false;
}
function language(loan) {
  draw(h('div', { className: 'narrow' }, h('button', { style: 'padding-left:0', onclick: go(home) }, '‹ All loans'), h('h1', { style: 'margin-bottom:20px' }, loan.label), guide(0, h('p', { className: 'big' }, 'Which language does the customer speak?'), h('p', { className: 'then' }, 'The questions are read aloud in this language. Your screen stays in English.')),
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
  const paint = () => draw(h('div', { className: 'narrow' }, h('h1', { style: 'margin-bottom:20px' }, 'Ask the customer first'), guide(1, h('p', { className: 'soft small' }, 'Say this to the customer'), h('p', { className: 'big' }, setup.consent.en)),
    h('button', { onclick: () => speak(say, tag) }, `Read it ${inLang()}`),
    h('div', { className: 'bar', style: 'margin-top:20px' },
      rec ? [h('p', { className: 'warn', style: 'width:100%' }, '● Recording the answer, 15 seconds at most'), h('button', { className: 'main', onclick: async () => answer(true, 'voice', await rec.stop()) }, 'Customer said yes'), h('button', { className: 'quiet', onclick: async () => { await rec.stop(); answer(false, 'voice'); } }, 'Customer said no')]
        : [h('button', { className: 'main', onclick: go(async () => { rec = await record(15000); paint(); }) }, 'Record the answer'), h('button', { className: 'quiet', onclick: () => answer(true, ours ? 'signed' : 'practice') }, ours ? 'They signed the consent form' : 'Practise without a customer'), h('button', { onclick: () => answer(false, ours ? 'signed' : 'practice') }, 'Customer said no')])));
  paint();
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
    listening && s.next.text && h('div', {}, h('p', { className: 'soft small' }, 'Ask the customer'), h('p', { style: 'font-size:19px;line-height:1.35;letter-spacing:-.012em;font-weight:600;margin-top:4px' }, s.next.text), h('div', { className: 'bar' }, h('button', { style: 'padding-left:0', onclick: () => speak(s.next.say, setup.speech_tags[s.language]) }, 'Read it aloud in'), pickLanguage(s.language, go(async v => { s = await api(url('/language'), { language: v }); talk(); }), 'Read aloud in'), s.mixes.length > 1 && h('span', { className: 'soft small' }, `The customer speaks ${s.mixes.join(' and ')}.`))),
    listening && heard && h('p', { className: 'note small', role: 'status' }, heard),
    listening && h('div', { className: 'bar', style: 'flex-wrap:nowrap' }, box, h('button', { onclick: hear }, 'Add')),
    listening && h('div', { className: 'bar' }, setup.speech && h('button', { className: 'quiet', onclick: go(listen) }, mic ? '● Listening. Click to stop' : 'Listen'), !mic && s.next.key && h('button', { className: 'quiet', onclick: go(play) }, playing ? 'Stop' : `Play a practice conversation in ${setup.languages[s.language]}`)),
    ...(BESIDE ? [] : [papers(), meter(s.eligibility)]));
  const right = h('section', { className: 'stack' }, connected.includes('find_customer') && finder(), h('div', { className: 'list' }, s.fields.map(f => editing === f.key ? editor(f) : line(f, changed.includes(f.key))), bureau()),
    h('div', { className: 'bar', style: 'justify-content:space-between' }, h('span', { className: 'soft small', style: 'max-width:200px' }, unsure ? 'Orange lines need your check. Click a line to change it.' : 'Click a line to change it.'), unsure ? h('button', { className: 'main', onclick: go(confirmAll) }, 'Confirm what I have checked')
      : h('button', { className: 'main', disabled: !ready, onclick: go(async () => { const r = await api(url('/send'), {}); toast(`Sent. Case ${r.case_id}. Now check the customer's identity.`); await caseScreen(r.case_id); }) }, ready ? 'Send to credit manager' : left ? `${left} still to fill in` : 'Add the credit score')));
  if (BESIDE && s.fields.some(f => f.value != null)) right.append(beside(s.id, unsure ? 'Confirm the orange lines first. Only confirmed values are typed into the other page.' : 'The guide shows each box on the other page and fills it for you.'));
  if (BESIDE) right.append(papers(), meter(s.eligibility));  // one column: the form comes before the documents
  const at = scrollY, first = app.dataset.on !== s.id; app.dataset.on = s.id;
  draw(h('div', { style: 'margin-bottom:22px' }, way(ready && !unsure ? 3 : 2)), h('div', { className: 'half' }, left_, right)); if (!first) scrollTo(0, at);
  if (editing) $('[data-edit]')?.focus(); else if (typing) box.focus();
}
function papers() {
  const n = s.evidence.documents.length, had = new Set(s.fields.filter(f => f.value != null).map(f => f.key));
  const show = r => { s = r.session || r; talk(s.fields.filter(f => f.value != null && !had.has(f.key)).map(f => f.key)); };
  return h('div', { className: 'stack' }, sec("Customer's documents", n ? String(n) : 'Fills the form for you', true, documents(s.evidence, user, { base: url('/paper'), set: url('/practice-set'), done: show })),
    n > 0 && sec('Documents against policy', matchTitle(s.match), s.match.bad > 0, policyMatch(s.match)));
}
// In the sidebar of another application: carry on with this customer on the page beside it.
const beside = (id, say) => h('div', { className: 'note' }, h('p', {}, h('strong', {}, 'Put these details into the page beside')), h('p', { className: 'soft small', style: 'margin:3px 0 10px' }, say), h('button', { className: 'quiet', onclick: () => { chosenOne(id); location.href = '/panel'; } }, 'Use them on the page'));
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
// The company's own backend: what it knows about a customer number.
function finder() {
  const i = h('input', { placeholder: 'Customer number', 'aria-label': 'Customer number', maxLength: 40, onkeydown: e => e.key === 'Enter' && find() });
  const find = go(async () => { const n = i.value.trim(); if (!n) return; const r = await api(url('/find'), { number: n }); s = r.session; toast(r.added ? `${r.added} line${r.added > 1 ? 's' : ''} filled in from your records. Check them with the customer.` : 'Your records have nothing new for this form.'); talk(); });
  return h('div', { className: 'bar', style: 'flex-wrap:nowrap' }, i, h('button', { className: 'quiet', style: 'white-space:nowrap', onclick: find }, 'Find in our records'));
}
function bureau() {
  if (s.bureau && editing !== 'bureau') return h('button', { className: 'row', onclick: () => { editing = 'bureau'; talk(); } }, h('span', {}, 'Credit score', h('br'), h('span', { className: 'soft small' }, s.bureau.practice === false ? 'From your credit bureau connection' : ours ? 'Typed from the credit report' : 'Practice score')), h('span', { className: 'v' }, String(s.bureau.score), ' ', h('span', { className: 'ok', role: 'img', 'aria-label': 'Confirmed' }, '●')));
  if (editing !== 'bureau') return h('button', { className: 'row', onclick: () => { editing = 'bureau'; talk(); } }, 'Credit score', h('span', { className: 'soft', role: 'img', 'aria-label': 'Not added yet' }, '○'));
  const i = h('input', { 'data-edit': '', value: s.bureau?.score ?? (ours ? '' : 742), inputMode: 'numeric', 'aria-label': 'Credit score' });
  return h('div', { className: 'row', style: 'display:block' }, h('label', { className: 'soft small' }, connected.includes('credit_score') ? 'Credit score' : ours ? 'Type the credit score from the credit report.' : 'Practice credit score. Connect your backend to ask the credit bureau.'), i, h('div', { className: 'bar' }, h('button', { onclick: go(async () => { s = await api(url('/bureau'), { score: parseInt(i.value) || 0 }); editing = null; talk(); }) }, h('strong', {}, 'Use this score')), connected.includes('credit_score') && h('button', { className: 'main', onclick: go(async e => { e.target.disabled = true; try { s = await api(url('/bureau/fetch'), {}); } catch (x) { e.target.disabled = false; throw x; } editing = null; talk(); }) }, 'Get it from the bureau'), h('button', { onclick: () => { editing = null; talk(); } }, 'Cancel')));
}
async function confirmAll() {
  for (const f of s.fields.filter(f => f.state === 'amber' && f.heard == null)) s = await api(url('/field'), { key: f.key, value: f.value });
  talk();
}
function said(r) { if (r.session.language !== s.language) toast(`The customer now speaks ${setup.languages[r.session.language]}, so the questions are read in it too.`); s = r.session; heard = r.understood.length ? `Understood: ${r.understood.join('; ')}` : 'That was heard, but it had nothing for the form.'; if (r.note) toast(r.note); talk(r.changed); }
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
  history.replaceState(null, '', '#' + id);
  const c = await api('/cases/' + id), T = c.terms;
  const mine = c.checks.find(k => k.turn === 'officer'); let lang = T?.language;
  draw(h('div', { style: 'max-width:820px' }, h('button', { style: 'padding-left:0', onclick: go(home) }, '‹ All loans'), h('h1', {}, c.name), h('p', { className: 'soft', style: 'margin:4px 0 20px' }, `${c.session.loan} of ${money(c.asked.amount)}`), story(c.story, id),
    mine && h('div', { className: 'stack', style: 'margin-bottom:24px' }, h('p', { className: mine.key === 'file' ? 'warn' : '' }, mine.key === 'file' ? `The CPC team sent the file back: ${mine.reason}` : "The customer's identity must be checked before anyone can approve this loan."), h('div', {}, h('button', { className: c.stage === 'terms' ? 'quiet' : 'main', onclick: () => location.href = `/checks#${id}/${mine.key}` }, mine.key === 'file' ? 'See what to fix' : "Check the customer's identity"))),
    ...(c.stage === 'terms' && T ? [h('h2', {}, 'Explain this to the customer'), h('p', { style: 'font-size:17px;line-height:1.6' }, T.en),
      h('div', { className: 'bar gap' }, h('button', { className: 'quiet', onclick: () => speak(T[lang], setup.speech_tags[lang]) }, 'Read it aloud in'), pickLanguage(lang, v => lang = v, 'Read aloud in'), h('button', { className: 'main', onclick: go(async () => { await api(`/cases/${id}/heard`, { language: lang }); toast('Saved. The CPC team can now check the papers.'); await home(); }) }, 'The customer heard and understood'))]
      : [])), h('div', { style: 'max-width:820px;margin-top:32px' }, c.numbers.length > 0 && [h('h2', {}, c.sanction ? 'The approved loan in numbers' : 'This loan in numbers'), numbers(c.numbers), h('p', { className: 'soft small', style: 'margin:10px 4px 0' }, 'The black mark is the limit from the circulars.')], c.stage !== 'rejected' && c.sanction && h('p', { className: 'gap' }, h('a', { href: '/letter#' + id }, 'See the sanction letter'))));
  if (BESIDE) app.append(h('div', { style: 'margin-top:20px' }, beside(id, 'The guide shows each box on the other page and fills it for you.')));
  app.append(h('div', { style: 'max-width:820px;margin-top:32px' }, documentPart(c, user, () => go(caseScreen)(id))));
  const note = visitNote(c, ['credit', 'senior'].includes(c.stage), fn => go(async () => { await fn(); await caseScreen(id); toast('Saved.'); })); if (note) app.append(h('div', { style: 'max-width:820px;margin-top:32px' }, note));
  words(app);
}
speechSynthesis.getVoices();
await go(async () => {
  if (location.hash.startsWith('#CASE-')) return caseScreen(location.hash.slice(1));
  if (location.hash.length > 1) try { s = await api('/sessions/' + encodeURIComponent(location.hash.slice(1))); if (!s.case_id) return s.status === 'new' ? ask() : talk(); } catch {}
  await home();
})();

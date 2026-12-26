export const $ = (s, r = document) => r.querySelector(s);
// The company's own data is in use (SAARATHI_MODE=company), and what its backend can do.
export let ours = false, connected = [];
const MADE_UP = /^(Practi[cs]e|Play a practice|Continue as)\b/;
export function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== 'list') e[k] = v;
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  e.append(...kids.flat(2).filter(k => k != null && k !== false));
  if (ours && tag === 'button' && MADE_UP.test(e.textContent)) e.hidden = true;  // with the company's own data there is nothing made up to click
  return e;
}
export async function api(path, body, method) {
  const form = body instanceof FormData;
  let r;
  try {
    r = await fetch('/api' + path, { method: method || (body !== undefined ? 'POST' : 'GET'), body: body === undefined ? undefined : form ? body : JSON.stringify(body), headers: form || body === undefined ? {} : { 'Content-Type': 'application/json' } });
  } catch { throw new Error('Saarathi is not answering. Check that it is still running, then try again.'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(typeof j.detail === 'string' ? j.detail : 'That could not be saved. Check what you entered.'), { status: r.status });
  if (body !== undefined && !/^\/(login|plugin|questions|ai|ready|brain\/ask)/.test(path)) dispatchEvent(new Event('recorded'));
  return j;
}
let timer;
export function toast(text) {
  let t = $('#toast');
  if (!t) document.body.append(t = h('div', { id: 'toast', role: 'status' }));
  t.textContent = text; t.hidden = false;
  clearTimeout(timer); timer = setTimeout(() => t.hidden = true, 6000);
}
export const go = fn => async (...a) => { try { await fn(...a); } catch (e) { if (e.status === 401) location.href = '/'; else toast(e.message); } };
export const money = v => v == null ? '' : '₹' + Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 });
export const show = (f, v = f.value) => v == null ? '' : f.kind === 'money' ? money(v) : String(v);
export const MARK = { green: ['●', 'ok', 'Confirmed'], amber: ['●', 'warn', 'Check'], grey: ['○', 'soft', 'Not asked yet'], red: ['▲', 'bad', 'Different'] };
export function meter(e) {
  const T = { pass: ['●', 'ok', 'Inside policy'], incomplete: ['○', 'soft', 'More details needed'], approval: ['▲', 'warn', 'Outside policy: needs senior approval'], blocked: ['▲', 'bad', 'Below the minimum rules'], uncovered: ['▲', 'warn', 'No circular covers this: needs senior approval'] }[e.status];
  return h('div', { className: 'note' }, h('p', { className: T[1] }, h('strong', {}, `${T[0]} ${T[2]}`)),
    e.issues.map(i => h('div', { style: 'margin-top:8px' }, h('p', {}, `${i.what}: ${i.actual}${i.unit} (limit ${i.limit}${i.unit})`),
      i.rule && h('p', { className: 'soft small' }, `${i.rule} ${i.circular}`), i.fix && h('p', { className: 'small' }, i.fix))),
    e.hard.map(x => h('p', { className: 'small', style: 'margin-top:6px' }, 'Not met: ' + x)),
    e.look.map(x => h('p', { className: 'small', style: 'margin-top:6px' }, 'The manager will look at: ' + x)),
    e.not_covered?.length > 0 && h('p', { className: 'warn small', style: 'margin-top:8px' }, 'No circular was found for: ' + e.not_covered.join(', ') + '. This is not a pass. Two people must sign.'),
    e.subsidy && h('p', { className: 'small', style: 'margin-top:8px' }, e.subsidy),
    e.policy_source === 'fallback' && h('p', { className: 'bad small', style: 'margin-top:8px' }, 'The policy service is not answering. Backup limits are in use.'));
}
export const PEOPLE = { officer: 'field officer', legal: 'legal officer', technical: 'technical officer', cpc: 'CPC team', senior: 'senior credit head' };
export const checkState = k => k.key === 'file' && k.state === 'waiting' ? ['Sent back to the field officer', 'warn'] : !k.before_approval && !k.open && k.state === 'todo' ? ['After approval', 'soft'] : ({ todo: ['Not started', 'warn'], checked: ['Not decided', 'warn'], waiting: ['Waiting for more', 'warn'], first: ['Needs the senior head', 'warn'], cleared: ['● Cleared', 'ok'], rejected: ['▲ Not acceptable', 'bad'] }[k.state]);
export function checkDetails(k, who) {
  if (!k.data) return h('p', { className: 'note soft' }, k.open ? `Waiting for the ${PEOPLE[k.role]}.` : k.before_approval ? 'This was not done.' : 'This is done after the loan is approved.');
  return h('div', { className: 'stack' }, k.action && h('div', { className: 'note' }, h('p', { className: checkState(k)[1] }, h('strong', {}, checkState(k)[0])), h('p', {}, `${k.action}. ${who(k.decided_by)}${k.second ? ` and ${who(k.second)}` : ''}.`), k.accepted && h('p', {}, `Accepted value: ${money(k.accepted)}`), k.reason && h('p', { className: 'soft' }, k.reason)), meter(k.result),
    h('div', { className: 'list' }, k.fields.filter(f => k.data[f.key] !== '').map(f => h('div', { className: 'row' }, f.label, h('span', { className: 'v' }, f.kind === 'money' ? money(k.data[f.key]) : String(k.data[f.key]))))));
}
export function why(w) {
  const rule = r => h('div', { className: 'row', style: 'display:block' },
    r.path.length > 0 && h('p', {}, r.path.flatMap((p, i) => [i > 0 && h('span', { className: 'soft' }, ' → '), h('a', { href: '/map#' + p.id }, p.label)])),
    r.checks.map(c => h('p', { className: 'small ' + (c.ok ? 'ok' : 'warn') }, `${c.ok ? '●' : '▲'} This loan: ${c.actual}`)),
    h('p', { className: 'soft small' }, `${r.text} ${r.circular}`), r.replaced_by && h('p', { className: 'small' }, `Replaced by ${r.replaced_by}.`));
  const more = (title, note, rows, counted) => rows.length > 0 && h('details', { style: 'margin-top:14px' }, h('summary', { style: 'cursor:pointer' }, `${title} (${rows.length})`), h('p', { className: 'soft small', style: 'margin:6px 0 10px' }, note),
    h('div', { className: 'list' }, rows.map(r => { const e = rule(r); if (counted && r.counted) e.append(h('p', { className: 'small warn' }, 'Its limit still counts in the policy check above.')); return e; })));
  return h('div', { className: 'gap' }, h('h2', {}, 'Why these rules apply'), w.apply.length ? h('div', { className: 'list' }, w.apply.map(rule)) : h('p', { className: 'note soft' }, 'No sorted rule applies to this loan.'),
    more('May apply', 'These depend on a detail that is not known.', w.unsure, true), more('Not for this loan', 'These are about something else, or were replaced.', w.other, true),
    more('Not sorted yet', 'Saarathi could not tell what these rules are about. Read them yourself.', w.unsorted, true));
}
const SCRIPT = [[/[஀-௿]/, 'ta-IN'], [/[ఀ-౿]/, 'te-IN'], [/[ऀ-ॿ]/, 'hi-IN']];
export function speak(text, tag) {
  const find = t => { const vs = speechSynthesis.getVoices().filter(v => v.localService && v.lang.replace('_', '-').toLowerCase().startsWith(t.slice(0, 2))); return vs.find(v => v.lang.replace('_', '-') === t) || vs[0]; };
  if (!find(tag)) return toast('This computer has no voice for this language yet. On a Mac, add one in System Settings under Accessibility, Spoken Content. Until then, say it to the customer in your own words.');
  const runs = [];
  for (const part of text.split(/(?<=[.?!।])\s+/)) {  // a sentence with no letters of its own keeps the voice before it
    const t = SCRIPT.find(([rx]) => rx.test(part))?.[1] || (/[a-z]{3}/i.test(part) ? 'en-IN' : runs.at(-1)?.[0] || tag);
    if (runs.at(-1)?.[0] === t) runs.at(-1)[1] += ' ' + part; else runs.push([t, part]);
  }
  speechSynthesis.cancel();
  for (const [t, words] of runs) { const u = new SpeechSynthesisUtterance(words), v = find(t) || find(tag); u.voice = v; u.lang = v.lang; u.rate = .95; speechSynthesis.speak(u); }
}
export async function record(max) {
  let stream;
  try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch { throw new Error('The microphone is not available. Allow it in the browser, or type instead.'); }
  const r = new MediaRecorder(stream), parts = []; r.ondataavailable = e => parts.push(e.data); r.start();
  const done = new Promise(ok => r.onstop = () => { stream.getTracks().forEach(t => t.stop()); ok(new Blob(parts, { type: r.mimeType })); });
  if (max) setTimeout(() => r.state === 'recording' && r.stop(), max);
  return { done, stop: () => { if (r.state === 'recording') r.stop(); return done; } };
}
export const pickLanguage = (now, onpick, label = 'Language') => h('select', { 'aria-label': label, style: 'width:auto;min-height:40px;padding-top:6px;padding-bottom:6px', onchange: e => onpick(e.target.value) }, Object.entries(LANG).map(([k, t]) => h('option', { value: k, selected: k === now }, t)));
// A speak button for staff: click, talk, click again. `use` gets the recording and the language.
export function talkButton(label, use) {
  if (!speech) return null;
  let rec = null; const b = h('button', { type: 'button', className: 'quiet' }, label), lang = pickLanguage(localStorage.speakIn || 'en', v => localStorage.speakIn = v, 'I will speak in');
  b.onclick = go(async () => {
    if (rec) { const m = rec; rec = null; b.disabled = true; b.textContent = 'Writing it down'; try { await use(await m.stop(), lang.value); } finally { b.disabled = false; b.textContent = label; } return; }
    rec = await record(120000); b.textContent = '● Listening. Click when done'; rec.done.then(() => rec && b.click());
  });
  return h('span', { className: 'bar', style: 'gap:8px' }, b, lang);
}
const KIND = { '/field': 'case', '/desk': 'case', '/checks': 'case', '/look': 'case', '/accounts': 'account', '/projects': 'project', '/dealers': 'dealer', '/requests': 'request' };
const TRY = { case: ['Why is it waiting?', 'What happens next?', 'Is it inside policy?', 'How much can we lend?'], account: ['Is anything overdue?', 'How much is left to pay?', 'What happens next?'], project: ['Why is it waiting?', 'What happens next?'], dealer: ['Why is it waiting?', 'What happens next?'], request: ['Why is it waiting?', 'What happens next?'] };
function asker(id) {
  const kind = KIND[location.pathname]; if (!kind) return null;
  const q = h('input', { placeholder: 'Ask about this, in your own words', 'aria-label': 'Ask about this', maxLength: 300 }), out = h('div', { 'aria-live': 'polite' });
  const ask = async text => { const r = await api('/questions', { kind, id, question: text });
    out.replaceChildren(h('div', { className: 'answer' }, h('p', {}, r.answer), h('div', { className: 'bar' }, r.known ? h('span', { className: 'soft small' }, `From: ${r.source}`) : h('a', { href: '/ask', className: 'small' }, 'Ask about policy'), h('button', { className: 'small', onclick: () => speak(r.answer, 'en-IN') }, 'Read it aloud')))); };
  const chips = h('div', { className: 'bar chips' }, TRY[kind].map(t => h('button', { type: 'button', className: 'pill', onclick: go(async () => { q.value = t; await ask(t); }) }, t)));
  return h('form', { className: 'ask no-print', onsubmit: e => { e.preventDefault(); if (q.value.trim()) go(() => ask(q.value))(); } }, h('div', { className: 'bar', style: 'flex-wrap:nowrap' }, q, h('button', { className: 'quiet' }, 'Ask')), h('div', { className: 'bar' }, chips, talkButton('Ask by speaking', async (clip, language) => { const f = new FormData(); f.append('audio', clip, 'question'); f.append('language', language); const r = await api('/questions/spoken', f); if (!r.text) return toast('Nothing was heard. Try again.'); q.value = r.language === 'en' ? r.text : `Asked in ${LANG[r.language]}`; await ask(r.text); })), out);
}
// The visit note, for the officer who went and for the credit manager.
export function visitNote(c, may, act) {
  const N = c.visit_note; if (!N && !may) return null;
  const bad = N ? [...N.rows.filter(r => !r.ok), ...N.flags.filter(f => !f.good)].length : 0, who = id => crew.find(u => u.id === id)?.name ?? id;
  const t = h('textarea', { placeholder: 'What did you see and hear? Speak or type.', 'aria-label': 'Visit note', value: N?.text || '' });
  const spoken = talkButton('Speak the note', async (clip, language) => { const f = new FormData(); f.append('audio', clip, 'note'); f.append('language', language); const r = await api(`/cases/${c.case_id}/spoken-note`, f);
    if (!r.text) return toast(r.language === 'en' ? 'Nothing was heard. Try again.' : `That was heard in ${LANG[r.language]}, but no figures or signs were found. Type the note in English.`);
    t.value = [t.value.trim(), r.text].filter(Boolean).join(' '); toast(r.language === 'en' ? 'Written down. Read it before you save.' : `Heard in ${LANG[r.language]}. Only the figures and signs were kept, in English. Add anything that is missing.`); });
  return sec('Visit note', !N ? 'Not added' : bad ? [`▲ ${bad} to look at`, 'warn'] : ['● Agrees with the form', 'ok'], bad && c.stage === 'credit', h('div', { className: 'stack' }, N && h('div', { className: 'note' }, h('p', {}, N.text), h('p', { className: 'soft small' }, who(N.by))), N && (N.rows.length > 0 || N.flags.length > 0) && h('div', { className: 'list' }, N.rows.map(r => h('div', { className: 'row small' }, h('span', {}, h('span', { className: r.ok ? 'ok' : 'warn' }, r.ok ? '● ' : '▲ '), r.what), h('span', { className: 'v ' + (r.ok ? 'soft' : 'warn') }, r.ok ? 'Note and form agree' : `Note: ${r.note}, form: ${r.form}`))), N.flags.map(f => h('p', { className: 'row small' }, h('span', {}, h('span', { className: f.good ? 'ok' : 'warn' }, f.good ? '● ' : '▲ '), f.text)))),
    may && h('div', { className: 'stack' }, t, h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: act(() => api(`/cases/${c.case_id}/note`, { note: t.value })) }, 'Save the note'), spoken, h('button', { onclick: go(async () => t.value = (await api(`/cases/${c.case_id}/practice-note`)).note) }, 'Practice note')))));
}
const DESK = ['credit', 'senior', 'cpc'], ALL = null;
const I = (...d) => d.map(x => `<path d="${x}"/>`).join('');
// Inside the sidebar of another application the same pages are shown, folded to fit. plugin.js names the frame, and only listed applications can show it.
export const BESIDE = window !== parent && window.name.startsWith('saarathi|');
const [, HOST, PASS] = window.name.split('|');  // the page beside, and the key it shares with this sidebar
export const tellPage = m => BESIDE && parent.postMessage({ saarathi: true, pass: PASS, ...m }, HOST);
export const fromPage = e => BESIDE && e.origin === HOST && !!e.data?.saarathi && e.data.pass === PASS;  // never by e.source: Safari gets that wrong after a click
if (BESIDE) {
  document.documentElement.classList.add('beside');
  let was = '', t; const now = () => { const to = location.pathname + location.search + location.hash; if (to !== was) tellPage({ do: 'at', to: was = to }); document.body.classList.toggle('opened', !!$('.wrap.two #case h1')); };
  new MutationObserver(() => { clearTimeout(t); t = setTimeout(now, 60); }).observe(document, { childList: true, subtree: true });
}
const PAGES = [  // address, name, who may open it, icon, one plain sentence
  ['/today', 'Today', ALL, I('M12 7a5 5 0 100 10 5 5 0 000-10z', 'M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6L19 19M5 19l1.4-1.4M17.6 6.4L19 5')],
  ['/overview', 'Overview', DESK, I('M4 20V10', 'M10 20V4', 'M16 20v-7', 'M21 20H3'), 'What needs attention first: long waits, large loans and anything outside policy.'],
  ['/field', 'Loans', ['officer'], I('M12 5v14', 'M5 12h14', 'M12 21a9 9 0 100-18 9 9 0 000 18z'), 'Start a new loan, or see what happened to one you sent.'],
  ['/desk', 'Cases', DESK, I('M4 7a2 2 0 012-2h4l2 2h6a2 2 0 012 2v8a2 2 0 01-2 2H6a2 2 0 01-2-2z'), 'Loans waiting for a decision or for payment. Open one to see what it is, why it is here and who acts next.'],
  ['/checks', 'Checks', ['legal', 'technical', 'officer', 'cpc'], I('M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z', 'M9 12l2 2 4-4'), 'Facts to check before a loan is approved or paid.'],
  ['/accounts', 'Loan accounts', ['service', ...DESK, 'collector', 'collhead'], I('M3 7h18v11H3z', 'M3 11h18', 'M7 15h3'), 'Loans that are already paid out: EMIs, requests and papers still due.'],
  ['/projects', 'Builder projects', ['projects', 'legal', 'technical', ...DESK], I('M5 21V5l8-2v18', 'M13 9l6 2v10', 'M3 21h18', 'M8 8h2M8 12h2M8 16h2'), 'A builder is paid only as fast as the building goes up.'],
  ['/dealers', 'Dealers', ['projects', ...DESK], I('M4 16v-4l2-5h12l2 5v4z', 'M4 12h16', 'M7 19v-3M17 19v-3'), 'Money lent to vehicle dealers against the stock in their yard.'],
  ['/requests', 'Other requests', ['officer', 'service', 'projects', 'legal', 'technical', 'collhead', 'expert', ...DESK], I('M7 3h7l4 4v14H7z', 'M14 3v4h4', 'M10 12h5M10 16h5'), 'Kinds of request your own team set up, such as a loan for solar panels.'],
  ['/expert', 'Policy desk', ['expert'], I('M5 4h11a3 3 0 013 3v13H8a3 3 0 01-3-3z', 'M9 9h6M9 13h6'), 'Answer open questions and add circulars. A new limit reaches loan checks in seconds.'],
  ['/ask', 'Ask about policy', ALL, I('M4 5h16v11H9l-5 4z', 'M8 10h8'), 'Ask in your own words. Answers come only from the circulars.'],
  ['/map', 'Policy map', ALL, I('M12 7a2 2 0 100-4 2 2 0 000 4z', 'M6 21a2 2 0 100-4 2 2 0 000 4z', 'M18 21a2 2 0 100-4 2 2 0 000 4z', 'M12 7v4M6 17v-2l6-4 6 4v2'), 'How loans, rules, papers and approvers fit together.'],
  ['/ready', 'Set up', ALL, I('M4 6l2 2 3-3', 'M4 13l2 2 3-3', 'M12 7h8M12 14h8M12 20h8M5 20h1'), 'What is ready, and what is left to connect.'],
  ['/ai', 'AI model', ALL, I('M7 7h10v10H7z', 'M10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4'), 'Which AI model helps Saarathi, if any, and where the words go.'],
  ['/records', 'Records', ['expert', 'collhead', ...DESK], I('M12 21a9 9 0 100-18 9 9 0 000 18z', 'M12 7v5l3 2'), 'Everything anyone did, in order. Nothing here can be changed quietly.'],
];
export const HOME = { officer: '/field', expert: '/expert', legal: '/checks', technical: '/checks', service: '/accounts', projects: '/projects', collector: '/accounts', collhead: '/accounts' };
export const face = name => h('span', { className: 'face', 'aria-hidden': 'true' }, name[0]);
export let crew = [], me = null, speech = false, LANG = {}, TAG = {};
export const holder = role => crew.find(u => u.role === role) || { name: 'Someone', title: '' };
const low = s => s.replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase());
export const job = role => low(holder(role).title);
// In the sidebar: the customer this person chose. Each person has their own, so switching never shows somebody else's.
export const chosenOne = id => { const k = `who.${me?.id}`; if (id === undefined) return sessionStorage[k] || ''; if (id) sessionStorage[k] = id; else delete sessionStorage[k]; };
export const visit = to => { const next = new URL(to, location.href), here = next.pathname === location.pathname; location.href = next; if (here) location.reload(); };
export async function become(u, to) { await api('/login', { user: u.id }); visit(to || (BESIDE ? '/panel' : '/today')); }
export async function load() {  // who is signed in, and the words and people every page needs
  const user = await api('/me').catch(() => null); if (!user) return null;
  const s = await api('/setup'); ours = s.own; connected = s.connected; crew = s.users; WORDS = s.words; speech = s.speech; LANG = s.languages; TAG = s.speech_tags;
  return me = user;
}
// On a work page in the sidebar: the way back to the guide. After something is recorded it says so, because it still has to be entered in the page beside.
function strip(user, chosen) {
  if (!KIND[location.pathname] && location.pathname !== '/expert') return null;
  const say = h('span', { role: 'status' }, 'Record it here. Then I help you enter it in the page beside.'), bar = h('div', { className: 'strip' }, say, h('a', { href: '/panel', onclick: chosen }, 'Back to the guide'));
  addEventListener('recorded', async () => { chosen(); const [id, key] = (sessionStorage[`job.${user.id}`] || '').split(' '); if (!id || id !== chosenOne()) return; const j = (await api('/plugin/work/' + encodeURIComponent(id)).catch(() => null))?.jobs.find(j => j.key === key); if (j && !j.do && j.ready) { say.textContent = 'Recorded. Now enter it in the page beside.'; bar.classList.add('ready'); } });
  return bar;
}
export async function header(allowed) {
  const user = await load();
  if (!user || (allowed && !allowed.includes(user.role))) { location.href = user && BESIDE ? '/panel' : '/'; return new Promise(() => {}); }  // in the sidebar, the page kept open may belong to the person before
  const here = PAGES.find(p => p[0] === location.pathname), icon = d => { const s = h('span', { style: 'display:contents' }); s.innerHTML = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`; return s; };
  const mine = PAGES.filter(p => !p[2] || p[2].includes(user.role)).sort((a, b) => 2 * ((b[0] === '/today') - (a[0] === '/today')) + (b[0] === (HOME[user.role] || '/desk')) - (a[0] === (HOME[user.role] || '/desk')));
  const first = BESIDE ? mine.slice(0, 2) : mine.length > (innerWidth < 1300 ? 4 : 6) ? mine.slice(0, 4) : mine, rest = mine.slice(first.length), tucked = rest.find(p => p[0] === location.pathname);  // the pages used most stay in sight, the others are under More
  const link = ([href, text, , d], withIcon) => h('a', { className: 'go' + (location.pathname === href ? ' on' : ''), href, 'aria-current': location.pathname === href && 'page' }, withIcon && icon(d), text);
  const more = rest.length > 0 && h('details', { className: 'more' }, h('summary', { className: 'go' + (tucked ? ' on' : '') }, tucked && !BESIDE ? tucked[1] : 'More'), h('div', { className: 'menu' }, rest.map(p => link(p, true))));
  if (more) { addEventListener('click', e => more.contains(e.target) || (more.open = false)); more.addEventListener('keydown', e => { if (e.key === 'Escape') { more.open = false; more.firstChild.focus(); } }); }
  if (BESIDE) {
    const here_ = location.pathname === '/panel', chosen = () => { const id = location.hash.slice(1).split('/')[0]; if (/^(CASE|S|P|D|Q)-/.test(id)) chosenOne(id); else if (location.pathname === '/expert') chosenOne('questions'); };
    document.body.prepend(h('header', { className: 'head' }, h('div', {}, h('nav', { className: 'tabs', 'aria-label': 'Pages' }, h('a', { className: 'go' + (here_ ? ' on' : ''), href: '/panel', 'aria-current': here_ && 'page', onclick: chosen }, 'Guide'), first.map(p => link(p)), more),
      h('a', { href: '/', className: 'me', title: `${user.name}, ${user.title}. Choose another person` }, face(user.name), h('span', { className: 'small' }, 'Switch')))), !here_ && strip(user, chosen) || '', h('button', { className: 'to-list', onclick: () => { history.replaceState(null, '', location.pathname); location.reload(); } }, '‹ Back to the list'), here && here[4] ? h('header', { className: 'topbar', id: 'topbar' }, h('h1', {}, here[1]), h('p', {}, here[4])) : '');
    return user;
  }
  const light = h('i'), online = h('span', {}, 'Connecting');
  const bar = h('header', { className: 'head' }, h('div', {}, h('a', { className: 'brand', href: '/' }, h('img', { src: '/web/logo.svg', alt: '' }), h('span', {}, 'Saarathi', h('small', {}, light, online))),
    h('nav', { className: 'tabs', 'aria-label': 'Pages' }, first.map(p => link(p)), more),
    h('div', { className: 'who-am' }, h('button', { id: 'guide', 'aria-pressed': String(localStorage.guide === '1'), onclick: () => import('/web/guide.js').then(g => g.toggle()) }, icon(I('M5 3l14 8-6 2-3 6z')), 'Show me how'),
      h('div', { className: 'me' }, face(user.name), h('span', {}, h('strong', {}, user.name), h('br'), h('small', {}, user.title))), h('a', { href: '/', className: 'small', title: 'Choose another person' }, 'Switch person'))));
  api('/brain').then(b => { light.className = b.running ? 'on' : 'off'; online.textContent = b.running ? 'Policy service online' : 'Practice circulars'; }, () => { light.className = 'off'; online.textContent = 'Policy service unknown'; });
  document.body.prepend(bar, here && here[4] ? h('header', { className: 'topbar', id: 'topbar' }, h('h1', {}, here[1]), h('p', {}, here[4])) : '');
  if (localStorage.guide === '1') import('/web/guide.js').then(g => g.start());
  import('/web/remind.js');
  return user;
}
// ---- explaining a case
const CAN = (role, page) => { const p = PAGES.find(p => p[0] === page); return !p || !p[2] || p[2].includes(role); };
function goto(t, id) {  // where this person does this step
  const page = location.pathname;
  if (['/field', '/desk', '/checks', '/letter', '/look', '/panel'].includes(page)) return t.role === 'officer' ? t.check ? `/checks#${id}/${t.check}` : `/field#${id}` : ['legal', 'technical'].includes(t.role) ? `/checks#${id}${t.check ? '/' + t.check : ''}` : `/desk#${id}`;
  return CAN(t.role, page) ? `${page}#${id}${t.check && !['/requests'].includes(page) ? '/' + t.check : ''}` : null;
}
const TICK = '✓';
export const road = steps => h('ol', { className: 'road' }, steps.map(s => h('li', { className: s.state, 'aria-current': s.state === 'now' && 'step' }, h('i', { 'aria-hidden': 'true' }, s.state === 'done' ? TICK : s.state === 'stopped' ? '✕' : ''), h('b', {}, s.label), s.who, h('span', { hidden: true }, s.state))));
export function story(s, id, note) {
  const turn = [...s.turn].sort((a, b) => (b.role === me.role) - (a.role === me.role)), mine = turn.some(t => t.role === me.role);
  return h('section', { className: 'story', 'aria-label': 'What is happening' }, s.steps.length > 0 && road(s.steps), h('div', { className: 'say' }, h('p', { className: 'big' }, s.now), h('p', { className: 'then' }, h('strong', {}, 'Next: '), s.then), note),
    h('div', { className: 'turns' }, turn.length ? turn.map(t => { const u = holder(t.role), my = t.role === me.role, to = goto(t, id);
      return h('div', { className: 'turn' + (my ? ' me' : '') }, face(u.name), h('div', {}, h('strong', {}, my ? 'Your turn' : `Waiting for ${u.name}`), h('br'), h('span', { className: my ? '' : 'soft' }, my ? t.do + '.' : `${u.title}. ${t.do}.`)),
        my && to && (t.check ? to !== location.pathname + location.hash : to.split('#')[0] !== location.pathname) && h('button', { className: 'main small', onclick: () => visit(to) }, 'Start'), !my && to && h('button', { className: 'small', title: 'Practice only: carry on as this person', onclick: go(() => become(u, to)) }, `Continue as ${u.name}`)); }) : h('div', { className: 'turn' }, h('span', { className: 'soft' }, 'Nobody has anything to do here now.')),
      !mine && turn.length > 0 && h('p', { className: 'soft small', style: 'padding:4px 24px 12px' }, `Nothing for you to do now, ${me.name}. You can still open and read everything.`)), asker(id));
}
export function numbers(rows) {
  if (!rows.length) return null;
  return h('div', { className: 'nums' }, rows.map(n => { const low = n.key === 'cibil_score' ? 300 : 0, top = n.key === 'cibil_score' ? 900 : Math.max(n.limit * 1.25, n.actual * 1.1), at = x => Math.max(0, Math.min(100, 100 * (x - low) / (top - low)));
    return h('div', { className: 'num' + (n.ok ? '' : ' over') }, h('div', { className: 'top' }, h('span', { className: 'soft small' }, n.label), h('span', { className: 'chip ' + (n.ok ? 'ok' : 'warn') }, n.ok ? '● Fine' : n.most ? '▲ Too high' : '▲ Too low')), h('b', {}, `${n.actual}${n.unit}`),
      h('div', { className: 'scale', role: 'img', 'aria-label': `${n.actual}, limit ${n.limit}` }, h('span', { style: `width:${at(n.actual)}%` }), h('em', { style: `left:${at(n.limit)}%`, title: `Limit ${n.limit}${n.unit}` })), h('p', { className: 'small' }, n.says, ' ', h('span', { className: 'soft' }, n.rule))); }));
}
export const sec = (title, side, open, ...kids) => h('details', { className: 'sec', open: !!open }, h('summary', {}, title, side && (Array.isArray(side) ? h('span', { className: 'chip ' + side[1] }, side[0]) : h('span', { className: 'soft' }, side))), h('div', { className: 'body' }, kids));
// Who does what for one kind of step, with the present state marked. `why` says why this person can't act now.
export const path = (steps, state) => h('ol', { className: 'path' }, steps.map(s => { const u = holder(s.role); return h('li', { className: state != null && s.when.includes(state) ? 'now' : '' }, face(u.name), h('span', {}, h('strong', {}, s.role === me.role ? `${u.name} (you)` : u.name), h('span', { className: 'soft' }, `, ${low(u.title)}`), h('br'), h('span', { className: 'small' }, s.do + '.'))); }));
export function locked(k, asker, why) {
  const u = holder(asker), mine = asker === me.role;
  return h('div', { className: 'stack' }, h('div', { className: 'note' }, h('p', { style: 'font-size:15.5px;font-weight:600' }, why || (mine ? 'This can’t be started now.' : `Only ${u.name} can start this.`)), h('p', { className: 'soft', style: 'margin-top:6px' }, mine ? 'It opens by itself when the earlier step is finished.' : `${u.name} is the ${low(u.title)}. Different people ask, decide and pay, so that nobody can do it all alone.${k.path.some(s => s.role === me.role) ? ' It comes to you when it is your turn.' : ''}`),
    !mine && !why && h('button', { style: 'padding-left:0', onclick: go(() => become(u, location.pathname + location.hash)) }, `Continue as ${u.name}`)), h('div', {}, h('h2', {}, 'How it goes'), path(k.path)));
}
export const mine = (s, key) => s.turn.some(t => t.role === me.role && t.check === key) ? '1' : null;  // marks a row as this person's own step, for the guide
export const gradeMark = g => h('span', { className: 'grade g' + (g || 'none'), role: 'img', 'aria-label': g ? `Risk grade ${g}` : 'No risk grade' }, g || '–');
export const about = k => k.about ? h('p', { className: 'soft', style: 'margin:-12px 0 20px' }, k.about) : null;
// The list on the left: your turn first, then with others, then finished.
export function grouped(box, rows, empty) {
  const G = [['Your turn', rows.filter(r => r.mine)], ['With someone else', rows.filter(r => !r.mine && !r.over)], ['Finished', rows.filter(r => !r.mine && r.over)]].filter(g => g[1].length);
  const old = box.querySelector('.rows'), at = old?.scrollTop, seek = box.querySelector('input') || h('input', { placeholder: 'Search this list', 'aria-label': 'Search this list' });
  const sift = () => { const q = seek.value.trim().toLowerCase(); box.querySelectorAll('.rows .list').forEach(l => { let n = 0; [...l.children].forEach(r => { r.hidden = !r.innerText.toLowerCase().includes(q) && !r.textContent.toLowerCase().includes(q); n += !r.hidden; }); l.hidden = l.previousSibling.hidden = !n; }); };
  seek.oninput = sift; const typing = document.activeElement === seek, body = h('div', { className: 'rows' });
  box.className = 'side-list'; box.replaceChildren(...(rows.length > 5 ? [h('div', { className: 'seek' }, seek)] : []), body); body.append(...(G.length ? G.flatMap(([t, rs]) => [h('p', { className: 'group' }, t, h('span', {}, String(rs.length))), h('div', { className: 'list' }, rs.map(r => r.el))]) : [h('p', { className: 'soft', style: 'padding:16px' }, empty)]));
  sift(); if (at) body.scrollTop = at; if (typing) seek.focus();
}
export const empty = (title, text) => h('div', { className: 'empty' }, h('strong', {}, title), text);
let WORDS = {};
export function words(box) {  // explains the hard words that are really on this page
  box.querySelector('.words')?.closest('details').remove();
  const text = box.textContent, has = Object.entries(WORDS).filter(([w]) => new RegExp(`(^|[^A-Za-z])${w}`, w === w.toUpperCase() ? '' : 'i').test(text));
  if (has.length) box.append(sec('Words used here', String(has.length), false, h('dl', { className: 'words' }, has.map(([w, m]) => h('div', {}, h('dt', {}, w.startsWith('e-') ? w : w[0].toUpperCase() + w.slice(1)), h('dd', {}, m))))));
}

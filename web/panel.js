// The guide for the application beside the sidebar. It says what the screen is for, shows the next step, points at it there, and fills a box when asked.
// It never clicks and never saves in the other system. What the screen means is worked out in assist.js; plugin.js is the only code that touches that page.
import { $, h, api, go, toast, header, speak, face, holder, tellPage, fromPage, chosenOne, BESIDE } from '/web/saarathi.js';
import { understand } from '/web/assist.js';
const user = await header(), app = $('#app'); app.classList.add('stack');
let people = [], who = null, screen = null, map = {}, host = '', skipped = new Set(), teach = null, note = '', aloud = localStorage.aloud === '1', told = '', shownAll = false, seenName = '', complaint = '', before = {}, picked = '', pickedWas = '';
const pick1 = id => { picked = id; pickedWas = screen?.fields.find(f => f.id === id)?.value || ''; skipped.delete(id); draw(); };  // the box this person clicked, in the list or on the page
const changed = () => new Set(screen?.wrong.length ? screen.fields.filter(f => f.id in before && before[f.id] !== f.value).map(f => f.id) : []);
const MARK = { ok: ['●', 'ok', 'Done'], typed: ['●', 'ok', 'Filled in'], skipped: ['–', 'soft', 'Left out'], fill: ['○', 'soft', 'Ready to fill'], differs: ['▲', 'warn', 'Different'], wrong: ['▲', 'bad', 'Looks wrong'], confirm: ['▲', 'warn', 'Not confirmed'], choose: ['○', 'warn', 'Choose yourself'], long: ['○', 'warn', 'Too long'], ask: ['○', 'soft', 'Ask or look it up'], decide: ['○', 'warn', 'Record it in Saarathi'], empty: ['–', 'soft', 'Nothing recorded'] };
const put = items => tellPage({ do: 'put', items: items.map(b => ({ id: b.id, value: String(b.put) })) });
const top = h('div', { className: 'stack' }), guide = h('div', { className: 'stack' }); app.append(top, guide);  // apart, so that a change on the page beside never disturbs choosing
const officer = user.role === 'officer', isCase = id => /^(CASE|S)-/.test(id);
const WAY = { credit: ['credit'], senior: ['credit'], legal: ['legal'], technical: ['technical'], cpc: ['operations'], service: ['customer service'], collector: ['collections'], collhead: ['collections'], projects: ['builders', 'projects', 'dealers'], expert: ['policy'] };  // where this person's work usually is in another system
// What was already entered in the other system, on this computer. A changed value has to be entered again.
const mark = (id, j) => `${id}/${j.key}/${[...j.rows.map(r => r.value).join('|')].reduce((n, c) => (n * 31 + c.charCodeAt(0)) | 0, 7)}`, doneList = () => { try { return JSON.parse(localStorage[`entered.${user.id}`] || '[]'); } catch { return []; } };
const entered = (id, j) => doneList().includes(mark(id, j)), setEntered = (id, j) => { if (!entered(id, j)) localStorage[`entered.${user.id}`] = JSON.stringify([...doneList(), mark(id, j)].slice(-300)); };
const JOB = `job.${user.id}`, FORM = `form.${user.id}`, now = () => who ? `${who.id}/${who.job?.key || ''}` : '';  // FORM: whose form was on the page last, so that an old "saved" message is not taken for the next customer's
async function choose(id, key) {
  who = null; picked = ''; skipped = new Set(); note = ''; teach = null;
  if (id) try {
    if (id.startsWith('S-')) { const w = await api('/plugin/sessions/' + encodeURIComponent(id)); if (w.id.startsWith('CASE-')) return choose(w.id, key); who = { ...w, about: w.loan, fresh: true, jobs: [] }; }
    else { const w = await api('/plugin/work/' + encodeURIComponent(id)); who = { ...w, base: w.rows }; pick(key || (sessionStorage[JOB] || '').split(' ')[0] === id && sessionStorage[JOB].split(' ')[1]); }
    chosenOne(who.id);
  } catch (e) { chosenOne(''); if (e.status !== 404) toast(e.message); }
  else chosenOne('');
  customer(); draw();
}
function pick(key) {
  const open = who.jobs.filter(j => !entered(who.id, j)), j = who.jobs.find(j => j.key === key) || (officer ? open[0] : open.find(j => j.do) || open.find(j => j.ready) || open[0]) || who.jobs[0], fresh = officer && (!j || j.key === 'application');
  who.job = fresh ? null : j || null; who.now = j || null; who.fresh = fresh; who.rows = [...(j && !fresh ? j.rows : []), ...who.base];
  if (j) sessionStorage[JOB] = `${who.id} ${j.key}`; else delete sessionStorage[JOB];
}
const turnTo = key => { picked = ''; skipped = new Set(); note = ''; teach = null; pick(key); customer(); draw(); };
// Who this person is working on: a list with their own work first, or the one that was chosen, with what to record here and what to enter beside.
function customer() {
  const row = p => h('button', { className: 'row', onclick: go(() => choose(p.id)) }, h('span', { style: 'display:flex;gap:12px;align-items:center;min-width:0' }, face(p.name), h('span', {}, h('strong', { style: 'font-weight:600' }, p.name), h('br'), h('span', { className: 'soft small' }, p.do ? `${p.do}. ${p.about}` : p.about))), h('span', { className: 'small ' + (p.do ? 'warn' : 'soft') }, p.do ? 'Your turn' : p.with.length ? `With ${p.with.map(r => holder(r).name).join(', ')}` : ''));
  if (who) {
    const p = people.find(p => p.id === who.id) || { id: who.id, name: who.name, about: who.about, do: '', with: [], to: '/look#' + who.id }, j = who.now, open = to => location.href = to, all = who.jobs, plainDo = p.do && !all.some(j => j.do);
    const step = (n, done, title, text, button) => h('li', { className: done ? 'done' : '' }, h('i', { 'aria-hidden': 'true' }, done ? '✓' : n), h('span', { style: 'flex:1;min-width:0' }, h('strong', {}, title), h('br'), h('span', { className: 'soft small' }, text)), button || '');
    const waits = p.with.length ? `With ${p.with.map(r => holder(r).name).join(' and ')} now.` : 'Open it to see why.';
    return top.replaceChildren(h('section', { className: 'note chosen' }, h('div', { className: 'bar', style: 'flex-wrap:nowrap' }, face(who.name), h('span', { style: 'flex:1;min-width:0' }, h('strong', {}, who.name), h('br'), h('span', { className: 'soft small' }, who.about)), h('button', { className: 'small', onclick: go(() => choose('')) }, 'Change')),
      all.length > 1 && h('div', { className: 'bar chips', role: 'group', 'aria-label': 'What you enter' }, all.map(x => h('button', { className: 'pill', 'aria-pressed': String(x === j), onclick: () => turnTo(x.key) }, (entered(who.id, x) ? '✓ ' : '') + x.name))),
      plainDo && h('div', { className: 'bar', style: 'justify-content:space-between;flex-wrap:nowrap' }, h('span', {}, h('strong', {}, 'Your turn: '), p.do + '.'), h('button', { className: 'quiet', style: 'white-space:nowrap', onclick: () => open(p.to) }, 'Do it here')),
      j ? h('ol', { className: 'two-steps' }, step(1, !j.do && j.ready, j.do || (j.ready ? 'Recorded in Saarathi' : 'Not recorded yet'), j.do ? 'Record your answer here in Saarathi.' : j.ready ? j.name : waits, h('button', { className: 'quiet small', style: 'white-space:nowrap', onclick: () => open(j.to) }, j.do ? 'Do it here' : 'Open')),
        step(2, entered(who.id, j), 'Enter it in the other system', entered(who.id, j) ? 'Entered.' : 'Follow the orange pointer. I fill the boxes when you ask.'))
        : h('div', { className: 'bar', style: 'justify-content:space-between;flex-wrap:nowrap' }, h('span', { className: 'soft' }, isCase(who.id) && who.fresh ? 'Follow the orange pointer. I fill the boxes when you ask.' : `You have nothing to enter for this one. ${p.with.length ? waits : ''}`), h('button', { className: 'quiet', style: 'white-space:nowrap', onclick: () => open(p.to) }, 'Open'))));
  }
  const find = h('input', { type: 'search', placeholder: 'Search by name, loan or number', 'aria-label': 'Find a customer' }), box = h('div'), fresh = officer && h('button', { className: 'quiet', style: 'white-space:nowrap', onclick: () => location.href = '/field' }, 'New customer');
  const paint = () => { const q = find.value.trim().toLowerCase(), hit = people.filter(p => !q || `${p.name} ${p.about} ${p.id} ${p.do}`.toLowerCase().includes(q)), most = q ? 40 : 5;
    const group = (title, xs, n) => xs.length > 0 && [h('p', { className: 'group' }, title, h('span', {}, String(xs.length))), h('div', { className: 'list' }, xs.slice(0, n).map(row)), xs.length > n && h('p', { className: 'soft small', style: 'margin-top:8px' }, `${xs.length - n} more. Search to find them.`)];
    box.replaceChildren(...[group('Waiting for you', hit.filter(p => p.do), 40), group('Done by you this week', hit.filter(p => p.did), most), group('With others, or finished', hit.filter(p => !p.do && !p.did), most), !hit.length && h('p', { className: 'note soft' }, q ? 'Nobody matches. Try a part of the name.' : 'Nothing here yet.')].flat().filter(Boolean)); };
  find.oninput = paint; paint();
  top.replaceChildren(h('h1', {}, officer ? 'Who are you helping?' : 'Who are you working on?'), h('div', { className: 'bar', style: 'flex-wrap:nowrap' }, find, fresh || null), box);
}
function card(u) {
  const n = u.next, b = n.box, more = n.over && who?.jobs.find(j => j !== who.now && !entered(who.id, j) && (j.do || j.ready)), ready = u.boxes.filter(x => x.state === 'fill');
  return h('section', { className: 'step', 'aria-live': 'polite' }, h('p', { className: 'small soft' }, n.over ? 'Finished' : 'Next step'), h('p', { className: 'big' }, n.say), h('p', { className: 'soft' }, n.why),
    b?.put && ['fill', 'differs'].includes(b.state) && h('p', { className: 'value' }, String(b.put)),
    h('div', { className: 'bar' }, b?.put && ['fill', 'differs'].includes(b.state) && h('button', { className: ready.length > 1 ? 'quiet' : 'main', onclick: () => put([b]) }, b.state === 'differs' ? `Use ${b.put}` : 'Fill this box'),
      ready.length > 1 && !u.wrong.length && h('button', { className: 'main', onclick: () => put(ready) }, `Fill all ${ready.length} I know`),
      b?.state === 'confirm' && who.id.startsWith('S-') && h('button', { className: 'main', onclick: () => location.href = '/field#' + who.id }, 'Confirm it in Saarathi'),
      b && ['ask', 'choose', 'long', 'confirm', 'differs', 'fill', 'decide'].includes(b.state) && h('button', { onclick: () => { skipped.add(b.id); picked = ''; draw(); } }, 'Leave it'), picked && b && !['fill', 'differs', 'ask', 'choose', 'long', 'confirm', 'decide'].includes(b.state) && h('button', { className: 'quiet', onclick: () => { picked = ''; draw(); } }, 'Next box'),
      n.open && h('button', { className: 'main', onclick: () => location.href = n.open }, 'Do it here'), more && h('button', { className: 'main', onclick: () => turnTo(more.key) }, `Next: ${more.name}`), n.over && h('button', { className: more ? 'quiet' : 'main', onclick: go(() => choose('')) }, 'Next customer'), !n.box && !n.choose && n.id && h('span', { className: 'soft small' }, 'Click it on the page. I never click for you.')));
}
function list(u) {
  const free = who ? who.rows.filter(r => r.value && r.sure && (!who.job || r.own) && !['ltv', 'case_id'].includes(r.key) && !u.boxes.some(b => b.key === r.key)) : [], shown = shownAll ? u.boxes : u.boxes.slice(0, 14);
  return h('section', {}, h('div', { className: 'bar', style: 'justify-content:space-between;margin-bottom:10px' }, h('h2', { style: 'margin:0' }, 'Boxes on this page'), h('span', { className: 'chip soft' }, `${u.done} of ${u.boxes.length} done`)), h('div', { className: 'progress', role: 'img', 'aria-label': `${u.done} of ${u.boxes.length} done` }, h('span', { style: `width:${100 * u.done / u.boxes.length}%` })),
    h('div', { className: 'list' }, shown.map(b => { const [m, cls, t] = MARK[b.state]; return h('button', { className: 'row' + (u.next.id === b.id ? ' on' : ''), onclick: () => { pick1(b.id); } }, h('span', {}, b.name, h('br'), h('span', { className: 'soft small' }, plainName(b))), h('span', { className: 'v small ' + cls }, b.now || b.value || '', h('br'), `${m} ${t}`)); })),
    u.boxes.length > shown.length && h('button', { onclick: () => { shownAll = true; draw(); } }, `Show all ${u.boxes.length}`),
    free.length > 0 && h('details', { className: 'sec' }, h('summary', {}, 'Details with no box yet', h('span', { className: 'soft' }, String(free.length))), h('div', { className: 'body' }, h('p', { className: 'soft small', style: 'margin-bottom:10px' }, 'They may belong on a later page. If one belongs here, click it, then click its box on the page. Saarathi remembers it for next time.'),
      h('div', { className: 'list' }, free.map(r => h('button', { className: 'row' + (teach === r.key ? ' on' : ''), onclick: () => { teach = teach === r.key ? null : r.key; note = teach ? `Now click the box for “${r.label}” on the page.` : ''; tellPage({ do: 'teach', key: teach }); draw(); } }, r.label, h('span', { className: 'v' }, r.value)))))));
}
const plainName = b => b.on.toLowerCase() === b.name.toLowerCase() ? b.help : `On the page: ${b.on}`;
function draw() {
  const p = picked && screen?.fields.find(f => f.id === picked); if (picked && (!p || p.value !== pickedWas && p.value)) picked = '';  // filled by hand: on to the next one
  if (who) who.stray = !!sessionStorage[FORM] && sessionStorage[FORM] !== now();
  let u = screen && understand(screen, who, map, skipped, changed(), WAY[user.role] || [], picked);
  if (u && u.kind === 'form' && !u.lost) sessionStorage[FORM] = now();
  if (u?.next.over) { if (sessionStorage[FORM] !== now()) u = understand({ ...screen, said: [] }, who, map, skipped, changed(), WAY[user.role] || [], picked); else if (who?.now && !entered(who.id, who.now)) { setEntered(who.id, who.now); customer(); } }
  const there = screen && !who && understand({ ...screen }, { rows: [{ key: 'applicant_name', label: 'Customer name', value: '\u0000', sure: true }] }, map).boxes.find(b => b.key === 'applicant_name')?.now, same = there ? people.filter(p => isCase(p.id) && p.name.toLowerCase().replace(/\s+/g, ' ') === there.toLowerCase().trim().replace(/\s+/g, ' ')) : [];
  // what is already typed on that page and still missing in Saarathi
  const lacks = u && who?.id.startsWith('S-') ? u.boxes.filter(b => b.key && b.now && who.rows.some(r => r.key === b.key && !r.value) && !['loan', 'credit_score', 'ltv', 'case_id'].includes(b.key)) : [];
  guide.replaceChildren(...[u && h('h2', { style: 'margin:14px 0 0' }, 'The page beside this'),
    same.length > 0 && h('div', { className: 'note' }, h('p', {}, `The page shows ${there}. Is it one of these?`), h('div', { className: 'bar', style: 'margin-top:8px' }, same.slice(0, 4).map(p => h('button', { className: 'quiet', onclick: go(() => choose(p.id)) }, p.about)))),
    !BESIDE ? h('p', { className: 'note soft' }, 'This page is for the sidebar inside another application. Open one of the practice loan systems from the first page and click Saarathi at its right edge.')
      : !u ? h('p', { className: 'note soft' }, 'Reading the page beside this.')
        : h('div', { className: 'stack' }, card(u), note && h('p', { className: 'note small', role: 'status' }, note), h('div', {}, h('div', { className: 'bar', style: 'justify-content:space-between;flex-wrap:nowrap' }, h('h3', {}, u.name), h('button', { className: 'small', 'aria-pressed': String(aloud), style: 'white-space:nowrap', onclick: () => { aloud = !aloud; localStorage.aloud = aloud ? '1' : '0'; told = ''; if (!aloud) speechSynthesis.cancel(); draw(); } }, aloud ? 'Stop reading aloud' : 'Read steps aloud')), h('p', { className: 'soft', style: 'margin-top:4px' }, u.what)),
          lacks.length > 0 && h('div', { className: 'note' }, h('p', {}, `${lacks.length} detail${lacks.length > 1 ? 's are' : ' is'} on that page but not in Saarathi: ${lacks.map(b => b.name.toLowerCase()).join(', ')}.`), h('button', { className: 'quiet', style: 'margin-top:10px', onclick: go(async () => { const r = await api(`/sessions/${who.id}/from-page`, { values: Object.fromEntries(lacks.map(b => [b.key, b.now])) }); toast(r.filled.length ? `Taken: ${r.filled.join(', ')}. Confirm them in Saarathi.` : 'None of them fits. Type them in Saarathi.'); await choose(who.id); }) }, 'Take them into Saarathi')),
          u.boxes.length > 0 && !u.lost && list(u))].filter(Boolean));
  if (!u) return;
  tellPage({ do: 'point', id: u.next.id || null });
  const words = `${u.next.say}. ${u.next.why}`; if (aloud && words !== told) { told = words; speak(words, 'en-IN'); }
}
addEventListener('message', e => {
  if (!fromPage(e)) return;
  const m = e.data;
  if (m.screen) go(async () => { screen = m.screen; if (screen.host !== host) { host = screen.host; skipped = new Set(); note = ''; shownAll = false; map = await api('/plugin/map?host=' + encodeURIComponent(host)); } const now = screen.heads.join('|'); if (now !== seenName) { seenName = now; picked = ''; skipped = new Set(); note = ''; } const c = screen.wrong.join('|'); if (c !== complaint) { complaint = c; before = Object.fromEntries(screen.fields.map(f => [f.id, f.value])); } draw(); })();
  if (m.put) { note = m.put.not.length ? `${m.put.not.length} box${m.put.not.length > 1 ? 'es' : ''} did not take the value. Fill ${m.put.not.length > 1 ? 'them' : 'it'} by hand.` : ''; if (m.put.done.includes(picked)) picked = ''; draw(); }
  if (m.picked && m.picked !== picked) pick1(m.picked);
  if (m.taught) go(async () => { const key = m.taught.key, r = who?.rows.find(r => r.key === key); teach = null;
    if (m.taught.path) { await api('/plugin/map', { host, field: key, selector: m.taught.path }); map = { ...map, [key]: m.taught.path }; note = `Saarathi will remember where “${r?.label}” goes on this page.`; } else note = 'That box has no name of its own, so Saarathi can not remember it. Type it by hand.';
    draw(); })();
});
await go(async () => { people = await api('/plugin/people'); await choose(chosenOne()); tellPage({ do: 'hello' }); })();

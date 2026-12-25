// "This page": the guide for the application beside the sidebar. It says what the screen is for, shows the next step, points at it there, and fills a box when asked.
// It never clicks and never saves in the other system. What the screen means is worked out in assist.js; plugin.js is the only code that touches that page.
import { $, h, api, go, toast, header, speak, face, tellPage, BESIDE } from '/web/saarathi.js';
import { understand } from '/web/assist.js';
const user = await header(), app = $('#app'); app.classList.add('stack');
let people = [], who = null, screen = null, map = {}, host = '', skipped = new Set(), teach = null, note = '', aloud = localStorage.aloud === '1', told = '', shownAll = false, seenName = '', complaint = '', before = {};
const changed = () => new Set(screen?.wrong.length ? screen.fields.filter(f => f.id in before && before[f.id] !== f.value).map(f => f.id) : []);
const MARK = { ok: ['●', 'ok', 'Done'], typed: ['●', 'ok', 'Filled in'], skipped: ['–', 'soft', 'Left out'], fill: ['○', 'soft', 'Ready to fill'], differs: ['▲', 'warn', 'Different'], wrong: ['▲', 'bad', 'Looks wrong'], confirm: ['▲', 'warn', 'Not confirmed'], choose: ['○', 'warn', 'Choose yourself'], long: ['○', 'warn', 'Too long'], ask: ['○', 'soft', 'Ask or look it up'] };
const put = items => tellPage({ do: 'put', items: items.map(b => ({ id: b.id, value: String(b.put) })) });
async function choose(id) {
  who = null; skipped = new Set(); note = ''; teach = null;
  if (id) try { const w = await api((id.startsWith('S-') ? '/plugin/sessions/' : '/plugin/cases/') + encodeURIComponent(id)); who = { ...w, fresh: true }; sessionStorage.who = w.id; } catch { delete sessionStorage.who; }
  else delete sessionStorage.who;
  draw();
}
function card(u) {
  const n = u.next, b = n.box, ready = u.boxes.filter(x => x.state === 'fill');
  return h('section', { className: 'step', 'aria-live': 'polite' }, h('p', { className: 'small soft' }, n.over ? 'Finished' : 'Next step'), h('p', { className: 'big' }, n.say), h('p', { className: 'soft' }, n.why),
    b?.put && ['fill', 'differs'].includes(b.state) && h('p', { className: 'value' }, String(b.put)),
    h('div', { className: 'bar' }, b?.put && ['fill', 'differs'].includes(b.state) && h('button', { className: ready.length > 1 ? 'quiet' : 'main', onclick: () => put([b]) }, b.state === 'differs' ? `Use ${b.put}` : 'Fill this box'),
      ready.length > 1 && !u.wrong.length && h('button', { className: 'main', onclick: () => put(ready) }, `Fill all ${ready.length} I know`),
      b?.state === 'confirm' && who.id.startsWith('S-') && h('button', { className: 'main', onclick: () => location.href = '/field#' + who.id }, 'Confirm it in Saarathi'),
      b && ['ask', 'choose', 'long', 'confirm', 'differs', 'fill'].includes(b.state) && h('button', { onclick: () => { skipped.add(b.id); draw(); } }, 'Leave it'),
      n.over && h('button', { className: 'main', onclick: go(() => choose('')) }, 'Next customer'), !n.box && !n.choose && n.id && h('span', { className: 'soft small' }, 'Click it on the page. I never click for you.')));
}
function list(u) {
  const free = who ? who.rows.filter(r => r.value && r.sure && !['ltv', 'case_id'].includes(r.key) && !u.boxes.some(b => b.key === r.key)) : [], shown = shownAll ? u.boxes : u.boxes.slice(0, 14);
  return h('section', {}, h('div', { className: 'bar', style: 'justify-content:space-between;margin-bottom:10px' }, h('h2', { style: 'margin:0' }, 'Boxes on this page'), h('span', { className: 'chip soft' }, `${u.done} of ${u.boxes.length} done`)), h('div', { className: 'progress', role: 'img', 'aria-label': `${u.done} of ${u.boxes.length} done` }, h('span', { style: `width:${100 * u.done / u.boxes.length}%` })),
    h('div', { className: 'list' }, shown.map(b => { const [m, cls, t] = MARK[b.state]; return h('button', { className: 'row' + (u.next.id === b.id ? ' on' : ''), onclick: () => { skipped.delete(b.id); tellPage({ do: 'point', id: b.id }); } }, h('span', {}, b.name, h('br'), h('span', { className: 'soft small' }, plainName(b))), h('span', { className: 'v small ' + cls }, b.now || b.value || '', h('br'), `${m} ${t}`)); })),
    u.boxes.length > shown.length && h('button', { onclick: () => { shownAll = true; draw(); } }, `Show all ${u.boxes.length}`),
    free.length > 0 && h('details', { className: 'sec' }, h('summary', {}, 'Details with no box yet', h('span', { className: 'soft' }, String(free.length))), h('div', { className: 'body' }, h('p', { className: 'soft small', style: 'margin-bottom:10px' }, 'They may belong on a later page. If one belongs here, click it, then click its box on the page. Saarathi remembers it for next time.'),
      h('div', { className: 'list' }, free.map(r => h('button', { className: 'row' + (teach === r.key ? ' on' : ''), onclick: () => { teach = teach === r.key ? null : r.key; note = teach ? `Now click the box for “${r.label}” on the page.` : ''; tellPage({ do: 'teach', key: teach }); draw(); } }, r.label, h('span', { className: 'v' }, r.value)))))));
}
const plainName = b => b.on.toLowerCase() === b.name.toLowerCase() ? b.help : `On the page: ${b.on}`;
function draw() {
  const u = screen && understand(screen, who, map, skipped, changed()), mine = user.role === 'officer';
  const pick = h('select', { 'aria-label': 'Customer', onchange: e => go(() => choose(e.target.value))() }, h('option', { value: '' }, 'Choose a customer'), people.map(p => h('option', { value: p.id, selected: p.id === who?.id }, `${p.name}, ${p.loan}, ${p.open ? 'not sent yet' : p.id.split('-').at(-1)}`)));
  const there = screen && !who && understand({ ...screen }, { rows: [{ key: 'applicant_name', label: 'Customer name', value: '\u0000', sure: true }] }, map).boxes.find(b => b.key === 'applicant_name')?.now, same = there ? people.filter(p => p.name.toLowerCase().replace(/\s+/g, ' ') === there.toLowerCase().trim().replace(/\s+/g, ' ')) : [];
  // what is already typed on that page and still missing in Saarathi
  const lacks = u && who?.id.startsWith('S-') ? u.boxes.filter(b => b.key && b.now && who.rows.some(r => r.key === b.key && !r.value) && !['loan', 'credit_score', 'ltv', 'case_id'].includes(b.key)) : [];
  app.replaceChildren(...[
    h('div', { className: 'bar', style: 'flex-wrap:nowrap' }, pick, mine && h('button', { className: 'quiet', style: 'white-space:nowrap', onclick: () => location.href = '/field' }, 'New customer')),
    same.length > 0 && h('div', { className: 'note' }, h('p', {}, `The page shows ${there}. Is it one of these?`), h('div', { className: 'bar', style: 'margin-top:8px' }, same.slice(0, 4).map(p => h('button', { className: 'quiet', onclick: go(() => choose(p.id)) }, `${p.loan}, ${p.open ? 'not sent yet' : p.id.split('-').at(-1)}`)))),
    !BESIDE ? h('p', { className: 'note soft' }, 'This page is for the sidebar inside another application. Open one of the practice loan systems from the first page and click Saarathi at its right edge.')
      : !u ? h('p', { className: 'note soft' }, 'Reading the page beside this.')
        : h('div', { className: 'stack' }, h('div', {}, h('div', { className: 'bar', style: 'justify-content:space-between;flex-wrap:nowrap' }, h('h1', {}, u.name), h('button', { className: 'small', 'aria-pressed': String(aloud), style: 'white-space:nowrap', onclick: () => { aloud = !aloud; localStorage.aloud = aloud ? '1' : '0'; told = ''; if (!aloud) speechSynthesis.cancel(); draw(); } }, aloud ? 'Stop reading aloud' : 'Read steps aloud')), h('p', { className: 'soft', style: 'margin-top:4px' }, u.what)),
          card(u), note && h('p', { className: 'note small', role: 'status' }, note),
          lacks.length > 0 && h('div', { className: 'note' }, h('p', {}, `${lacks.length} detail${lacks.length > 1 ? 's are' : ' is'} on that page but not in Saarathi: ${lacks.map(b => b.name.toLowerCase()).join(', ')}.`), h('button', { className: 'quiet', style: 'margin-top:10px', onclick: go(async () => { const r = await api(`/sessions/${who.id}/from-page`, { values: Object.fromEntries(lacks.map(b => [b.key, b.now])) }); toast(r.filled.length ? `Taken: ${r.filled.join(', ')}. Confirm them in Saarathi.` : 'None of them fits. Type them in Saarathi.'); await choose(who.id); }) }, 'Take them into Saarathi')),
          u.boxes.length > 0 && list(u))].filter(Boolean));
  if (!u) return;
  tellPage({ do: 'point', id: u.next.id || null });
  const words = `${u.next.say}. ${u.next.why}`; if (aloud && words !== told) { told = words; speak(words, 'en-IN'); }
}
addEventListener('message', e => {
  if (e.source !== parent || e.origin !== window.name.split('|')[1] || !e.data?.saarathi) return;
  const m = e.data;
  if (m.screen) go(async () => { screen = m.screen; if (screen.host !== host) { host = screen.host; skipped = new Set(); note = ''; shownAll = false; map = await api('/plugin/map?host=' + encodeURIComponent(host)); } const now = screen.heads.join('|'); if (now !== seenName) { seenName = now; skipped = new Set(); note = ''; } const c = screen.wrong.join('|'); if (c !== complaint) { complaint = c; before = Object.fromEntries(screen.fields.map(f => [f.id, f.value])); } draw(); })();
  if (m.put) { note = m.put.not.length ? `${m.put.not.length} box${m.put.not.length > 1 ? 'es' : ''} did not take the value. Fill ${m.put.not.length > 1 ? 'them' : 'it'} by hand.` : ''; m.put.not.forEach(id => skipped.add(id)); draw(); }
  if (m.taught) go(async () => { const key = m.taught.key, r = who?.rows.find(r => r.key === key); teach = null;
    if (m.taught.path) { await api('/plugin/map', { host, field: key, selector: m.taught.path }); map = { ...map, [key]: m.taught.path }; note = `Saarathi will remember where “${r?.label}” goes on this page.`; } else note = 'That box has no name of its own, so Saarathi can not remember it. Type it by hand.';
    draw(); })();
});
await go(async () => { people = await api('/plugin/people'); await choose(sessionStorage.who || ''); tellPage({ do: 'hello' }); })();

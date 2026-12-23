// "Show me how". It helps with the customer or loan this person opens, and only that one. It never picks for them: open another and it helps with that one instead.
// A pointer glides to the next thing to click and the words say why. It never clicks: the person does. On a decision it never says which one to take.
import { $, h, api, me, visit } from '/web/kural.js';
const all = (s, r = document) => [...r.querySelectorAll(s)], seen = e => e && !e.disabled && !e.hidden && e.getClientRects().length > 0 && !e.closest('details:not([open]) > .body');
const area = () => $('#case') || $('#app') || document.body;  // the open record, never the list beside it
const button = rx => all('button,a.row', area()).find(e => seen(e) && rx.test(e.innerText));
const blank = () => all('.note input:not([type=radio]):not([type=checkbox]),.note select', area()).find(e => seen(e) && !e.value && !e.closest('.sec,.ask'));
const group = () => all('[role=radiogroup]', area()).find(seen), asking = () => all('p').some(p => p.textContent === 'Ask the customer');
let touched = null;  // the group of answers this person has really chosen from, not one that was filled in for them
const TALK = [
  [() => button(/^Confirm$/), 'Type the right value, then confirm it.'],
  [() => button(/^Use this score$/), 'Add the credit score, then click here.'],
  [() => button(/^(Tamil|Telugu|Hindi|English)\n?/) && !location.hash && button(/^(Tamil|Telugu|Hindi|English)/), 'Click the language the customer speaks best.'],
  [() => button(/^Customer said yes/), 'Click this when the customer has said yes.'],
  [() => button(/^Record the answer/), 'Read the sentence to the customer. Then record the answer here. To try it alone, use the button beside it.'],
  [() => asking() && $('[aria-label="What the customer said"]'), 'Ask the question above. Type what the customer says here, or use Listen. The form fills itself.'],
  [() => button(/^Confirm what I have checked/), 'Orange lines were heard or read, not checked. Compare each one, then confirm here.'],
  [() => all('button').some(b => /^Add the credit score$/.test(b.innerText)) && button(/^Credit score/), 'Only the credit score is missing. Click it.'],
  [() => all('button').some(b => /still to fill in$/.test(b.innerText)) && all('#app .row').find(e => seen(e) && /○$/.test(e.innerText.trim()) && !/^Credit score/.test(e.innerText)), 'This line is still empty. Click it and type the answer.'],
  [() => button(/^Send to credit manager/), 'Everything is filled in. Send it.'],
  [() => button(/heard and understood/), 'Read the terms aloud first. Click this only when the customer has understood them.'],
  [() => button(/Check the customer's identity|See what to fix/), 'This is your next job on this loan.'],
];
const WORK = [
  [() => { const r = group(); return r && touched !== r ? r : null; }, 'Your answer. Read what is written above, then choose. The guide does not choose for you.'],
  [() => { const t = all('textarea', area()).find(e => seen(e) && !e.closest('.sec')); return group() && t && !t.value ? t : null; }, 'Write a short reason, so that others can understand it later.'],
  [() => group() ? all('button.main', area()).filter(e => seen(e) && !e.closest('.turn')).at(-1) : null, 'Read it once more. This saves your answer with your name.'],
  [() => button(/^Agree and sign/), 'You are the second person. Agree only if you would sign it yourself. Otherwise send it back with a reason.'],
  [blank, 'Fill in each box from the papers in front of you. To try it out, use a practice button above.'],
  [() => all('button', area()).find(e => seen(e) && !e.dataset.done && /^(Check against policy|Check and send|Certify|Save the call|I have fixed it|Check the papers|Check and send)/.test(e.innerText)), 'When every box is filled in, click here. It is compared with the circulars.'],
  [() => button(/^(The customer (agreed|heard)|The money came in|The notice was delivered|It was taken)/), 'Tell the customer first. Then click what they answered.'],
  [() => all('.turn.me button', area()).find(seen), 'Start here.'],
  [() => all('[data-mine]', area()).find(seen), 'This part is yours. Open it.'],  // only this person's own steps, never someone else's
  [() => all('input[type=checkbox]', area()).find(e => seen(e) && !e.checked && !e.closest('.sec')), 'Tick each one when you have it in your hand.'],
  [() => button(/received, close the loan|^Release |^Received$/), 'Everything is in order. This records it.'],
];
// ---- the one customer or loan being helped: always the one this person opened
const KEY = `helping.${me.id}`, PAGES = ['/field', '/desk', '/checks', '/accounts', '/projects', '/dealers', '/requests'];  // where opening a record means choosing it
const record = () => { const id = decodeURIComponent(location.hash.slice(1)).split('/')[0]; return PAGES.includes(location.pathname) && /^[A-Z]+-/.test(id) ? id : ''; };
const get = () => { try { return JSON.parse(sessionStorage[KEY] || 'null'); } catch { return null; } }, set = x => x ? sessionStorage[KEY] = JSON.stringify(x) : sessionStorage.removeItem(KEY);
let items = [], asked = 0, dot, tip, at, watch, wait, busy = false;
async function load() { if (Date.now() - asked > 1500) { asked = Date.now(); items = (await api('/today')).items; } return items; }
const title = () => (location.hash.includes('/') && all('button', area()).find(b => b.innerText.startsWith('‹ '))?.innerText.slice(2)) || $('#case h1')?.innerText || $('#app h1')?.innerText || 'this one';
async function step() {
  if (!dot || busy) return; busy = true;
  try { await decide(); } catch { point(null); } finally { busy = false; }
}
async function decide() {
  const page = location.pathname, id = record(), here = location.pathname + location.hash;
  if (page === '/field' && $('#topbar')?.hidden && (!id || id.startsWith('S-'))) {  // a customer is sitting here now
    const who = { id: id || 'new', name: 'a new customer', to: here }; if (id) set(who);
    return show(who, TALK) || point(null, who, 'Finish this form before you start another.');
  }
  await load(); const last = get(), waiting = n => n === 1 ? '1 other is waiting for you.' : `${n} others are waiting for you.`, choose = text => [[text, () => visit('/today')]];
  if (id) {
    let job = items.find(x => x.id === id);
    const who = { id, name: job?.name || title(), about: job?.about || $('#list .row.on .soft.small')?.innerText.trim() || (last?.id === id ? last.about : ''), to: here, had: !!job || last?.id === id && last.had }; set(who);
    if (show(who, page === '/field' ? TALK : WORK)) return;
    asked = 0; await load(); job = items.find(x => x.id === id);  // something may just have been saved
    if (record() !== id) return later();  // another one was opened meanwhile
    const held = all('p[role=status]', area()).find(e => /^Still to do before/.test(e.innerText)), others = items.filter(x => x.id !== id).length, on = others ? choose('Choose who is next') : [], more = others ? waiting(others) : 'Nobody else is waiting for you.';
    if (job && held) return point(null, who, `You have done what you can for now. ${held.innerText}`, on, more);
    if (job) return $('.turn.me') ? point($('.turn.me'), who, `${job.do}. Read this page, then do it here.`) : point(null, who, `${job.do}.`, [['Show me where', () => visit(job.to)]]);
    const then = $('#case .path li.now strong')?.innerText, now = all('.turn strong').map(e => e.innerText).find(t => t.startsWith('Waiting for')) || then && !then.includes('(you)') && `Waiting for ${then}`;
    return point(null, who, `${who.had ? 'Your part is done.' : 'Nothing here needs you now.'}${now ? ` ${now.replace('Waiting for', 'It is now with')}.` : ''}`, on, more);
  }
  // nothing is open: say so and wait for this person to choose
  const open = last && (last.id.startsWith('S-') || items.some(x => x.id === last.id)) ? [[last.id.startsWith('S-') ? 'Go back to the unfinished form' : `Go back to ${last.name}`, () => visit(last.to)]] : [], list = page === '/today' || PAGES.includes(page);
  point(null, null, !items.length ? 'Nobody is waiting for you. Open any customer and I will help you with that one.' : list ? 'Click the one you want help with. I will help with that one only.' : 'Choose the customer or loan you want help with.', [...open, ...(list || !items.length ? [] : choose('See who is waiting'))], page === '/field' ? 'For a new loan, click the kind the customer wants.' : '');
}
function show(who, steps) {
  for (const [find, text] of steps) { const e = find(); if (e && seen(e)) { point(e, who, text); return true; } }
  return false;
}
function point(target, who, say = '', choices = [], after = '') {
  if (!dot) return;
  if (target !== at) { at?.classList.remove('shown'); at = target; if (at) { at.classList.add('shown'); const b = at.getBoundingClientRect(); if (b.top < 90 || b.bottom > innerHeight - 60) at.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' }); } }
  dot.hidden = !at; const key = JSON.stringify([who?.id, say, choices.map(c => c[0]), after]);
  if (tip.dataset.key !== key) { tip.dataset.key = key; tip.replaceChildren(...[who && h('p', { className: 'who' }, 'Helping with ', h('strong', {}, who.name), /^(CASE|Q)-/.test(who.id) && h('span', {}, h('br'), who.about && `${who.about}. `, who.id)), h('p', {}, say, after && ` ${after}`), ...choices.map(([t, f]) => h('button', { className: 'pick', onclick: f }, t)), h('button', { onclick: stop }, 'Stop showing me')].filter(Boolean)); }
  place();
}
function place() {
  if (!at || !dot) return; if (!at.isConnected) return void step();
  const b = at.getBoundingClientRect(), x = Math.min(b.left + Math.min(b.width * .5, 220), innerWidth - 60), y = b.top + Math.min(b.height * .62, 60);
  dot.style.transform = `translate(${x}px,${y}px)`;  // the words stay in the sidebar, where they never cover anything
}
const later = () => { clearTimeout(wait); wait = setTimeout(() => busy ? later() : step(), 250); };
const chose = e => { const r = e.target.closest?.('[role=radiogroup]'); if (r) touched = r; later(); };
export const on = () => !!dot;
export function start() {
  if (dot) return;
  dot = h('div', { id: 'dot', 'aria-hidden': 'true', hidden: true }); dot.innerHTML = '<svg viewBox="0 0 24 24" width="30" height="30"><path d="M4 2l16 10.5-7.2 1.4L9.2 21z" fill="#0066cc" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  tip = h('div', { id: 'tip', role: 'status' });
  document.body.append(dot); $('#guide').before(tip); $('#guide').style.marginTop = '10px'; localStorage.guide = '1'; $('#guide').setAttribute('aria-pressed', 'true'); $('#remind')?.remove();
  watch = new MutationObserver(ms => { if (!ms.every(m => dot?.contains(m.target) || tip?.contains(m.target) || m.target === $('#guide'))) later(); });
  watch.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['open', 'disabled', 'hidden'] });
  addEventListener('scroll', place, true); addEventListener('resize', place); addEventListener('change', chose); addEventListener('hashchange', later); later();
}
export function stop() {
  watch?.disconnect(); clearTimeout(wait); removeEventListener('scroll', place, true); removeEventListener('resize', place); removeEventListener('change', chose); removeEventListener('hashchange', later); at?.classList.remove('shown');
  dot?.remove(); tip?.remove(); dot = tip = at = null; set(null); localStorage.guide = '0'; $('#guide').style.marginTop = 'auto'; $('#guide').setAttribute('aria-pressed', 'false');
}
export const toggle = () => dot ? stop() : start();

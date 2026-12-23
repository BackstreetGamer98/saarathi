// "Show me how": a pointer that glides to the next thing to click, one step at a time, and says why. Like Venus's pointer, but it never clicks:
// the person does. On a decision it points at the choices and does not say which one to take.
import { $, h } from '/web/kural.js';
const all = (s, r = document) => [...r.querySelectorAll(s)], seen = e => e && !e.disabled && !e.hidden && e.getClientRects().length > 0 && !e.closest('details:not([open]) > .body');
const button = (rx, r = document) => all('button,a.row,a.first', r).find(e => seen(e) && rx.test(e.innerText)), blank = () => all('#case .note input:not([type=radio]):not([type=checkbox]),#case .note select').find(e => seen(e) && !e.value);
const asking = () => all('p').some(p => p.textContent === 'Ask the customer');
const chosen = r => r && all('input[type=radio]', r).some(i => i.checked);
// Each step: find the thing, or nothing if this step does not apply now. The first one found is shown.
const FIELD = [
  [() => button(/^Confirm$/), 'Type the right value, then confirm it.'],
  [() => button(/^Use this score$/), 'Add the credit score, then click here.'],
  [() => button(/^(Tamil|Telugu|Hindi|English)/), 'Click the language the customer speaks best.'],
  [() => button(/^Customer said yes/), 'Click this when the customer has said yes.'],
  [() => button(/^Record the answer/), 'Read the sentence to the customer. Then record the answer here. To try it alone, use the button beside it.'],
  [() => button(/^Send to credit manager/), 'Everything is filled in. Send it.'],
  [() => asking() && $('[aria-label="What the customer said"]'), 'Ask the question above. Type what the customer says here, or use Listen. The form fills itself.'],
  [() => button(/^Confirm what I have checked/), 'Orange lines were heard or read, not checked. Compare each one, then confirm here.'],
  [() => all('button').some(b => /^Add the credit score$/.test(b.innerText)) && button(/^Credit score/), 'Only the credit score is missing. Click it.'],
  [() => all('button').some(b => /still to fill in$/.test(b.innerText)) && all('#app .row').find(e => seen(e) && /○$/.test(e.innerText.trim()) && !/^Credit score/.test(e.innerText)), 'This line is still empty. Click it and type the answer.'],
  [() => button(/heard and understood/), 'Read the terms aloud first. Click this only when the customer has understood them.'],
  [() => button(/Check the customer's identity|See what to fix/), 'This is your next job on this loan.'],
  [() => all('.list .row .warn').map(e => e.closest('button')).find(seen), 'This loan needs you. Open it.'],
  [() => button(/^Home loan/), 'To start a new loan, click the kind the customer wants.'],
];
const WORK = [
  [() => { const r = all('#case [role=radiogroup]').find(seen); return r && !chosen(r) ? r : null; }, 'Your answer. Read what the check says above, then choose. The guide does not choose for you.'],
  [() => { const r = all('#case [role=radiogroup]').find(seen), t = $('#case textarea'); return r && seen(t) && !t.value ? t : null; }, 'Write a short reason, so that others can understand it later.'],
  [() => all('#case [role=radiogroup]').some(seen) ? all('#case button.main').filter(seen).at(-1) : null, 'Read it once more. This saves your answer with your name.'],
  [() => button(/^Agree and sign/), 'You are the second person. Agree only if you would sign it yourself. Otherwise send it back with a reason.'],
  [blank, 'Fill in each box from the papers in front of you. To try it out, use a practice button above.'],
  [() => button(/^(Check against policy|Check and send|Certify|Save the call|I have fixed it|Check the papers)/, $('#case')), 'When every box is filled in, click here. It is compared with the circulars.'],
  [() => button(/received, close the loan|^Release /, $('#case')), 'Everything is in order. This records the money.'],
  [() => all('#case .turn.me button').find(seen), 'It is your turn. Start here.'],
  [() => all('#case .list button.row').find(e => seen(e) && e.querySelector('.warn') && /To do|Not started|Not decided|Sent back/.test(e.innerText)), 'This is still open. Click it to see what is needed.'],
  [() => all('#case input[type=checkbox]').find(e => seen(e) && !e.checked), 'Tick each one when you have it in your hand.'],
  [() => !$('#case h1') && all('#list button.row').find(e => seen(e) && e.querySelector('.warn')), 'This one needs you. Open it.'],
  [() => $('#case h1') && all('#case .ask input').find(seen), 'Nothing for you to do here. You can ask anything about it.'],
  [() => all('#list button.row').find(seen), 'Nothing is waiting for you. Open any row to read it.'],
];
const STEPS = { '/today': [[() => $('a.first'), 'Start with this. It is the most urgent thing for you.'], [() => all('.side .go')[1], 'Nothing is urgent. This is your own page.']], '/field': FIELD, '/overview': [[() => all('a.row').find(seen), 'The most urgent case is at the top. Open it.']], '/ask': [[() => $('#q'), 'Type your question in your own words, then click Ask.']] };
let dot, tip, at, watch, wait;
function step() {
  if (!dot) return;
  const list = STEPS[location.pathname] || WORK; let target = null, say = '';
  for (const [find, text] of list) { const e = find(); if (e && seen(e)) { target = e; say = text; break; } }
  if (!target) { dot.hidden = tip.hidden = true; at?.classList.remove('shown'); at = null; return; }
  if (target !== at) { at?.classList.remove('shown'); at = target; at.classList.add('shown'); const b = at.getBoundingClientRect(); if (b.top < 90 || b.bottom > innerHeight - 140) at.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' }); }
  if (tip.firstChild.textContent !== say) tip.firstChild.textContent = say;
  dot.hidden = tip.hidden = false; $('#guide').style.marginTop = '10px'; place();
}
function place() {
  if (!at || !dot) return; if (!at.isConnected) return step();
  const b = at.getBoundingClientRect(), x = Math.min(b.left + Math.min(b.width * .5, 220), innerWidth - 60), y = b.top + Math.min(b.height * .62, 60);
  dot.style.transform = `translate(${x}px,${y}px)`;  // the words stay in the sidebar, where they never cover anything

}
export function start() {
  if (dot) return;
  dot = h('div', { id: 'dot', 'aria-hidden': 'true' }); dot.innerHTML = '<svg viewBox="0 0 24 24" width="30" height="30"><path d="M4 2l16 10.5-7.2 1.4L9.2 21z" fill="#0066cc" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  tip = h('div', { id: 'tip', role: 'status' }, h('p', {}, ''), h('button', { onclick: stop }, 'Stop showing me'));
  document.body.append(dot); $('#guide').before(tip); localStorage.guide = '1'; $('#guide')?.setAttribute('aria-pressed', 'true');
  watch = new MutationObserver(ms => { if (ms.every(m => dot?.contains(m.target) || tip?.contains(m.target))) return; clearTimeout(wait); wait = setTimeout(step, 250); });
  watch.observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['open', 'disabled', 'hidden'] });
  addEventListener('scroll', place, true); addEventListener('resize', place); addEventListener('change', step); setTimeout(step, 400);
}
export function stop() {
  watch?.disconnect(); removeEventListener('scroll', place, true); removeEventListener('resize', place); removeEventListener('change', step); at?.classList.remove('shown');
  dot?.remove(); tip?.remove(); dot = tip = at = null; localStorage.guide = '0'; $('#guide').style.marginTop = 'auto'; $('#guide')?.setAttribute('aria-pressed', 'false');
}
export const toggle = () => dot ? stop() : start();

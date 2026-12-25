// One gentle reminder at a time, as a question. The rules come from Venus: at most two an hour, none at night, and never while a customer is talking.
import { $, h, api, visit, me } from '/web/saarathi.js';
const GAP = 5 * 60000, key = `reminded.${me.id}`, seen = new Set();
let first = true;
const busy = () => document.hidden || localStorage.guide === '1' ||  // the guide is already helping with someone
   location.pathname === '/field' && location.hash.startsWith('#S-') || /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName) || speechSynthesis.speaking;
export async function look() {
  const hour = new Date().getHours(); let past = []; try { past = JSON.parse(localStorage[key] || '[]'); } catch {}
  const recent = past.filter(x => Date.now() - x.at < 3600000);
  if (hour >= 22 || hour < 8 || recent.length >= 2 || busy() || $('#remind')) return;
  const { items } = await api('/today'), id = x => x.id + '|' + x.do, told = x => past.some(p => p.id === id(x) && Date.now() - p.at < 86400000);
  const x = items.find(x => !told(x) && (x.late || !first && !seen.has(id(x))) && !location.href.endsWith(x.to));
  items.forEach(x => seen.add(id(x))); first = false;
  if (!x) return;
  localStorage[key] = JSON.stringify([...past.filter(p => Date.now() - p.at < 86400000), { id: id(x), at: Date.now() }]);
  const off = () => $('#remind')?.remove();
  document.body.append(h('div', { id: 'remind', role: 'status' }, h('p', {}, h('strong', {}, x.name), h('br'), `${x.do}. ${x.late ? `It has waited ${Math.round(x.hours / 24)} days.` : 'This is new.'} Open it now?`), h('div', { className: 'bar' }, h('button', { className: 'main', onclick: () => { off(); visit(x.to); } }, 'Open'), h('button', { className: 'quiet', onclick: off }, 'Later'))));
}
const run = () => look().catch(() => {});  // a reminder is never worth an error message
setTimeout(run, 4000); setInterval(run, GAP);

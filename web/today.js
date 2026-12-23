import { $, h, api, go, header, face, speak, empty } from '/web/kural.js';
const user = await header();
await go(async () => {
  const d = await api('/today'), n = d.items.length, hour = new Date().getHours(), hello = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening';
  const wait = x => x.late ? `Waiting ${Math.round(x.hours / 24)} days` : x.hours >= 1 ? `${Math.round(x.hours)} hour${Math.round(x.hours) === 1 ? '' : 's'}` : 'New';
  const low = s => s[0].toLowerCase() + s.slice(1), first = d.items[0], L = d.lately, count = (k, one, many) => L[k] ? `${L[k]} ${L[k] === 1 ? one : many}` : '';
  const line = n ? `${n} thing${n > 1 ? 's need' : ' needs'} you today.${d.late ? ` ${d.late} ${d.late > 1 ? 'have' : 'has'} waited more than two days.` : ''}` : 'Nothing needs you right now.';
  const since = [count('sent', 'loan was sent', 'loans were sent'), count('decided', 'was decided', 'were decided'), count('paid', 'was paid out', 'were paid out')].filter(Boolean).join(', ');
  $('#app').className = 'wrap'; $('#app').append(h('div', { style: 'max-width:980px' },
    h('div', { style: 'display:flex;align-items:center;gap:16px;margin:16px 0 28px' }, h('div', { style: 'flex:1' }, h('h1', { style: 'font-size:26px;letter-spacing:-.022em' }, `${hello}, ${user.name}`), h('p', { className: 'soft', style: 'font-size:15.5px;margin-top:4px' }, line)),
      h('button', { className: 'quiet', onclick: () => speak(`${hello}, ${user.name}. ${line} ${d.items.slice(0, 3).map((x, i) => `${i ? 'Then' : 'First'}, ${x.name}: ${low(x.do)}.`).join(' ')}`, 'en-IN') }, 'Read it to me')),
    first && h('a', { className: 'first', href: first.to }, h('p', { className: 'small' }, 'Start here'), h('p', { style: 'font-size:20px;line-height:1.3;font-weight:600;letter-spacing:-.015em;margin:4px 0 6px' }, first.do), h('p', {}, `${first.name}. ${first.about}. ${wait(first)}.`)),
    n > 1 && h('div', { className: 'gap' }, h('h2', {}, 'Then'), h('div', { className: 'list' }, d.items.slice(1).map(x => h('a', { className: 'row', href: x.to }, h('span', { style: 'display:flex;gap:14px;align-items:center' }, face(x.name), h('span', {}, h('strong', { style: 'font-weight:600' }, x.do), h('br'), h('span', { className: 'soft small' }, `${x.name}. ${x.about}`))), h('span', { className: 'small ' + (x.late ? 'warn' : 'soft'), style: 'white-space:nowrap' }, wait(x)))))),
    !n && empty('You are up to date', 'When something needs you, it appears here first.'),
    since && h('p', { className: 'soft gap' }, `Since yesterday, in the whole team: ${since}.`)));
})();

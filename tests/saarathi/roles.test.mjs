// Every role's screens in both practice systems: the way through the menus, and which detail goes into which box. Run by test_sidebar.py, which passes Saarathi's own field names.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { understand, match, way, choice } from '../../web/assist.js';
globalThis.window = {}; (0, eval)(fs.readFileSync(new URL('../../web/demo_screens.js', import.meta.url), 'utf8'));
const { rows, menu, names } = JSON.parse(fs.readFileSync(0, 'utf8')), parts = Object.keys(window.SCREENS), press = xs => xs.map(t => ({ id: t, text: t, link: false, off: false }));
let boxes = 0, found = 0;
for (const old of [0, 1]) for (const k of Object.keys(rows)) {
  const top = way(press(old ? ['01 NEW APPLICATION ENTRY', ...parts.map((d, i) => `0${i + 2} ${d.toUpperCase()} MENU`), '99 EXIT'] : ['New application', ...parts]), menu[k])?.text, d = parts.find(d => top?.toUpperCase().includes(d.toUpperCase())); assert.ok(d, `${k}: no way from the first menu`);
  const go = way(press(window.SCREENS[d].map((x, i) => old ? `0${i + 1} ${x[1]}` : x[0])), menu[k])?.text, s = window.SCREENS[d].find(x => go && (old ? go.endsWith(x[1]) : go === x[0])); assert.ok(s, `${k}: no way inside ${d}`);
  const f = s[3].map(([a, b, c]) => ({ id: old ? b : a, label: old ? b : a, kind: c === 'date' && !old ? 'date' : Array.isArray(c) ? 'choice' : 'text', options: Array.isArray(c) ? c : [] })), m = match(f, {}, rows[k]); boxes += f.length; found += Object.keys(m).length;
  const result = f.find(x => /decision|result|decn_cd|result_cd/i.test(x.label) && !/remark/i.test(x.label) && x.options.length); if (result && rows[k].some(r => r.key === 'result')) assert.equal(m[result.id], 'result', `${k}: ${result.label}`);
}
assert.ok(found / boxes > .9, `${found} of ${boxes}`);
const key = (k, l, more = {}) => Object.values(match([{ id: l, label: l, kind: 'text', options: [], ...more }], {}, rows[k]))[0];
assert.equal(key('debit', 'FAIL_WHY'), 'debit.why'); assert.equal(key('title', 'TTL_YRS'), 'title.years'); assert.equal(key('mortgage', 'CERSAI_DT'), 'mortgage.filed'); assert.equal(key('mortgage', 'CERSAI_NO'), 'mortgage.number');
assert.equal(key('kyc', 'PAN'), undefined);  // "was the PAN checked: yes" never goes into the box for the PAN itself

// a decision goes into a list only by what it means
const DEC = ['A APPROVED', 'M APPROVED WITH CHANGES', 'S REFER TO SENIOR', 'R REJECTED'], RES = ['C CLEAR', 'Q CLEAR WITH CONDITIONS', 'H QUERY', 'X NOT CLEAR'], as = (o, means) => choice(o, { key: 'result', value: 'x', means });
assert.deepEqual(['approve', 'changed', 'refer', 'reject'].map(m => as(DEC, m)), DEC); assert.deepEqual(['approve', 'changed', 'hold', 'reject'].map(m => as(RES, m)), RES);
assert.equal(as(['NOT CLEAR', 'QUERY'], 'approve'), null); assert.equal(as(['A APPROVED', 'R REJECTED'], 'refer'), null);  // one signature is never entered as an approval

// before the person has decided, nothing is filled for them
const S = (fields, buttons, more = {}) => ({ host: 'x', title: 'T', heads: ['Credit decision'], fields: fields.map(([label, options = []]) => ({ id: label, label, kind: options.length ? 'choice' : 'text', options, value: '', required: false, path: '', max: 0 })), press: press(buttons), wrong: [], said: [], password: false, rows: 0, ...more });
const job = { key: 'decision', name: 'Credit decision', do: 'Decide on the loan', to: '/desk#1', menu: menu.decision, names: names.decision, elsewhere: ['title', 'valuation'] }, wait = { key: 'result', label: 'Decision', value: '', sure: true, own: true, wait: true }, who = { id: '1', name: 'Asha Rao', fresh: false, job, rows: [wait] };
let u = understand(S([['Decision', DEC]], ['Next']), who); assert.equal(u.boxes[0].state, 'decide'); assert.equal(u.next.open, '/desk#1'); assert.ok(!u.boxes[0].put);
u = understand(S([], ['Asha Rao', 'Search', 'Cancel'], { heads: ['Credit decision: find the customer'] }), who); assert.equal(u.next.id, 'Asha Rao');
u = understand(S([['Years of title traced']], ['Back', 'Next'], { heads: ['Title search'] }), who); assert.ok(u.lost); assert.equal(u.next.id, 'Back');  // a page for other work
u = understand(S([['Years of title traced']], ['Back', 'Next'], { heads: ['Title search'], wrong: ['Years of title traced is required'] }), who); assert.equal(u.next.id, 'Back');  // somebody else's mistake is not this person's to put right
u = understand(S([], ['Legal', 'Credit', 'Collections'], { heads: ['My work'] }), null, {}, new Set(), new Set(), ['credit']); assert.equal(u.next.id, 'Credit');  // the pointer is on before anyone is chosen
// each job knows its own page, and never fills one that belongs to another job
const every = Object.values(window.SCREENS).flat(), home = {};
for (const k of Object.keys(rows)) for (const p of every) if (names[k].some(n => way([{ text: p[0] }], [n]) || way([{ text: p[1] }], [n]))) (home[k] ??= []).push(p);
const missed = [];
for (const k of Object.keys(rows)) for (const old of [0, 1]) for (const p of every) {
  const j = { key: k, name: k, do: '', to: '/', menu: menu[k], names: names[k], elsewhere: Object.keys(names).flatMap(x => names[x]).filter(n => !menu[k].includes(n)) };
  const u = understand(S(p[3].map(([a, b, c]) => [old ? b : a, Array.isArray(c) ? c : []]), ['Next', 'Back'], { heads: [old ? p[1] : p[0]] }), { id: '1', name: 'Asha Rao', fresh: false, job: j, rows: rows[k] });
  const mine = home[k]?.includes(p); if (mine && home[k].length === 1) assert.ok(!u.lost, `${k} does not know its page ${old ? p[1] : p[0]}`); if (!mine && !u.lost) missed.push(`${k} on ${old ? p[1] : p[0]}`);
}
assert.deepEqual(missed, []);
console.log('ok');

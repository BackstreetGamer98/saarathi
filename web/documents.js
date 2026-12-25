// A customer's documents: what was read from each one and exactly where, and whether it agrees with the form and the circulars.
// It only shows. Nothing here decides, and nothing changes a figure on the form.
import { $, h, api, toast, go, crew } from '/web/saarathi.js';
const ACCEPT = '.pdf,.docx,.xlsx,.csv,.json,.txt,.png,.jpg,.jpeg,.tif,.tiff';
const where = p => p.where || [p.page && `page ${p.page}`, p.line && `line ${p.line}`].filter(Boolean).join(', ');
const STATE = { ok: ['● Matches', 'ok'], bad: ['▲ Look at this', 'warn'], ask: ['○ Not proved yet', 'soft'], nocover: ['▲ No circular', 'warn'] };
const title = m => m.status === 'none' ? ['No documents yet', 'soft'] : m.status === 'early' ? ['Waiting for the form', 'soft'] : m.bad ? [`▲ ${m.bad} to look at`, 'warn'] : m.ask ? [`○ ${m.ask} not proved yet`, 'soft'] : ['● Everything matches', 'ok'];
const quote = t => h('p', { className: 'quote' }, `“${t}”`);
function line(r) {
  const [t, cls] = STATE[r.state];
  return h('details', { className: 'row' }, h('summary', { className: 'cols' }, h('span', {}, h('strong', { style: 'font-weight:600' }, r.what), h('br'), h('span', { className: 'soft small' }, r.says)), h('span', { className: 'soft' }, r.form || '–'), h('strong', { style: 'font-weight:600' }, r.paper || '–'), h('span', { className: 'soft' }, r.limit ? r.limit[0].toUpperCase() + r.limit.slice(1) : '–'), h('span', { className: 'chip ' + cls, style: 'white-space:nowrap' }, t)),
    h('div', { className: 'proof' },
      h('div', {}, h('h3', {}, 'The document says'), r.proof.length ? r.proof.map(p => h('div', { style: 'margin-bottom:12px' }, p.words && quote(p.words), h('p', { className: 'soft small' }, [p.file, where(p)].filter(Boolean).join(', ')), p.note && h('p', { className: 'small' }, p.note), p.form && p.form !== p.value && h('p', { className: 'small warn' }, `Read as ${p.value}. The form says ${p.form}.`), p.photo && h('p', { className: 'small ' + (p.unsure ? 'warn' : 'soft') }, p.unsure ? '▲ Read from an unclear photo. Compare it with the paper.' : 'Read from a photo.'))) : h('p', { className: 'soft' }, r.form ? `No document needed. The form says ${r.form}.` : 'Nothing yet.')),
      h('div', {}, h('h3', {}, 'The circular says'), r.cite ? [quote(r.cite.rule), h('p', { className: 'small' }, h('a', { href: '/ask#' + encodeURIComponent(r.cite.circular) }, r.cite.circular), h('span', { className: 'soft' }, [`, ${r.cite.title}`, r.cite.clause && `, ${r.cite.clause}`, r.cite.sentence && `, sentence ${r.cite.sentence}`].filter(Boolean).join(''))), !r.cite.checked && h('p', { className: 'small warn' }, 'This quote could not be compared with the circular just now.')] : h('p', { className: 'soft' }, r.key.startsWith('form_') ? 'No circular is about this. The form and the document should simply agree.' : 'No circular could be shown for this.'))));
}
export function policyMatch(m) {
  if (m.status === 'none') return h('p', { className: 'note soft' }, 'When documents are added, every limit and every paper the circulars ask for is compared with them here.');
  if (m.status === 'early') return h('p', { className: 'note soft' }, 'The limits depend on the loan. Fill in the first lines of the form, such as the loan needed, and the documents are compared at once.');
  const good = m.rows.filter(r => r.state === 'ok'), rest = m.rows.filter(r => r.state !== 'ok');
  return h('div', { className: 'stack' }, m.source === 'backup' && h('p', { className: 'note bad' }, 'The policy service is not answering, so there are no circulars to compare with. This is not a pass.'),
    m.others.map(o => h('p', { className: 'note warn' }, `▲ ${o.file} is in another name: ${o.name}. Its figures were not used.`)),
    m.rows.length > 0 && h('div', { className: 'list' }, h('p', { className: 'cols' }, ['Check', 'Form', 'Documents', 'Circular', 'Result'].map(t => h('span', {}, t))), [...rest, ...good].map(line)));
}
// `use` has: base (address the files go to), set (address of the practice documents), done(reply) to show the new state. Without it the list can only be read.
export function documents(E, user, use) {
  const who = id => crew.find(u => u.id === id)?.name || id;
  const card = d => h('details', { className: 'row' }, h('summary', {}, h('span', {}, d.label, d.whose === 'co-applicant' && ' (co-applicant)', h('br'), h('span', { className: 'soft small' }, d.name + (d.photo ? ', a photo' : ''))), h('span', { className: d.whose === 'other' ? 'chip warn' : 'soft small', style: 'white-space:nowrap' }, d.whose === 'other' ? '▲ Another name' : d.found.length ? `${d.found.length} fact${d.found.length > 1 ? 's' : ''} read` : 'Nothing read')),
    h('div', { style: 'margin-top:10px' }, d.found.length ? h('table', { className: 'facts' }, h('tbody', {}, d.found.map(f => h('tr', {}, h('td', {}, f.what), h('td', {}, h('strong', {}, f.value), f.unsure && h('span', { className: 'warn small' }, h('br'), '▲ Unclear, compare it')), h('td', { className: 'soft small' }, where(f), f.words && [where(f) && h('br'), `“${f.words}”`], f.note && h('span', {}, h('br'), f.note)))))) : h('p', { className: 'soft small' }, 'The kind of paper was recognised, but no figure on it could be read. Look at it yourself.'),
      use && use.remove !== false && h('button', { className: 'small', style: 'padding-left:0', onclick: go(async () => { use.done(await api(`${use.base}/${d.id}`, undefined, 'DELETE')); toast('Removed.'); }) }, 'Remove this document')));
  const odd = E.facts.filter(f => !f.ok), box = h('div', { className: 'stack' });
  if (use) {
    const send = go(async files => {
      const say = zone.firstChild, before = say.textContent; let reply, read = 0; zone.setAttribute('aria-busy', 'true');
      try { for (const x of files) { say.textContent = `Reading ${x.name}`; const f = new FormData(); f.append('paper', x); try { reply = await api(use.base, f); read++; } catch (e) { e.message = `${x.name}: ${e.message}`; throw e; } } }
      finally { zone.removeAttribute('aria-busy'); say.textContent = before; if (reply) { use.done(reply); toast(read === 1 ? `Read as: ${reply.kind.toLowerCase()}. It is compared with the form and the circulars.` : `${read} documents were read and compared.`); } }
    });
    const file = h('input', { type: 'file', accept: ACCEPT, multiple: true, hidden: true, onchange: () => file.files.length && send([...file.files]) });
    const zone = h('button', { className: 'drop', type: 'button', onclick: () => file.click(), ondragover: e => { e.preventDefault(); zone.classList.add('over'); }, ondragleave: () => zone.classList.remove('over'), ondrop: e => { e.preventDefault(); zone.classList.remove('over'); send([...e.dataTransfer.files]); } },
      h('strong', {}, 'Add documents'), h('span', {}, 'Drop files here or click. PDF, Word, Excel, or a photo.'));
    const set = good => go(async e => { const b = e.target, was = b.textContent; b.disabled = true; b.textContent = 'Reading them'; try { use.done(await api(`${use.set}?good=${good}`, {})); } finally { b.disabled = false; b.textContent = was; } });
    box.append(zone, file, h('div', { className: 'bar' }, h('button', { className: 'quiet', onclick: set(true) }, 'Practice documents'), h('button', { className: 'quiet', onclick: set(false) }, 'Practice set with problems')));
  }
  box.append(...[E.removed.length > 0 && h('div', { className: 'note' }, E.removed.map(x => h('p', { className: x.against.length ? 'warn' : 'soft' }, `${who(x.by)} removed ${x.name} after the loan was sent.`, x.against.length > 0 && ` It was against policy (${x.against.join(', ')}), so two people must still sign.`))), odd.length > 0 && h('p', { className: 'note warn' }, '▲ ' + odd.map(f => `${f.what}: ${f.value}`).join('. ')), E.documents.length > 0 && h('div', { className: 'list' }, E.documents.map(card)), !use && !E.documents.length && h('p', { className: 'note soft' }, 'No documents were added.'),
    use && h('p', { className: 'soft small' }, 'Read on this computer. Only the figures and the lines they came from are kept, not the file. ID and account numbers are hidden.')].filter(Boolean));
  return box;
}
const DONE = ['released', 'rejected', 'building'];
// Both parts together, for the page of a loan that was sent.
export function documentPart(c, user, done) {
  const may = !DONE.includes(c.stage) && ['officer', 'credit', 'cpc', 'legal', 'technical'].includes(user.role), [t, cls] = title(c.match), id = c.case_id;
  const n = c.evidence.documents.length;
  return h('section', { id: 'documents', style: 'margin-bottom:32px' }, h('div', { className: 'bar', style: 'justify-content:space-between;margin-bottom:12px' }, h('h2', { style: 'margin:0' }, 'Documents against policy'), h('span', { className: 'chip ' + cls }, t)),
    h('div', { className: 'stack' }, policyMatch(c.match), h('details', { className: 'sec', style: 'margin:0', open: !n && may }, h('summary', {}, 'Documents', h('span', { className: 'soft' }, n ? String(n) : 'None yet')), h('div', { className: 'body' }, documents(c.evidence, user, may && { base: `/cases/${id}/documents`, set: `/cases/${id}/practice-documents`, remove: user.role !== 'credit', done: r => done(r.case || r) })))));
}
export { title as matchTitle };

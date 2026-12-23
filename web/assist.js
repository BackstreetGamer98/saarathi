// Understands one screen of another application from its labels, and works out the next step in plain words. Only reading and thinking: no page is touched here.
// `screen` comes from plugin.js. `who` is the customer: { name, fresh, rows: [{ key, label, value, sure }] }. It works by rules on this computer, with no AI model.
export const plain = t => String(t ?? '').toLowerCase().replace(/[_*:./()\-#?|]+/g, ' ').replace(/\s+/g, ' ').trim();
const tidy = v => String(v ?? '').toLowerCase().replace(/[₹,\s]|\brs\b\.?|\.0+$/g, '');
const NOT_THEM = /\b(co ?app|co ?borrower|father|mother|spouse|guarantor|nominee|reference|dealer|branch|bank|employer|company|officer|user|login)/;

const KNOWN = [  // a value Saarathi holds: key, how it is written on other systems, what it is
  ['joint_income', /\b(co ?app\w*|joint|spouse).{0,14}inc/, 'What the co-applicant earns in a month.'],
  ['applicant_name', /\b(appl\w*|cust\w*|borr\w*|client|party|full|first|legal) (nm|name)\b|name of (the )?(applicant|customer|borrower)|full name|^(nm|name)$/, "The customer's full name, as on the identity paper."],
  ['case_id', /\b(case|appl\w*|ref\w*|lead) (no|number|id|ref)\b/, "Saarathi's number for this loan, so that both systems can be matched."],
  ['loan', /\b(loan|prod\w*|scheme) ?(type|typ|cd|code|name|prod\w*)\b|^product$|^loan$|^scheme$/, 'What kind of loan it is.'],
  ['condition', /\bnew (or|\/)? ?used\b|\bcondition\b|\bnew used\b/, 'Whether the vehicle is new or used.'],
  ['vehicle_year', /\b(model|mfg|manufactur\w*|make) ?(yr|year)\b|year of (mfg|manufactur\w*)/, 'The year the vehicle was made. It is on the registration certificate.'],
  ['vehicle', /\b(vehicle|veh|asset|ast|machine) ?(type|typ|category|cat|class)\b|^vehicle$|^machine$/, 'What is being bought.'],
  ['property_kind', /\b(property|prop) ?(type|typ|kind)\b/, 'House, flat, shop and so on.'],
  ['work_cost', /\b(cost|estimate).{0,8}(work|construction|repair)|\best\w* cost\b/, 'What the building work will cost.'],
  ['old_balance', /\b(outstanding|balance|bal|os) ?(amt|amount|loan|principal)?\b(?!.*(min|avg|average|month))/, 'What is still owed on the present loan.'],
  ['asset_value', /\b(asset|ast|vehicle|veh|property|prop|machine|market|on ?road)\b.{0,12}\b(val|value|price|prc|cost)\b|\bvaluation\b/, 'What the property or vehicle is worth.'],
  ['yearly_sales', /\bturnover\b|\b(yearly|annual|yr|ann) (sales|sls)\b/, 'What the business sells in a year.'],
  ['loan_amount', /\b(loan|ln|fin\w*) ?(amt|amount)\b|amount (requested|needed|required|applied)|\breq\w* (amt|amount)\b|loan needed/, 'How much the customer is asking for.'],
  ['tenure_months', /\btenure\b|\btenor\b|\b(loan|repay\w*) (period|term)\b|\bno of (emi|inst\w*|months)\b/, 'How many months the loan runs.'],
  ['existing_emi', /\b(emi|obl|oblig\w*)\b/, 'The EMIs the customer already pays each month, on every loan together.'],
  ['monthly_income', /\b(monthly|mth|mon|net|gross)?\b.{0,8}\b(inc|income|salary|sal)\b/, 'What the customer earns in a month.'],
  ['experience_years', /\b(exp|experience)\b|\b(biz|bus|business) ?(yrs|years|vintage)\b|years in business/, 'How long the business has run.'],
  ['land_acres', /\bacres?\b|\bland (area|size|hold\w*)\b/, 'How much farm land the customer has.'],
  ['age_years', /^age\b|\bage (yrs|years)\b|\bcustomer s age\b|\bapplicant age\b/, "The customer's age in full years."],
  ['work', /\boccup\w*\b|\boccp\b|\bemployment (type|typ)\b|\bprofession\b|\bnature of work\b/, 'How the customer earns: a salary, a business or farming.'],
  ['business_kind', /\b(business|industry|biz) ?(type|typ|kind|nature)\b/, 'What kind of business it is.'],
  ['owns_home', /\b(other|another|owns).{0,12}(home|house|property)\b/, 'Whether the customer has another home.'],
  ['purpose', /\bpurpose\b|\bend use\b/, 'What the money is for.'],
  ['credit_score', /\bcibil\b|\bbureau\b|\bcredit score\b/, 'The score from the credit report.'],
  ['ltv', /\bltv\b|\bloan to value\b/, 'The loan as a share of the value.'],
];
const NAMES = { joint_income: "Co-applicant's monthly income", applicant_name: 'Customer name', case_id: 'Case number', loan: 'Kind of loan', condition: 'New or used', vehicle_year: 'Year made', vehicle: 'Vehicle', property_kind: 'Property', work_cost: 'Cost of the work', old_balance: 'Loan balance now', asset_value: 'Value', yearly_sales: 'Yearly sales', loan_amount: 'Loan needed', tenure_months: 'Repay over (months)', existing_emi: 'EMIs paid now', monthly_income: 'Monthly income', experience_years: 'Years in business', land_acres: 'Farm land (acres)', age_years: "Customer's age", work: 'Type of work', business_kind: 'Kind of business', owns_home: 'Owns another home', purpose: 'What the money is for', credit_score: 'Credit score', ltv: 'Loan to value' };
const OTHER = [  // things Saarathi does not keep: what they are, where to find them, and what they must look like
  [/\bpan\b/, 'PAN number', 'It is on the PAN card: five letters, four numbers, one letter.', /^[a-z]{5}\d{4}[a-z]$/i, 'ABCDE1234F'],
  [/\baadha?a?r\b|\buid(ai)?\b/, 'Aadhaar number', 'Twelve numbers on the Aadhaar card. Follow your office rules before you type it.', /^\d{4} ?\d{4} ?\d{4}$/, 'twelve numbers'],
  [/\b(mob\w*|phone|ph|cell|contact|tel\w*) ?(no|num\w*)?\b/, 'Mobile number', "The customer's ten-number mobile. Read it back to them.", /^(\+?91[ -]?)?[6-9]\d{4} ?\d{5}$/, 'ten numbers'],
  [/\be ?mail\b/, 'Email address', 'Ask the customer to spell it.', /^\S+@\S+\.\S+$/, 'name@example.com'],
  [/\b(dob|date of birth|birth dt|birth date)\b/, 'Date of birth', 'It is on the identity paper.', null, ''],
  [/\bpin ?(cd|code)?\b|\bpostal\b|\bzip\b/, 'PIN code', 'The six numbers at the end of the address.', /^\d{3} ?\d{3}$/, 'six numbers'],
  [/\bifsc\b/, 'IFSC code of the bank', 'It is on the cheque: four letters, a zero, six more.', /^[a-z]{4}0[a-z0-9]{6}$/i, 'ABCD0123456'],
  [/\b(ac|a c|acct|account) ?(no|num\w*)\b/, 'Bank account number', "Copy it from the customer's cheque or passbook.", /^\d{8,18}$/, '8 to 18 numbers'],
  [/\b(br|branch) ?(cd|code|name|nm)?\b/, 'Your branch', 'The code of your own office. Ask your manager if you do not know it.', null, ''],
  [/\bfather\b|\bspouse\b|\bhusband\b/, "Father's or husband's or wife's name", 'It is on the identity paper.', null, ''], [/\bnominee\b/, 'Nominee', 'The person the customer names for the insurance.', null, ''],
  [/\bguarantor\b/, 'Guarantor', 'Someone who promises to pay if the customer can not. Leave it if there is none.', null, ''], [/\baddr\w*\b|\bstreet\b|\bcity\b|\btown\b|\bstate\b|\bdistrict\b/, 'Address', 'As on the address proof, not older than the circulars allow.', null, ''],
  [/\b(gender|sex)\b/, 'Gender', 'As on the identity paper.', null, ''], [/\bmarital\b/, 'Married or not', 'Ask the customer.', null, ''], [/\b(remark|comment|note)s?\b/, 'Remarks', 'Write only what helps the next person. It can be left empty.', null, ''],
  [/\b(user|login|emp\w*|officer|staff) ?(id|code|cd|name|no)\b/, 'Your own staff code', 'Type it yourself.', null, ''], [/\bdate\b|\bdt\b/, 'A date', 'Check on the paper which date is meant.', null, ''],
];
const HAVE = { loan: { 'home loan': ['hl', 'housing'], 'commercial vehicle loan': ['cv'], 'car loan': ['auto', 'car'], 'loan against property': ['lap'], 'working capital loan': ['wc'], 'tractor loan': ['tractor'], 'construction equipment loan': ['ce', 'equipment'] }, work: { salaried: ['sal', 'service'], business: ['self employed', 'selfemp', 'biz'], farming: ['agri', 'farmer'] } };

// The option of a list that means this value: the same words first, then one inside the other, then a known short form.
export function option(options, value, key) {
  const v = plain(value), list = options.map(o => [o, plain(o)]), short = HAVE[key]?.[v] || Object.entries(HAVE[key] || {}).find(([k]) => k.startsWith(v) || v.startsWith(k))?.[1] || [];
  const one = f => { const hit = list.filter(([, p]) => p && f(p)); return hit.length === 1 ? hit[0][0] : null; };
  return one(p => p === v) || one(p => ` ${p} `.includes(` ${v} `)) || one(p => ` ${v} `.includes(` ${p} `)) || one(p => short.some(s => ` ${p} `.includes(` ${s} `))) || null;
}
const same = (now, value, f, key) => tidy(now) === tidy(value) || f.options.length > 0 && option(f.options, value, key) === now;

// Which value belongs in which box. Two boxes that could both be the same thing are left for the person to teach.
export function match(fields, map = {}) {
  const out = {}, taken = {};
  for (const [key, path] of Object.entries(map)) { const f = path && fields.find(f => f.path === path); if (f) { out[f.id] = key; taken[key] = true; } }
  const want = {};
  for (const f of fields) if (!out[f.id] && f.kind !== 'search') { const l = plain(f.label), hit = KNOWN.find(([key, rx]) => !taken[key] && rx.test(l) && (key === 'joint_income' || !NOT_THEM.test(l))); if (hit) (want[hit[0]] ??= []).push(f); }
  for (const [key, fs] of Object.entries(want)) if (fs.length === 1) out[fs[0].id] = key;
  return out;
}

const GO = /^(>+ ?)?(next|continue|proceed|go to|f\d+ ?=? ?next|step \d|save (and|&) (next|continue))/i, SAVE = /\b(save|submit|create|register|confirm|finish|update|post)\b/i, AWAY = /\b(cancel|delete|remove|reset|clear|back|previous|log ?out|sign ?out|exit|close|print|help|home)\b/i;
const NEW = /\b(new|add|create|start|origination|fresh)\b.*\b(appl\w*|loan|case|customer|entry|proposal|lead|file)\b|\b(appl\w*|loan|proposal) entry\b|\bnew\b/i, FIND = /\b(search|find|enquir\w*|inquir\w*|modify|open|pending|list|view|existing)\b/i;
const say = n => n === 1 ? '1 box' : `${n} boxes`;

export function understand(screen, who, map = {}, skipped = new Set(), changed = new Set()) {  // `changed`: boxes altered since the page last complained
  const name = screen.heads.find(h => plain(h).length > 2) || screen.title || 'This page', finds = screen.fields.filter(f => f.kind === 'search' || /\b(search|find|filter|look ?up)\b/.test(plain(f.label))), fields = screen.fields.filter(f => !finds.includes(f)), keys = match(fields, map), rows = Object.fromEntries((who?.rows || []).map(r => [r.key, r]));
  const boxes = fields.map(f => {
    const key = keys[f.id], l = plain(f.label), row = key && rows[key], other = !key && OTHER.find(([rx]) => rx.test(l)), b = { id: f.id, path: f.path, on: f.label || 'A box with no name', key: key || '', now: f.value, kind: f.kind, needed: f.required };
    b.name = row?.label || NAMES[key] || other?.[1] || f.label || 'A box with no name'; b.help = key ? KNOWN.find(k => k[0] === key)[2] : other?.[2] || '';
    if (skipped.has(f.id)) return { ...b, state: 'skipped' };
    if (row?.value) {
      b.value = row.value; b.put = f.options.length ? option(f.options, row.value, key) : row.value;
      if (f.value && same(f.value, row.value, f, key)) return { ...b, state: 'ok' };
      if (!row.sure) return { ...b, state: f.value ? 'differs' : 'confirm', put: null };
      if (f.options.length && !b.put) return { ...b, state: f.value ? 'typed' : 'choose' };
      if (f.max && String(b.put).length > f.max) return { ...b, state: f.value ? 'typed' : 'long', max: f.max };
      return { ...b, state: f.value ? 'differs' : 'fill' };
    }
    if (f.value) return { ...b, state: other?.[3] && !other[3].test(f.value.trim()) ? 'wrong' : 'typed', like: other?.[4] };
    return { ...b, state: 'ask', like: other?.[4] || '' };
  });
  const press = screen.press.filter(p => !AWAY.test(p.text)), ahead = press.find(p => GO.test(p.text)), save = press.find(p => SAVE.test(p.text) && !p.link) || press.find(p => SAVE.test(p.text)), start = press.find(p => NEW.test(p.text)), look = press.find(p => FIND.test(p.text));
  const done = boxes.filter(b => ['ok', 'typed', 'skipped'].includes(b.state)).length, saved = screen.said.find(t => /\b(saved|success\w*|submitted|created|recorded|thank you|ref\w* (no|number)?)\b/i.test(t));
  const kind = screen.password ? 'login' : boxes.length ? 'form' : saved ? 'saved' : finds.length || screen.rows > 6 ? 'find' : save || ahead ? 'review' : press.length ? 'menu' : 'read';
  const about = [boxes.some(b => ['applicant_name', 'age_years', 'work', 'monthly_income'].includes(b.key)) && 'the customer', boxes.some(b => ['loan_amount', 'tenure_months', 'loan'].includes(b.key)) && 'the loan', boxes.some(b => ['asset_value', 'vehicle', 'property_kind', 'vehicle_year'].includes(b.key)) && 'what is being bought'].filter(Boolean);
  const what = { login: 'This is the sign-in page of the other system. Sign in yourself: Saarathi never sees or types a password.', form: `This page takes details${about.length ? ' about ' + (about.length > 1 ? about.slice(0, -1).join(', ') + ' and ' + about.at(-1) : about[0]) : ''}. It has ${say(boxes.length)}, and ${done === boxes.length ? 'all are done' : `${done} ${done === 1 ? 'is' : 'are'} done`}.`,
    saved: 'The other system says it is saved.', find: 'This page is for finding a customer or a file.', review: 'This page shows what was entered. Nothing has to be filled in here.', menu: `This is a menu with ${screen.press.length} choices.`, read: 'There is nothing to fill in or click on this page.' }[kind];
  return { name, kind, what, boxes, done, saved, wrong: screen.wrong, next: next() };

  function culprit() {  // the box the page is complaining about
    return boxes.find(b => b.state === 'wrong') || boxes.find(b => screen.fields.find(f => f.id === b.id)?.bad) || boxes.find(b => screen.wrong.some(w => plain(w).includes(plain(b.on)) && plain(b.on).length > 2)) || boxes.find(b => b.needed && !b.now);
  }
  function next() {
    const step = (say_, why, more = {}) => ({ say: say_, why, ...more }), at = s => boxes.find(b => b.state === s);
    if (kind === 'login') return step('Sign in to the other system', 'Come back here when you are in. I will follow you.');
    const named = screen.wrong.length ? culprit() : null, mended = named && changed.has(named.id) && ['ok', 'typed'].includes(named.state);
    if (screen.wrong.length && !mended) {
      const b = named;
      return step(b ? `Put this right: ${b.name}` : 'The page found a mistake', `The page says: “${screen.wrong[0]}”` + (b?.like ? ` It should look like ${b.like}.` : ''), { box: b, id: b?.id });
    }
    if (saved && !boxes.some(b => ['fill', 'differs', 'wrong'].includes(b.state))) return step('Saved in the other system', `The page says: “${saved}” Write down the number if there is one.`, { over: true });
    if (kind === 'menu' || kind === 'find' && !finds.length) { const p = who?.fresh === false ? look || start : start || look; return p ? step(`Click “${p.text}”`, who ? `It leads to where ${who.name}'s details go.` : 'It looks like the way to start a new application.', { id: p.id, button: p.text }) : step('Choose where to go', 'I could not tell which choice is right. Look for new application, or for the list of customers.'); }
    if (kind === 'find') return who?.fresh && start ? step(`Click “${start.text}”`, 'This customer is new, so there is nothing to find yet.', { id: start.id, button: start.text }) : step('Look for the customer', who ? `Type ${who.name}, then search. If nothing is found, start a new application.` : 'Type the name or number, then search.', { id: finds[0].id, box: { id: finds[0].id, state: 'fill', put: who && !finds[0].value ? who.name : null, name: 'Search' } });
    if (!who && boxes.length) return step('Choose the customer', 'Pick one above, or start a new customer. Then I can fill the boxes I know.', { choose: true });
    const b = boxes.find(b => ['wrong', 'differs', 'fill', 'confirm', 'choose', 'long', 'ask'].includes(b.state));
    if (b) { const has = { wrong: ['Check', `This does not look right. It should look like ${b.like}.`], differs: ['Compare', `The page says ${b.now}. Saarathi has ${b.value}. Find out which is right${b.put ? '' : ', and confirm it in Saarathi'}.`], fill: ['Fill in', b.help], confirm: ['Confirm in Saarathi first', `Saarathi heard or read ${b.value}, but nobody has confirmed it. It is not typed until then.`], choose: ['Choose', `None of the choices is exactly “${b.value}”. Pick the nearest one yourself.`], long: ['Shorten', `This box takes ${b.max} letters. Saarathi has “${b.value}”. Type a shorter form.`], ask: [b.needed ? 'Type in' : 'Type in, if it is needed', `${b.help || 'Saarathi does not have this. Ask the customer or look at the papers.'}${b.like ? ` It looks like ${b.like}.` : ''}`] }[b.state]; return step(`${has[0]}: ${b.name}`, has[1], { box: b, id: b.id }); }
    const p = ahead || save; if (p?.off) return step(`“${p.text}” is not ready yet`, 'The page is still waiting for something. Look for an empty box or a mark in red.', { id: p.id });
    if (ahead) return step(mended ? `Click “${ahead.text}” again` : `Look once more, then click “${ahead.text}”`, mended ? `You changed ${named.name}. The old message goes when the page checks again.` : 'Every box on this page is done. I will carry on with you on the next one.', { id: ahead.id, button: ahead.text });
    if (save) return step(`Read it all once, then click “${save.text}” yourself`, 'This saves it in the other system. Saarathi never presses it for you.', { id: save.id, button: save.text });
    return step('This page is done', 'Go on in the other system. I will follow you.');
  }
}

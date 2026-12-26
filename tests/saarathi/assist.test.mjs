// The guide's understanding of other systems' screens. Run by test_sidebar.py.
import assert from 'node:assert/strict';
import { understand, match, option } from '../../web/assist.js';
const F = (label, more = {}) => ({ id: label, label, kind: 'text', required: false, bad: false, value: '', max: 0, path: '#' + label, options: [], ...more });
const S = (fields = [], press = [], more = {}) => ({ host: 'x/y', title: 'T', heads: ['Loan entry'], fields, press: press.map(t => ({ id: t, text: t, link: false, off: false })), wrong: [], said: [], password: false, rows: 0, ...more });
const R = (key, value, sure = true) => ({ key, label: key, value, sure });
const WHO = { name: 'Asha Rao', fresh: true, rows: [R('applicant_name', 'Asha Rao'), R('loan', 'Home loan'), R('loan_amount', '4500000'), R('tenure_months', '240'), R('monthly_income', '100000'), R('joint_income', '40000'), R('existing_emi', '10000'), R('age_years', '35'), R('work', 'Salaried'), R('asset_value', '6000000'), R('credit_score', '775'), R('case_id', 'CASE-1')] };
const key = l => Object.values(match([F(l)]))[0];

// labels on old and new systems
for (const [k, ls] of Object.entries({
  applicant_name: ['APPL_NM', 'Name of the applicant *', 'Customer Name', 'CUST-NAME', 'Full name', 'Borrower name:'], loan_amount: ['LN_AMT', 'Loan amount (Rs.)', 'Amount requested', 'REQ_AMT'], tenure_months: ['TENURE', 'Tenure in months', 'Loan period'], monthly_income: ['MTH_INC', 'Monthly income', 'Net salary'],
  existing_emi: ['EMI_OBL', 'Existing EMI', 'Monthly obligations'], asset_value: ['AST_VAL', 'Property or vehicle value', 'Market value', 'On-road price'], credit_score: ['CIBIL', 'CIBIL score', 'Bureau score'], loan: ['PROD_CD', 'Loan type', 'Product'], age_years: ['AGE', 'Age (years)'], work: ['OCCP_CD', 'Occupation'], vehicle_year: ['MFG_YR', 'Model year'], joint_income: ['Co-applicant income', 'CO_APPL_INC'], experience_years: ['BIZ_YRS'],
})) for (const l of ls) assert.equal(key(l), k, l);
for (const l of ["Father's name", 'Branch name', 'Bank name', 'Co-applicant name', 'Guarantor name', 'Nominee name', 'User name', 'Dealer name', 'PAN_NO', 'Remarks', 'Vintage wine', 'Page']) assert.equal(key(l), undefined, l);
assert.deepEqual(match([F('Customer name'), F('Applicant name')]), {});  // two could be it: never guess
assert.deepEqual(match([F('X1'), F('Customer name')], { applicant_name: '#X1' }), { X1: 'applicant_name' });  // what the person taught comes first

// lists
assert.equal(option(['HL HOME LOAN', 'LP LOAN AGAINST PROPERTY', 'CL CAR LOAN'], 'Home loan', 'loan'), 'HL HOME LOAN'); assert.equal(option(['HL', 'LAP', 'CV'], 'Home loan', 'loan'), 'HL'); assert.equal(option(['SAL SALARIED', 'BUS BUSINESS'], 'Salaried', 'work'), 'SAL SALARIED');
assert.equal(option(['Truck', 'Mini truck'], 'Truck', 'vehicle'), 'Truck'); assert.equal(option(['Gold', 'Silver'], 'Home loan', 'loan'), null);

const go = (s, who = WHO, map, skip) => understand(s, who, map, skip);
// every kind of screen, and the one next step
let u = go(S([], ['01 NEW APPLICATION ENTRY', '02 ENQUIRY', '99 EXIT'])); assert.equal(u.kind, 'menu'); assert.equal(u.next.id, '01 NEW APPLICATION ENTRY');
u = go(S([F('User')], ['Sign in'], { password: true })); assert.equal(u.kind, 'login'); assert.ok(!u.next.box && /yourself|Sign in/.test(u.what));
u = go(S([F('APPL_NM', { max: 30 }), F('PAN_NO', { required: true }), F('MTH_INC')], ['F8=NEXT', 'F3=EXIT'])); assert.equal(u.kind, 'form'); assert.deepEqual(u.boxes.map(b => b.state), ['fill', 'ask', 'fill']); assert.equal(u.next.id, 'APPL_NM'); assert.equal(u.boxes[0].put, 'Asha Rao'); assert.match(u.what, /about the customer.*3 boxes/);
u = go(S([F('APPL_NM', { value: 'ASHA  RAO'.replace('  ', ' ') }), F('PAN_NO', { required: true }), F('MTH_INC', { value: '1,00,000.00' })], ['F8=NEXT'])); assert.deepEqual(u.boxes.map(b => b.state), ['ok', 'ask', 'ok']); assert.match(u.next.say, /PAN number/); assert.match(u.next.why, /ABCDE1234F/);
u = go(S([F('PAN_NO', { value: 'ABC' })], ['F8=NEXT'])); assert.equal(u.boxes[0].state, 'wrong'); assert.equal(u.next.id, 'PAN_NO');
u = go(S([F('LN_AMT', { value: '900000' })], ['Next'])); assert.equal(u.boxes[0].state, 'differs'); assert.match(u.next.why, /900000.*4500000/);
u = go(S([F('LN_AMT', { value: '4500000' })], ['Cancel', 'Next'])); assert.equal(u.next.id, 'Next'); assert.ok(!u.next.box);
u = go(S([], ['Back', 'Submit application'])); assert.equal(u.kind, 'review'); assert.match(u.next.say, /yourself/); assert.equal(u.next.id, 'Submit application');
u = go(S([], ['Back to my work'], { said: ['Application saved. Reference number 20417.'] })); assert.ok(u.next.over);
u = go(S([F('APPL_NM', { value: 'Asha Rao' }), F('MOB_NO', { value: '98' })], ['Next'], { wrong: ['ERR 012 MOB_NO MUST BE 10 DIGITS'] })); assert.equal(u.next.id, 'MOB_NO'); assert.match(u.next.why, /ERR 012/);
u = go(S([F('MOB_NO', { value: '9876543210' }), F('CITY', { value: 'Salem' })], ['Next'], { wrong: ['CITY NOT FOUND'] })); assert.equal(u.next.id, 'CITY');  // the box the message names
u = understand(S([F('MOB_NO', { value: '9876543210' })], ['Next'], { wrong: ['MOB_NO MUST BE 10 DIGITS'] }), WHO, {}, new Set(), new Set(['MOB_NO'])); assert.match(u.next.say, /again/); assert.equal(u.next.id, 'Next');  // put right, although the old message is still there
u = understand(S([F('MOB_NO', { value: '98' })], ['Next'], { wrong: ['MOB_NO MUST BE 10 DIGITS'] }), WHO, {}, new Set(), new Set(['MOB_NO'])); assert.equal(u.next.id, 'MOB_NO');
// values nobody confirmed are never typed
u = go(S([F('MTH_INC')], ['Next']), { ...WHO, rows: [R('monthly_income', '88000', false)] }); assert.equal(u.boxes[0].state, 'confirm'); assert.equal(u.boxes[0].put, null);
// too long, no such choice, left out, nobody chosen, a button that is not ready
assert.equal(go(S([F('APPL_NM', { max: 5 })])).boxes[0].state, 'long'); assert.equal(go(S([F('Loan type', { options: ['Gold', 'Silver'], kind: 'choice' })])).boxes[0].state, 'choose');
assert.equal(go(S([F('PAN_NO')], ['Next']), WHO, {}, new Set(['PAN_NO'])).next.id, 'Next'); assert.ok(go(S([F('APPL_NM')]), null).next.choose);
u = go({ ...S([]), press: [{ id: 'n', text: 'Next', link: false, off: true }] }); assert.match(u.next.say, /not ready/);
// it never points at a way to delete, cancel or leave
u = go(S([], ['Delete', 'Reset', 'Logout'])); assert.ok(!u.next.id);
u = go(S([F('PROD_CD'), F('QX7')]), null); assert.deepEqual(u.boxes.map(b => b.name), ['Kind of loan', 'QX7']);  // plain names even with nobody chosen, and an unknown label is shown as it is
// the box a person clicks comes before the next one in line, and the button fills that box
u = understand(S([F('APPL_NM'), F('LN_AMT')], ['Next']), WHO, {}, new Set(), new Set(), [], 'LN_AMT'); assert.equal(u.next.id, 'LN_AMT'); assert.equal(u.next.box.put, '4500000');
u = understand(S([F('APPL_NM', { value: 'Asha Rao' }), F('LN_AMT')], ['Next']), WHO, {}, new Set(), new Set(), [], 'APPL_NM'); assert.match(u.next.say, /is done/); assert.equal(u.next.id, 'APPL_NM');
u = understand(S([F('APPL_NM'), F('LN_AMT')], ['Next']), WHO, {}, new Set(), new Set(), [], 'gone'); assert.equal(u.next.id, 'APPL_NM');
console.log('ok');

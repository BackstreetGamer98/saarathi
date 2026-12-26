// The screens of the two made-up practice loan systems, for every department. Their names for things are their own, on purpose: a real system does not use Saarathi's words.
// A field: [name in the new system, name in the old system, choices | 'date' | 'long' | '', must be filled in]
{
const YN = ['Y YES', 'N NO'], DEC = ['A APPROVED', 'M APPROVED WITH CHANGES', 'S REFER TO SENIOR', 'R REJECTED'], RES = ['C CLEAR', 'Q CLEAR WITH CONDITIONS', 'H QUERY', 'X NOT CLEAR'], SAID = ['Decision remarks', 'DECN_RMK', 'long'];
const D = ['Decision', 'DECN_CD', DEC, 1], RESULT = ['Result', 'RESULT_CD', RES, 1], BAL = ['Outstanding balance', 'OS_BAL', ''];
window.SCREENS = {
  Applications: [['Identity check', 'KYC ENTRY', 'customer', [['PAN verified', 'PAN_VRFD', YN, 1], ['Identity paper seen', 'ID_PAPER', ['AADHAAR', 'PASSPORT', 'VOTER ID', 'DRIVING LICENCE']], ['Photo matches, paper valid', 'PHOTO_MTCH', YN], ['Date of address proof', 'ADDR_PRF_DT', 'date'], ['On sanctions list', 'SANCTN_LST', YN], ['Risk group', 'RISK_GRP', ['LOW', 'MEDIUM', 'HIGH']], RESULT]]],
  'Credit': [['Credit decision', 'CREDIT DECISION', 'customer', [['Amount requested', 'REQ_AMT', ''], ['CIBIL score', 'CIBIL', ''], D, ['Sanctioned amount', 'SANC_AMT', ''], ['Sanctioned months', 'SANC_MTHS', ''], ['Interest rate (%)', 'INT_RT', ''], SAID]],
    ['Second signature', 'SECOND SIGNATURE', 'customer', [['First signature by', 'SIGN1_BY', '', 1], D, ['Sanctioned amount', 'SANC_AMT', ''], SAID]],
    ['Interest rate change', 'RATE CHANGE', 'customer', [BAL, ['Cut requested (points)', 'CUT_REQ', '', 1], ['Credit score now', 'SCORE_NOW', ''], D, SAID]],
    ['EMI relief', 'EMI RELIEF', 'customer', [BAL, ['What happened', 'WHAT_HAPPENED', ['ILLNESS', 'JOB LOSS', 'BUSINESS SLOW', 'CROP LOSS', 'OTHER']], ['Extra months requested', 'EXTRA_MTHS', '', 1], D, SAID]],
    ['Yearly review', 'YEARLY REVIEW', 'customer', [['Sales last year', 'YR_SALES', '', 1], ['Cash earned in year', 'CASH_EARNED', ''], ['Loan payments due in year', 'PAYMTS_DUE', ''], D, SAID]],
    ['Top-up loan', 'LIMIT INCREASE', 'customer', [['Extra amount requested', 'EXTRA_AMT', '', 1], ['Monthly profit', 'MTH_PROFIT', ''], D, SAID]],
    ['Credit recheck', 'CREDIT RECHECK', 'customer', [['Customer consent to checks', 'CONSENT', YN, 1], ['Credit score now', 'SCORE_NOW', ''], ['Loans overdue elsewhere', 'OTH_OVERDUE', ''], D]]],
  Legal: [['Title search', 'TITLE SEARCH', 'any', [['Years of title traced', 'TTL_YRS', '', 1], ['Open charges', 'OPEN_CHG', '', 1], ['Pending court cases', 'CRT_CASES', '', 1], ['Seller had right to sell', 'SELLER_RIGHT', YN], ['Land and tax records in order', 'LAND_TAX_REC', YN], ['Power of attorney used', 'POA_USED', YN], RESULT]],
    ['Advocate opinion', 'LEGAL OPINION', 'any', [['Advocate on panel', 'ADV_PANEL', YN, 1], ['Opinion date', 'OPIN_DT', 'date', 1], ['Conditions open', 'OPEN_COND', ''], RESULT]],
    ['RERA check', 'RERA ENTRY', 'any', [['Registration status', 'RERA_REGN', ['REGISTERED', 'NOT REGISTERED', 'NOT NEEDED']], ['RERA no.', 'RERA_NO', '', 1], ['Quarterly reports filed', 'QTR_RPT', YN], ['Complaints open', 'OPEN_CMPL', ''], RESULT]],
    ['Mortgage registration', 'MORTGAGE REGN', 'customer', [['Deed registered', 'DEED_REGN', YN, 1], ['Stamp duty paid', 'STAMP_PAID', YN], ['Mortgage date', 'MORT_DT', 'date', 1], ['CERSAI filing date', 'CERSAI_DT', 'date'], ['CERSAI no.', 'CERSAI_NO', '', 1], RESULT]]],
  Technical: [['Property valuation', 'VALUATION ENTRY', 'customer', [['First valuation', 'VAL_FIRST', '', 1], ['Second valuation', 'VAL_SECOND', ''], ['Distress value', 'DISTRESS_VAL', ''], ['Site visit date', 'VISIT_DT', 'date', 1], ['Matches approved plan', 'PLAN_MTCH', YN], RESULT]],
    ['Site visit', 'SITE VISIT', 'any', [['Building stage', 'BLDG_STAGE', ''], ['Percent work done', 'WORK_DONE_PCT', '', 1], ['Visit date', 'VISIT_DT', 'date', 1]]]],
  Operations: [['File check', 'FILE CHECK', 'customer', [['Signatures match', 'SIGN_MTCH', YN, 1], ['Stamp duty right', 'STAMP_OK', YN, 1], ['Alterations found', 'ALTERED', YN], ['Empty boxes', 'EMPTY_BOX', ''], ['Unreadable pages', 'UNREAD_PGS', ''], RESULT]],
    ['Payment out', 'DISBURSEMENT', 'customer', [['Sanction letter no.', 'SANC_LTR_NO', ''], ['Amount paid', 'PAID_AMT', '', 1], ['Payment ref. no.', 'PAY_REF', ''], ['e-NACH mandate checked', 'NACH_OK', YN], ['Insurance received', 'INSUR_OK', YN]]],
    ['Papers collected', 'PENDING PAPERS', 'customer', [['RC with our name', 'RC_RCVD', YN], ['Proof of use of money', 'USE_PROOF', YN]]]],
  'Customer service': [['Complaints', 'COMPLAINT ENTRY', 'customer', [['Complaint about', 'CMPL_ABOUT', ['CHARGES', 'EMI', 'STAFF BEHAVIOUR', 'DELAY', 'PAPERS', 'OTHER'], 1], ['What the customer said', 'CUST_SAID', 'long', 1], ['Received on', 'RCVD_DT', 'date'], ['Through regulator or ombudsman', 'REGULATOR', YN], RESULT, ['Reason', 'REASON', 'long']]],
    ['Early closure', 'EARLY CLOSURE', 'customer', [BAL, ['Reason for closing', 'CLOSING_WHY', ['OWN MONEY', 'SELLING THE PROPERTY OR VEHICLE', 'MOVING TO ANOTHER LENDER', 'OTHER']], ['Waiver requested (%)', 'WAIVER_REQ', ''], D]],
    ['KYC update', 'KYC UPDATE', 'customer', [['Identity paper seen', 'ID_PAPER', ['AADHAAR', 'PASSPORT', 'VOTER ID', 'DRIVING LICENCE'], 1], ['Address changed', 'ADDR_CHGD', YN], ['Risk group', 'RISK_GRP', ['LOW', 'MEDIUM', 'HIGH']], RESULT]]],
  Collections: [['Call record', 'CALL RECORD', 'customer', [['Overdue amount', 'OVERDUE_AMT', ''], ['Days late', 'DAYS_LATE', ''], ['Call outcome', 'CALL_OUTCOME', ['PROMISED TO PAY', 'IN DIFFICULTY', 'REFUSED TO PAY', 'NO ANSWER', 'SOMEONE ELSE ANSWERED'], 1], ['Call date', 'CALL_DT', 'date', 1], ['Call hour (24 h)', 'CALL_HR', '']]],
    ['Failed debit', 'FAILED DEBIT', 'customer', [['Reason it failed', 'FAIL_WHY', ''], ['Mandate active', 'MANDATE_ACTIVE', YN], ['Collect amount', 'COLLECT_AMT', '', 1], D]],
    ['Field visit', 'FIELD VISIT', 'customer', [['Visit hour (24 h)', 'VISIT_HR', '', 1], ['Visit place', 'VISIT_PLACE', ''], ['ID card carried', 'ID_CARD', YN], D]],
    ['Settlement', 'SETTLEMENT', 'customer', [BAL, ['Reason customer cannot pay', 'CANT_PAY_WHY', ''], ['Amount offered', 'OFFER_AMT', '', 1], D, SAID]],
    ['Legal notice', 'NOTICE ENTRY', 'customer', [['Overdue amount', 'OVERDUE_AMT', ''], ['Tried so far', 'TRIED_SO_FAR', 'long', 1], ['Type of notice', 'DECN_CD', ['SARFAESI', 'DEMAND', 'HOLD'], 1]]],
    ['Repossession', 'POSSESSION', 'customer', [['Why nothing else works', 'WHY_NOTHING_ELSE', 'long', 1], ['Customer visited', 'CUST_VISITED', YN], D]]],
  'Builders and dealers': [['Builder loan', 'BUILDER LOAN', 'project', [['Loan requested', 'LOAN_REQ', '', 1], ['Finished project value', 'PROJ_VALUE', ''], ['Projects finished', 'PROJ_FINISHED', ''], ['Buyers money in RERA account', 'BUYERS_RERA_AC', YN], ['Decision', 'DECN_CD', DEC], SAID]],
    ['Builder payment', 'BUILDER PAYMENT', 'project', [['Amount paid out', 'PAID_AMT', ''], ['Amount requested', 'REQ_AMT', ''], ['Flats sold', 'FLATS_SOLD', ''], ['Decision', 'DECN_CD', DEC]]],
    ['Dealer limit', 'DEALER LIMIT', 'dealer', [['Limit requested', 'LIMIT_REQ', '', 1], ['Yearly sales of dealer', 'DLR_YR_SALES', ''], ['Dealer credit score', 'DLR_SCORE', ''], ['GST papers checked', 'GST_PAPERS', YN], ['Decision', 'DECN_CD', DEC]]],
    ['Dealer advance', 'DEALER ADVANCE', 'dealer', [['Amount paid out', 'PAID_AMT', ''], ['Advance requested', 'ADV_REQ', ''], ['Days until paid back', 'DAYS_PAID_BACK', ''], ['Stock value in yard', 'STOCK_VAL', ''], ['Decision', 'DECN_CD', DEC]]],
    ['Overdue advances', 'OVERDUE ADVANCE', 'dealer', [['Still to be paid back', 'LEFT_AMT', '', 1], ['Days late', 'DAYS_LATE', '']]]],
  Policy: [['Circular register', 'CIRCULAR REGISTER', '', [['Circular no.', 'CIRC_NO', '', 1], ['Circular subject', 'CIRC_SUBJECT', '', 1], ['Circular department', 'CIRC_DEPT', ''], ['Question answered', 'QUESTION', 'long']]]],
};
}

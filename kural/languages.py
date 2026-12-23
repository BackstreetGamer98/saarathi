"""Words Saarathi speaks and listens for, in Tamil, Telugu, Hindi and English.
The screens show English only; the other languages are for listening and for reading aloud. The translations need a check by a fluent speaker before real customers hear them."""
from __future__ import annotations

LANGS = {"ta": "Tamil", "te": "Telugu", "hi": "Hindi", "en": "English"}
SPEECH_TAG = {"ta": "ta-IN", "te": "te-IN", "hi": "hi-IN", "en": "en-IN"}

CONSENT = {
    "en": "May I listen to this conversation to fill in your loan form? You can say no, and your loan will not be affected.",
    "ta": "உங்கள் கடன் படிவத்தை நிரப்ப, இந்த உரையாடலை நான் கேட்கலாமா? வேண்டாம் என்று சொல்லலாம்; அதனால் உங்கள் கடன் பாதிக்கப்படாது.",
    "te": "మీ లోన్ ఫారం నింపడానికి ఈ సంభాషణను వినవచ్చా? వద్దు అని చెప్పవచ్చు; దాని వల్ల మీ లోన్‌పై ప్రభావం ఉండదు.",
    "hi": "क्या मैं आपका लोन फॉर्म भरने के लिए यह बातचीत सुन सकता हूँ? आप मना कर सकते हैं; इससे आपके लोन पर कोई असर नहीं पड़ेगा।",
}

ASK = {
    "applicant_name": {"en": "What is your full name?", "ta": "உங்கள் முழு பெயர் என்ன?", "te": "మీ పూర్తి పేరు ఏమిటి?", "hi": "आपका पूरा नाम क्या है?"},
    "vehicle": {"en": "Which vehicle do you want to buy?", "ta": "எந்த வண்டி வாங்க விரும்புகிறீர்கள்?", "te": "మీరు ఏ వాహనం కొనాలనుకుంటున్నారు?", "hi": "आप कौन सी गाड़ी खरीदना चाहते हैं?"},
    "vehicle_year": {"en": "Which year's model is it?", "ta": "அது எந்த ஆண்டு மாடல்?", "te": "అది ఏ సంవత్సరం మోడల్?", "hi": "यह किस साल का मॉडल है?"},
    "asset_value": {"en": "What is the price of the vehicle?", "ta": "வண்டியின் விலை என்ன?", "te": "వాహనం ధర ఎంత?", "hi": "गाड़ी की कीमत कितनी है?"},
    "loan_amount": {"en": "How much loan do you need?", "ta": "எவ்வளவு கடன் தேவை?", "te": "ఎంత లోన్ కావాలి?", "hi": "आपको कितना लोन चाहिए?"},
    "tenure_months": {"en": "Over how many years will you repay?", "ta": "எத்தனை ஆண்டுகளில் திருப்பிச் செலுத்துவீர்கள்?", "te": "ఎన్ని సంవత్సరాల్లో తిరిగి కడతారు?", "hi": "आप कितने साल में चुकाएँगे?"},
    "monthly_income": {"en": "How much do you earn in a month?", "ta": "மாதம் எவ்வளவு வருமானம்?", "te": "నెలకు ఎంత ఆదాయం?", "hi": "आपकी महीने की कमाई कितनी है?"},
    "existing_emi": {"en": "What EMIs do you pay now each month?", "ta": "இப்போது மாதம் எவ்வளவு EMI கட்டுகிறீர்கள்?", "te": "ఇప్పుడు నెలకు ఎంత EMI కడుతున్నారు?", "hi": "अभी आप महीने की कितनी EMI भरते हैं?"},
    "experience_years": {"en": "How many years have you been in this business?", "ta": "இந்தத் தொழிலில் எத்தனை ஆண்டு அனுபவம்?", "te": "ఈ వ్యాపారంలో ఎన్ని సంవత్సరాల అనుభవం?", "hi": "इस काम में कितने साल का अनुभव है?"},
}

ASK |= {
    "condition": {"en": "Is it new or used?", "ta": "அது புதியதா, பழையதா?", "te": "అది కొత్తదా, పాతదా?", "hi": "यह नया है या पुराना?"},
    "property_kind": {"en": "What kind of property is it?", "ta": "அது எந்த வகை சொத்து?", "te": "అది ఏ రకమైన ఆస్తి?", "hi": "यह किस तरह की संपत्ति है?"},
    "business_kind": {"en": "What kind of business do you run?", "ta": "நீங்கள் என்ன தொழில் செய்கிறீர்கள்?", "te": "మీరు ఏ వ్యాపారం చేస్తున్నారు?", "hi": "आप कौन सा कारोबार करते हैं?"},
    "yearly_sales": {"en": "How much do you sell in a year?", "ta": "ஆண்டு விற்பனை எவ்வளவு?", "te": "సంవత్సరానికి అమ్మకాలు ఎంత?", "hi": "साल की बिक्री कितनी है?"},
    "purpose": {"en": "What do you need the money for?", "ta": "பணம் எதற்காகத் தேவை?", "te": "డబ్బు దేని కోసం కావాలి?", "hi": "पैसे किस काम के लिए चाहिए?"},
    "land_acres": {"en": "How many acres of farm land do you have?", "ta": "உங்களிடம் எத்தனை ஏக்கர் நிலம் உள்ளது?", "te": "మీకు ఎన్ని ఎకరాల పొలం ఉంది?", "hi": "आपके पास कितने एकड़ ज़मीन है?"},
    "age_years": {"en": "How old are you?", "ta": "உங்கள் வயது என்ன?", "te": "మీ వయస్సు ఎంత?", "hi": "आपकी उम्र कितनी है?"},
    "work": {"en": "Do you have a job, or your own business?", "ta": "நீங்கள் வேலை செய்கிறீர்களா, சொந்தத் தொழிலா?", "te": "మీరు ఉద్యోగం చేస్తున్నారా, సొంత వ్యాపారమా?", "hi": "आप नौकरी करते हैं या अपना काम?"},
    "owns_home": {"en": "Does your family own another home?", "ta": "உங்கள் குடும்பத்துக்கு வேறு வீடு உள்ளதா?", "te": "మీ కుటుంబానికి వేరే ఇల్లు ఉందా?", "hi": "क्या आपके परिवार के पास दूसरा घर है?"},
}
ASK |= {
    "home_use": {"en": "Will you buy a new home, buy a resale home, or build one?", "ta": "புதிய வீடு வாங்குகிறீர்களா, பழைய வீடா, அல்லது கட்டுகிறீர்களா?", "te": "కొత్త ఇల్లు కొంటున్నారా, పాతదా, లేక కట్టుకుంటున్నారా?", "hi": "आप नया घर खरीदेंगे, पुराना, या बनवाएँगे?"},
    "work_cost": {"en": "How much will the work cost?", "ta": "வேலைக்கு எவ்வளவு செலவாகும்?", "te": "పనికి ఎంత ఖర్చు అవుతుంది?", "hi": "काम में कितना खर्च आएगा?"},
    "old_balance": {"en": "How much is left to pay on your home loan?", "ta": "வீட்டுக் கடனில் இன்னும் எவ்வளவு பாக்கி உள்ளது?", "te": "మీ హోమ్ లోన్‌లో ఇంకా ఎంత బాకీ ఉంది?", "hi": "आपके होम लोन में कितना बकाया है?"},
    "months_paid": {"en": "For how many months have you been repaying it?", "ta": "எத்தனை மாதங்களாகக் கட்டி வருகிறீர்கள்?", "te": "ఎన్ని నెలలుగా కడుతున్నారు?", "hi": "आप कितने महीनों से किस्त भर रहे हैं?"},
    "joint_income": {"en": "Will anyone join the loan with you? How much do they earn in a month?", "ta": "உங்களுடன் யாராவது சேர்ந்து கடன் வாங்குகிறார்களா? அவர்களின் மாத வருமானம் எவ்வளவு?", "te": "మీతో పాటు ఎవరైనా లోన్‌లో చేరుతున్నారా? వారి నెల ఆదాయం ఎంత?", "hi": "क्या कोई आपके साथ लोन में शामिल होगा? उनकी महीने की कमाई कितनी है?"},
}
_MACHINE = {"en": "Which machine do you want to buy?", "ta": "எந்த இயந்திரம் வாங்க விரும்புகிறீர்கள்?", "te": "మీరు ఏ యంత్రం కొనాలనుకుంటున్నారు?", "hi": "आप कौन सी मशीन खरीदना चाहते हैं?"}
_PRICE = {"en": "What is its price?", "ta": "அதன் விலை என்ன?", "te": "దాని ధర ఎంత?", "hi": "इसकी कीमत कितनी है?"}
_PROFIT = {"en": "How much profit do you make in a month?", "ta": "மாத லாபம் எவ்வளவு?", "te": "నెలకు లాభం ఎంత?", "hi": "महीने का मुनाफ़ा कितना है?"}
ASK_FOR = {  # where a loan needs different words
    "car": {"vehicle": {"en": "Which kind of car do you want to buy?", "ta": "எந்த வகை கார் வாங்க விரும்புகிறீர்கள்?", "te": "మీరు ఏ రకమైన కారు కొనాలనుకుంటున్నారు?", "hi": "आप किस तरह की कार खरीदना चाहते हैं?"}, "asset_value": _PRICE},
    "tractor": {"vehicle": _MACHINE, "asset_value": _PRICE}, "ce": {"vehicle": _MACHINE, "asset_value": _PRICE},
    "home": {"asset_value": _PRICE}, "affordable": {"asset_value": _PRICE}, "plot": {"asset_value": _PRICE},
    **dict.fromkeys(("improve", "extend", "topup", "takeover", "lap"), {"asset_value": {"en": "What is the property worth?", "ta": "சொத்தின் மதிப்பு என்ன?", "te": "ఆస్తి విలువ ఎంత?", "hi": "संपत्ति की कीमत कितनी है?"}}),
    "wc": {"monthly_income": _PROFIT}, "business": {"monthly_income": _PROFIT},
}


def ask(loan: str, key: str | None) -> dict:
    return ASK_FOR.get(loan, {}).get(key) or ASK.get(key, {})


TERMS = {
    "en": "{name}, your loan of {amount} is approved. The yearly interest rate shown here is {rate} percent. You will repay it over {months} months, about {emi} each month. {conditions}Fees, late charges and early closing rules are in your printed terms sheet. Please ask the officer to go through them before you sign.",
    "ta": "{name}, உங்கள் {amount} கடன் அங்கீகரிக்கப்பட்டது. இங்கே காட்டப்படும் ஆண்டு வட்டி விகிதம் {rate} சதவீதம். {months} மாதங்களில், மாதம் சுமார் {emi} செலுத்த வேண்டும். {conditions}கட்டணங்கள், தாமதக் கட்டணம், முன்கூட்டியே முடிக்கும் விதிகள் அச்சிட்ட விதிமுறைத் தாளில் உள்ளன. கையெழுத்திடும் முன் அவற்றை விளக்குமாறு அதிகாரியிடம் கேளுங்கள்.",
    "te": "{name}, మీ {amount} లోన్ మంజూరైంది. ఇక్కడ చూపిన వార్షిక వడ్డీ రేటు {rate} శాతం. {months} నెలల్లో, నెలకు సుమారు {emi} కట్టాలి. {conditions}ఫీజులు, ఆలస్య రుసుములు, ముందుగా ముగించే నియమాలు ముద్రించిన నిబంధనల పత్రంలో ఉన్నాయి. సంతకం చేసే ముందు వాటిని వివరించమని అధికారిని అడగండి.",
    "hi": "{name}, आपका {amount} का लोन मंज़ूर हो गया है। यहाँ दिखाई गई सालाना ब्याज दर {rate} प्रतिशत है। आपको {months} महीनों में, हर महीने लगभग {emi} चुकाने हैं। {conditions}फीस, देरी का शुल्क और समय से पहले बंद करने के नियम छपी हुई शर्तों में हैं। साइन करने से पहले अधिकारी से उन्हें समझाने के लिए कहें।",
}
CHANGED = {
    "en": "This is different from the amount you asked for. ", "ta": "இது நீங்கள் கேட்ட தொகையிலிருந்து வேறுபட்டது. ",
    "te": "ఇది మీరు అడిగిన మొత్తానికి భిన్నంగా ఉంది. ", "hi": "यह आपकी माँगी हुई रकम से अलग है। ",
}

FEE = {
    "en": "A processing fee of {fee}, including tax, will be taken off the payment, so you will receive {net}. ", "ta": "செயலாக்கக் கட்டணம் வரியுடன் {fee} கழிக்கப்படும்; எனவே உங்களுக்கு {net} கிடைக்கும். ",
    "te": "ప్రాసెసింగ్ ఫీజు పన్నుతో కలిపి {fee} తగ్గిస్తాము, కాబట్టి మీకు {net} వస్తుంది. ", "hi": "प्रोसेसिंग फीस टैक्स सहित {fee} काट ली जाएगी, इसलिए आपको {net} मिलेंगे। ",
}

# Practice conversations: what the customer says, in order. Every person is made up.
SAMPLES = {
    "en": ["My name is Ramesh Naidu, I want to buy a used tipper", "It is a 2021 model", "The price is 18 lakh 50 thousand, I need a loan of 14 lakhs", "I can repay in 4 years",
           "My monthly income is 1 lakh 20 thousand", "I pay an EMI of 18 thousand now", "I have 8 years experience in this business"],
    "ta": ["என் பெயர் முருகன் செல்வம், பழைய டிப்பர் வாங்க வேண்டும்", "அது 2021 மாடல்", "வண்டி விலை 18 லட்சம் 50 ஆயிரம், 14 லட்சம் கடன் வேண்டும்", "4 ஆண்டுகளில் கட்டுவேன்",
           "மாத வருமானம் 1 லட்சம் 20 ஆயிரம்", "இப்போது EMI 18 ஆயிரம் கட்டுகிறேன்", "இந்தத் தொழிலில் 8 வருட அனுபவம்"],
    "te": ["నా పేరు రమేష్ నాయుడు, పాత టిప్పర్ కొనాలి", "అది 2021 మోడల్", "బండి ధర 18 లక్షల 50 వేలు, 14 లక్షల లోన్ కావాలి", "నాలుగు సంవత్సరాల్లో కడతాను",
           "నెలకు ఆదాయం 1 లక్ష 20 వేలు", "ఇప్పుడు EMI 18 వేలు కడుతున్నాను", "ఈ వ్యాపారంలో ఎనిమిది సంవత్సరాల అనుభవం ఉంది"],
    "hi": ["मेरा नाम रमेश कुमार है, मुझे पुराना टिपर खरीदना है", "यह 2021 का मॉडल है", "गाड़ी की कीमत 18 लाख 50 हज़ार है, मुझे 14 लाख का लोन चाहिए", "मैं चार साल में चुका दूँगा",
           "मेरी महीने की कमाई 1 लाख 20 हज़ार है", "अभी मैं 18 हज़ार की EMI भरता हूँ", "इस काम में आठ साल का अनुभव है"],
}

# The other loans, put together from one sentence for each question.
_UNIT_WORDS = {"en": ("crore", "lakh", "thousand"), "ta": ("கோடி", "லட்சம்", "ஆயிரம்"), "te": ("కోట్లు", "లక్షలు", "వేలు"), "hi": ("करोड़", "लाख", "हज़ार")}
_LINES = {
    "en": {"first": "My name is {name}, I want {thing}", "vehicle_year": "It is a {v} model", "asset_value": "The price is {v}", "loan_amount": "I need a loan of {v}", "tenure_months": "I will repay in {v} years", "monthly_income": "My monthly income is {v}",
           "profit": "My monthly profit is {v}", "existing_emi": "I pay an EMI of {v} now", "experience_years": "I have {v} years experience in this business", "land_acres": "I have {v} acres of land", "age_years": "My age is {v}", "yearly_sales": "My yearly sales are {v}", "work_cost": "The work will cost {v}", "old_balance": "My home loan balance is {v}", "months_paid": "I have been paying for {v} months", "joint_income": "My wife earns {v}"},
    "ta": {"first": "என் பெயர் {name}, {thing}", "vehicle_year": "அது {v} மாடல்", "asset_value": "விலை {v}", "loan_amount": "{v} கடன் வேண்டும்", "tenure_months": "{v} ஆண்டுகளில் கட்டுவேன்", "monthly_income": "மாத வருமானம் {v}",
           "profit": "மாத லாபம் {v}", "existing_emi": "இப்போது EMI {v} கட்டுகிறேன்", "experience_years": "இந்தத் தொழிலில் {v} வருட அனுபவம்", "land_acres": "என்னிடம் {v} ஏக்கர் நிலம் உள்ளது", "age_years": "என் வயது {v}", "yearly_sales": "ஆண்டு விற்பனை {v}", "work_cost": "வேலைக்கு செலவு {v}", "old_balance": "வீட்டுக் கடன் பாக்கி {v}", "months_paid": "{v} மாதமாகக் கட்டி வருகிறேன்", "joint_income": "என் மனைவியின் வருமானம் {v}"},
    "te": {"first": "నా పేరు {name}, {thing}", "vehicle_year": "అది {v} మోడల్", "asset_value": "ధర {v}", "loan_amount": "{v} లోన్ కావాలి", "tenure_months": "{v} సంవత్సరాల్లో కడతాను", "monthly_income": "నెలకు ఆదాయం {v}",
           "profit": "నెలకు లాభం {v}", "existing_emi": "ఇప్పుడు EMI {v} కడుతున్నాను", "experience_years": "ఈ వ్యాపారంలో {v} సంవత్సరాల అనుభవం ఉంది", "land_acres": "నాకు {v} ఎకరాల పొలం ఉంది", "age_years": "నా వయస్సు {v}", "yearly_sales": "సంవత్సరానికి అమ్మకాలు {v}", "work_cost": "పనికి ఖర్చు {v}", "old_balance": "హోమ్ లోన్ బాకీ {v}", "months_paid": "{v} నెలలుగా కడుతున్నాను", "joint_income": "నా భార్య ఆదాయం {v}"},
    "hi": {"first": "मेरा नाम {name} है, {thing}", "vehicle_year": "यह {v} का मॉडल है", "asset_value": "कीमत {v} है", "loan_amount": "मुझे {v} का लोन चाहिए", "tenure_months": "मैं {v} साल में चुका दूँगा", "monthly_income": "मेरी महीने की कमाई {v} है",
           "profit": "महीने का मुनाफ़ा {v} है", "existing_emi": "अभी मैं {v} की EMI भरता हूँ", "experience_years": "इस काम में {v} साल का अनुभव है", "land_acres": "मेरे पास {v} एकड़ ज़मीन है", "age_years": "मेरी उम्र {v} साल है", "yearly_sales": "साल की बिक्री {v} है", "work_cost": "काम का खर्च {v} है", "old_balance": "होम लोन का बकाया {v} है", "months_paid": "{v} महीने से भर रहा हूँ", "joint_income": "मेरी पत्नी की कमाई {v} है"},
}
_WHO = {"en": "Ramesh Naidu", "ta": "முருகன் செல்வம்", "te": "రమేష్ నాయుడు", "hi": "रमेश कुमार"}
_ALONE = {"en": "No, only me", "ta": "இல்லை, நான் மட்டும்", "te": "లేదు, నేను మాత్రమే", "hi": "नहीं, सिर्फ़ मैं"}
_SAID = {  # answers that are choices, not numbers
    "Salaried": {"en": "I have a salaried job", "ta": "நான் சம்பள வேலை செய்கிறேன்", "te": "నేను ఉద్యోగం చేస్తున్నాను", "hi": "मैं नौकरी करता हूँ"},
    "No": {"en": "No, we do not", "ta": "இல்லை, வேறு வீடு இல்லை", "te": "లేదు, వేరే ఇల్లు లేదు", "hi": "नहीं, दूसरा घर नहीं है"},
    "Business": {"en": "It is to grow my business", "ta": "என் வியாபாரத்தை வளர்க்க", "te": "నా వ్యాపారం పెంచడానికి", "hi": "अपना कारोबार बढ़ाने के लिए"},
}
_THING = {
    "car": {"en": "a loan for a new SUV", "ta": "புதிய எஸ்யூவி வாங்க வேண்டும்", "te": "కొత్త ఎస్‌యూవీ కొనాలి", "hi": "मुझे नई एसयूवी खरीदनी है"},
    "tractor": {"en": "to buy a new tractor", "ta": "புதிய டிராக்டர் வாங்க வேண்டும்", "te": "కొత్త ట్రాక్టర్ కొనాలి", "hi": "मुझे नया ट्रैक्टर खरीदना है"},
    "ce": {"en": "to buy a used JCB", "ta": "பழைய ஜேசிபி வாங்க வேண்டும்", "te": "పాత జేసీబీ కొనాలి", "hi": "मुझे पुरानी जेसीबी खरीदनी है"},
    "home": {"en": "to buy a new flat", "ta": "புதிய ஃப்ளாட் வாங்க வேண்டும்", "te": "కొత్త ఫ్లాట్ కొనాలి", "hi": "मुझे नया फ्लैट खरीदना है"},
    "plot": {"en": "to buy a plot", "ta": "மனை வாங்க வேண்டும்", "te": "స్థలం కొనాలి", "hi": "मुझे प्लॉट खरीदना है"},
    "improve": {"en": "to repair my house", "ta": "என் வீட்டை புதுப்பிக்க வேண்டும்", "te": "నా ఇల్లు బాగు చేయించాలి", "hi": "मुझे अपने मकान की मरम्मत करानी है"},
    "extend": {"en": "to add a floor to my house", "ta": "என் வீட்டில் மாடி சேர்க்க வேண்டும்", "te": "నా ఇంటి మీద ఇంకో అంతస్తు వేయాలి", "hi": "मुझे अपने मकान में एक मंज़िल जोड़नी है"},
    "topup": {"en": "more money on my home loan", "ta": "என் வீட்டுக் கடனில் கூடுதல் பணம் வேண்டும்", "te": "నా హోమ్ లోన్ మీద ఇంకా డబ్బు కావాలి", "hi": "मुझे अपने होम लोन पर और पैसे चाहिए"},
    "takeover": {"en": "to move my home loan to you", "ta": "என் வீட்டுக் கடனை உங்களிடம் மாற்ற வேண்டும்", "te": "నా హోమ్ లోన్ మీకు మార్చాలి", "hi": "मुझे अपना होम लोन आपके पास लाना है"},
    "affordable": {"en": "to buy a house", "ta": "வீடு வாங்க வேண்டும்", "te": "ఇల్లు కొనాలి", "hi": "मुझे मकान खरीदना है"},
    "lap": {"en": "a loan against my house", "ta": "என் வீட்டை வைத்து கடன் வேண்டும்", "te": "నా ఇంటి మీద లోన్ కావాలి", "hi": "मुझे अपने मकान पर लोन चाहिए"},
    "wc": {"en": "money for my shop", "ta": "என் கடைக்கு பணம் வேண்டும்", "te": "నా దుకాణానికి డబ్బు కావాలి", "hi": "मुझे अपनी दुकान के लिए पैसे चाहिए"},
    "business": {"en": "money for my manufacturing business", "ta": "என் உற்பத்தி தொழிலுக்கு பணம் வேண்டும்", "te": "నా తయారీ వ్యాపారానికి డబ్బు కావాలి", "hi": "मुझे सामान बनाने के काम के लिए पैसे चाहिए"},
}
EXAMPLE = {  # what the practice customer wants
    "car": {"vehicle": "SUV", "condition": "New", "asset_value": 1200000, "loan_amount": 900000, "tenure_months": 60, "monthly_income": 95000, "existing_emi": 8000, "work": "Salaried"},
    "tractor": {"vehicle": "Tractor", "condition": "New", "asset_value": 850000, "loan_amount": 650000, "tenure_months": 60, "monthly_income": 45000, "existing_emi": 5000, "land_acres": 6},
    "ce": {"vehicle": "Backhoe loader", "condition": "Used", "vehicle_year": 2021, "asset_value": 2400000, "loan_amount": 1600000, "tenure_months": 48, "monthly_income": 200000, "existing_emi": 30000, "experience_years": 7},
    "home": {"home_use": "Buy a new home", "property_kind": "Flat", "asset_value": 6000000, "loan_amount": 4500000, "tenure_months": 240, "monthly_income": 100000, "joint_income": 40000, "existing_emi": 10000, "age_years": 35, "work": "Salaried"},
    "affordable": {"property_kind": "House", "asset_value": 2200000, "loan_amount": 1700000, "tenure_months": 240, "monthly_income": 45000, "joint_income": 0, "existing_emi": 3000, "age_years": 32, "work": "Salaried", "owns_home": "No"},
    "plot": {"asset_value": 3000000, "loan_amount": 2000000, "tenure_months": 120, "monthly_income": 80000, "joint_income": 30000, "existing_emi": 8000, "age_years": 38, "work": "Salaried"},
    "improve": {"property_kind": "House", "asset_value": 5000000, "work_cost": 1000000, "loan_amount": 800000, "tenure_months": 84, "monthly_income": 60000, "joint_income": 0, "existing_emi": 9000, "age_years": 42, "work": "Salaried"},
    "extend": {"property_kind": "House", "asset_value": 6000000, "work_cost": 2000000, "loan_amount": 1600000, "tenure_months": 144, "monthly_income": 75000, "joint_income": 25000, "existing_emi": 10000, "age_years": 40, "work": "Salaried"},
    "topup": {"asset_value": 7000000, "old_balance": 2500000, "months_paid": 30, "loan_amount": 1000000, "tenure_months": 120, "monthly_income": 120000, "joint_income": 0, "existing_emi": 32000, "age_years": 41, "work": "Salaried"},
    "takeover": {"asset_value": 6500000, "old_balance": 3500000, "months_paid": 24, "loan_amount": 3500000, "tenure_months": 180, "monthly_income": 110000, "joint_income": 0, "existing_emi": 9000, "age_years": 44, "work": "Salaried"},
    "lap": {"property_kind": "House", "asset_value": 8000000, "purpose": "Business", "loan_amount": 4000000, "tenure_months": 120, "monthly_income": 150000, "joint_income": 50000, "existing_emi": 20000, "age_years": 45, "work": "Salaried"},
    "wc": {"business_kind": "Shop or trading", "yearly_sales": 12000000, "loan_amount": 2000000, "tenure_months": 24, "monthly_income": 250000, "existing_emi": 20000, "experience_years": 6},
    "business": {"business_kind": "Manufacturing", "yearly_sales": 6000000, "loan_amount": 1000000, "tenure_months": 36, "monthly_income": 110000, "existing_emi": 8000, "experience_years": 5},
}


def _spoken(amount: int, lang: str) -> str:
    out = []
    for size, word in zip((10_000_000, 100_000, 1_000), _UNIT_WORDS[lang]):
        n, amount = divmod(amount, size)
        if n:
            out.append(f"{n} {word}")
    return " ".join(out)


def sample(loan: str, lang: str) -> list[str]:
    if loan == "cv":
        return SAMPLES[lang]
    say, values = _LINES[lang], EXAMPLE[loan]
    out = [say["first"].format(name=_WHO[lang], thing=_THING[loan][lang])]
    for key, v in values.items():
        if key in ("vehicle", "condition", "property_kind", "business_kind", "home_use"):
            continue  # said in the first sentence
        if key == "joint_income" and not v:
            out.append(_ALONE[lang])
        elif isinstance(v, str):
            out.append(_SAID[v][lang])
        else:
            line = say["profit"] if key == "monthly_income" and loan in ("wc", "business") else say[key]
            out.append(line.format(v=v // 12 if key == "tenure_months" else _spoken(v, lang) if key in ("asset_value", "loan_amount", "monthly_income", "existing_emi", "yearly_sales", "joint_income", "work_cost", "old_balance") else v))
    return out

# After the loan: read to the customer before anything they pay changes.
CONTACT = {  # a call about missed EMIs. It asks about difficulty before anything else, and never threatens
    "en": "{name}, this is a call about your loan. {due} is due now. Is everything all right? If you are having difficulty, tell us, and we can look at a lower EMI. When would you be able to pay?",
    "ta": "{name}, இது உங்கள் கடன் பற்றிய அழைப்பு. இப்போது {due} செலுத்த வேண்டியுள்ளது. எல்லாம் நலமா? உங்களுக்குச் சிரமம் இருந்தால் சொல்லுங்கள், EMI-ஐக் குறைக்க முடியுமா என்று பார்க்கலாம். எப்போது செலுத்த முடியும்?",
    "te": "{name}, ఇది మీ లోన్ గురించిన కాల్. ఇప్పుడు {due} కట్టాల్సి ఉంది. అంతా బాగానే ఉందా? మీకు ఇబ్బంది ఉంటే చెప్పండి, EMI తగ్గించే వీలుందేమో చూస్తాము. ఎప్పుడు కట్టగలరు?",
    "hi": "{name}, यह कॉल आपके लोन के बारे में है। अभी {due} बकाया है। क्या सब ठीक है? अगर कोई परेशानी है तो बताइए, हम EMI कम करने पर विचार कर सकते हैं। आप कब तक चुका पाएँगे?",
}
SERVICE_TERMS = {
    "increase": {
        "en": "{name}, we can lend you {extra} more. Your balance will become {balance}, and your EMI will go up from {old_emi} to {emi} a month, for {left} more months. Do you agree?",
        "ta": "{name}, உங்களுக்கு மேலும் {extra} கடன் தர முடியும். உங்கள் பாக்கி {balance} ஆகும்; EMI மாதம் {old_emi} லிருந்து {emi} ஆக உயரும், இன்னும் {left} மாதங்களுக்கு. சம்மதமா?",
        "te": "{name}, మీకు ఇంకా {extra} లోన్ ఇవ్వగలము. మీ బాకీ {balance} అవుతుంది, EMI నెలకు {old_emi} నుండి {emi} కి పెరుగుతుంది, ఇంకా {left} నెలలు. మీకు సమ్మతమేనా?",
        "hi": "{name}, हम आपको {extra} और दे सकते हैं। आपका बकाया {balance} हो जाएगा, और आपकी EMI {old_emi} से बढ़कर {emi} महीना हो जाएगी, {left} महीने और। क्या आप सहमत हैं?"},
    "debit": {
        "en": "{name}, we will collect {amount} from your bank account on {on}. Please keep the money ready. If you can't, tell us before that day.",
        "ta": "{name}, {on} அன்று உங்கள் வங்கிக் கணக்கிலிருந்து {amount} எடுக்கப்படும். பணத்தைத் தயாராக வைத்திருங்கள். முடியாவிட்டால், அந்த நாளுக்கு முன் எங்களிடம் சொல்லுங்கள்.",
        "te": "{name}, {on} న మీ బ్యాంకు ఖాతా నుండి {amount} తీసుకుంటాము. దయచేసి డబ్బు సిద్ధంగా ఉంచండి. వీలు కాకపోతే, ఆ రోజుకు ముందే మాకు చెప్పండి.",
        "hi": "{name}, {on} को आपके बैंक खाते से {amount} लिए जाएँगे। कृपया पैसे तैयार रखें। अगर न हो सके, तो उस दिन से पहले हमें बताएँ।"},
    "settle": {
        "en": "{name}, your balance is {balance}. If you pay {total} by {until}, we will close the loan and not ask for the remaining {less}. Your credit record will show the loan as settled, not fully paid, and that can make new loans harder to get. Do you agree?",
        "ta": "{name}, உங்கள் பாக்கி {balance}. {until} தேதிக்குள் {total} செலுத்தினால், கடனை முடித்து, மீதி {less} கேட்க மாட்டோம். உங்கள் கடன் பதிவில் இது முழுமையாகச் செலுத்தப்படாமல் சமரசமாக முடிந்தது என்று காட்டும்; புதிய கடன் பெறுவது கடினமாகலாம். சம்மதமா?",
        "te": "{name}, మీ బాకీ {balance}. {until} లోపు {total} కడితే, లోన్‌ను ముగించి, మిగిలిన {less} అడగము. మీ క్రెడిట్ రికార్డులో ఇది పూర్తిగా కట్టినట్టు కాకుండా సెటిల్ అయినట్టు కనిపిస్తుంది; దాని వల్ల కొత్త లోన్‌లు దొరకడం కష్టం కావచ్చు. మీకు సమ్మతమేనా?",
        "hi": "{name}, आपका बकाया {balance} है। अगर आप {until} तक {total} चुका दें, तो हम लोन बंद कर देंगे और बाकी {less} नहीं माँगेंगे। आपके क्रेडिट रिकॉर्ड में यह पूरा चुकाया हुआ नहीं, बल्कि सेटल किया हुआ दिखेगा, जिससे नया लोन मिलना मुश्किल हो सकता है। क्या आप सहमत हैं?"},
    "notice": {
        "en": "{name}, this is a legal notice about your loan. {due} is overdue. You can stop this by paying the overdue amount, or by asking us for a lower EMI or a settlement. You can also reply in writing if you think this is wrong, and you may take legal advice.",
        "ta": "{name}, இது உங்கள் கடன் பற்றிய சட்ட அறிவிப்பு. {due} நிலுவையில் உள்ளது. நிலுவையைச் செலுத்தியோ, குறைந்த EMI அல்லது சமரசம் கேட்டோ இதை நிறுத்தலாம். இது தவறு என்று நினைத்தால் எழுத்து மூலம் பதிலளிக்கலாம்; சட்ட ஆலோசனையும் பெறலாம்.",
        "te": "{name}, ఇది మీ లోన్ గురించిన చట్టపరమైన నోటీసు. {due} బకాయి ఉంది. బకాయి కట్టడం ద్వారా, లేదా తక్కువ EMI లేదా సెటిల్‌మెంట్ అడగడం ద్వారా దీన్ని ఆపవచ్చు. ఇది తప్పు అనుకుంటే రాతపూర్వకంగా జవాబు ఇవ్వవచ్చు; న్యాయ సలహా కూడా తీసుకోవచ్చు.",
        "hi": "{name}, यह आपके लोन के बारे में कानूनी नोटिस है। {due} बकाया है। आप बकाया चुकाकर, या कम EMI या समझौते के लिए कहकर इसे रोक सकते हैं। अगर आपको यह गलत लगे तो लिखकर जवाब दे सकते हैं, और कानूनी सलाह भी ले सकते हैं।"},
    "possession": {
        "en": "{name}, because {due} is still overdue after our notice, we have approved taking back what the loan was given on. You can still stop this by paying the overdue amount. Nobody may threaten you or use force. If they do, tell us or the police.",
        "ta": "{name}, எங்கள் அறிவிப்புக்குப் பிறகும் {due} நிலுவையில் இருப்பதால், கடனுக்கு அடமானமாக உள்ளதை எடுத்துக்கொள்ள ஒப்புதல் அளித்துள்ளோம். நிலுவையைச் செலுத்தி இதை இன்னும் நிறுத்தலாம். யாரும் உங்களை மிரட்டவோ பலத்தைப் பயன்படுத்தவோ கூடாது. அப்படிச் செய்தால் எங்களிடமோ காவல்துறையிடமோ சொல்லுங்கள்.",
        "te": "{name}, మా నోటీసు తర్వాత కూడా {due} బకాయి ఉన్నందున, లోన్‌కు హామీగా ఉన్నదాన్ని స్వాధీనం చేసుకోవడానికి ఆమోదించాము. బకాయి కట్టి దీన్ని ఇప్పటికీ ఆపవచ్చు. ఎవరూ మిమ్మల్ని బెదిరించకూడదు, బలప్రయోగం చేయకూడదు. అలా చేస్తే మాకు లేదా పోలీసులకు చెప్పండి.",
        "hi": "{name}, हमारे नोटिस के बाद भी {due} बकाया है, इसलिए जिस चीज़ पर लोन दिया गया था उसे वापस लेने की मंज़ूरी दी गई है। आप बकाया चुकाकर इसे अब भी रोक सकते हैं। कोई आपको धमका नहीं सकता और न ज़बरदस्ती कर सकता है। अगर कोई करे, तो हमें या पुलिस को बताएँ।"},
    "close": {
        "en": "{name}, to close your loan now you need to pay {total}. This includes {charge} in charges and tax. This amount is valid until {until}. After you pay, your original papers will be returned to you. Do you want to close the loan?",
        "ta": "{name}, உங்கள் கடனை இப்போது முடிக்க {total} செலுத்த வேண்டும். இதில் கட்டணமும் வரியும் {charge}. இந்தத் தொகை {until} வரை செல்லும். பணம் செலுத்திய பிறகு உங்கள் அசல் ஆவணங்கள் திருப்பித் தரப்படும். கடனை முடிக்க விரும்புகிறீர்களா?",
        "te": "{name}, మీ లోన్‌ను ఇప్పుడు ముగించడానికి {total} కట్టాలి. ఇందులో ఛార్జీలు, పన్ను {charge}. ఈ మొత్తం {until} వరకు చెల్లుతుంది. కట్టిన తర్వాత మీ అసలు పత్రాలు తిరిగి ఇస్తాము. లోన్‌ను ముగించాలనుకుంటున్నారా?",
        "hi": "{name}, अपना लोन अभी बंद करने के लिए आपको {total} चुकाने होंगे। इसमें शुल्क और टैक्स {charge} है। यह रकम {until} तक मान्य है। भुगतान के बाद आपके मूल कागज़ लौटा दिए जाएँगे। क्या आप लोन बंद करना चाहते हैं?"},
    "emi": {
        "en": "{name}, your EMI can go down from {old_emi} to {emi} a month. You will then pay for {left} more months. In all you will pay about {more} more than before, because of the extra interest. Do you agree?",
        "ta": "{name}, உங்கள் EMI மாதம் {old_emi} லிருந்து {emi} ஆகக் குறையலாம். அப்போது இன்னும் {left} மாதங்கள் செலுத்த வேண்டும். கூடுதல் வட்டியால், மொத்தத்தில் முன்பை விட சுமார் {more} அதிகம் செலுத்துவீர்கள். சம்மதமா?",
        "te": "{name}, మీ EMI నెలకు {old_emi} నుండి {emi} కి తగ్గవచ్చు. అప్పుడు ఇంకా {left} నెలలు కట్టాలి. అదనపు వడ్డీ వల్ల, మొత్తంగా ముందుకంటే సుమారు {more} ఎక్కువ కడతారు. మీకు సమ్మతమేనా?",
        "hi": "{name}, आपकी EMI {old_emi} से घटकर {emi} महीना हो सकती है। तब आपको {left} महीने और चुकाना होगा। अतिरिक्त ब्याज की वजह से कुल मिलाकर आप पहले से लगभग {more} ज़्यादा चुकाएँगे। क्या आप सहमत हैं?"},
    "rate": {
        "en": "{name}, your yearly interest rate can go down from {old_rate} percent to {rate} percent. Your EMI will be {emi}, for {left} more months. In all you will pay about {less} less. Do you agree?",
        "ta": "{name}, உங்கள் ஆண்டு வட்டி விகிதம் {old_rate} சதவீதத்திலிருந்து {rate} சதவீதமாகக் குறையலாம். உங்கள் EMI {emi}, இன்னும் {left} மாதங்களுக்கு. மொத்தத்தில் சுமார் {less} குறைவாகச் செலுத்துவீர்கள். சம்மதமா?",
        "te": "{name}, మీ వార్షిక వడ్డీ రేటు {old_rate} శాతం నుండి {rate} శాతానికి తగ్గవచ్చు. మీ EMI {emi}, ఇంకా {left} నెలలు. మొత్తంగా సుమారు {less} తక్కువ కడతారు. మీకు సమ్మతమేనా?",
        "hi": "{name}, आपकी सालाना ब्याज दर {old_rate} प्रतिशत से घटकर {rate} प्रतिशत हो सकती है। आपकी EMI {emi} होगी, {left} महीने और। कुल मिलाकर आप लगभग {less} कम चुकाएँगे। क्या आप सहमत हैं?"},
}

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

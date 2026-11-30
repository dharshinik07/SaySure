"""Languages: English, Tamil, Hindi (MVP: English + one Indian language; G3).

- AI mode writes briefings, answers and quiz questions in the chosen language.
- Fixed phrases SaySure speaks itself (citations, "not mentioned", read-back,
  risk reasons, quiz feedback) are translated here.
- In basic mode the document's own sentences stay in the document's language;
  only SaySure's framing is translated.
Translations are written for clarity and should be reviewed by native speakers.
"""
from __future__ import annotations

LANGUAGES = {"en": "English", "ta": "Tamil", "hi": "Hindi"}
NATIVE = {"en": "English", "ta": "தமிழ்", "hi": "हिन्दी"}
SPEECH_CODES = {"en": "en-IN", "ta": "ta-IN", "hi": "hi-IN"}
WHISPER_CODES = {"en": "en", "ta": "ta", "hi": "hi"}


def norm(lang: str | None) -> str:
    return lang if lang in LANGUAGES else "en"


def language_line(code: str) -> str:
    code = norm(code)
    if code == "en":
        return ""
    return (f"Write all text for the user in {LANGUAGES[code]} ({NATIVE[code]}), in simple everyday spoken "
            f"{LANGUAGES[code]}. Keep clause numbers, amounts (like Rs. 12,500), percentages and dates in digits "
            f"exactly as in the document. Common English words people use in {LANGUAGES[code]} speech "
            f"(rent, deposit, notice, EMI, clause) may stay in English.")


_P: dict[str, dict[str, str]] = {
    "not_found": {
        "en": "This agreement does not mention that. You could ask the other party, or a lawyer, to be sure.",
        "ta": "இந்த ஒப்பந்தத்தில் அதைப் பற்றி எதுவும் இல்லை. உறுதியாகத் தெரிந்துகொள்ள மற்றவரிடமோ வழக்கறிஞரிடமோ கேளுங்கள்.",
        "hi": "इस अनुबंध में इसके बारे में कुछ नहीं लिखा है। पक्का जानने के लिए दूसरी पार्टी या किसी वकील से पूछें।",
    },
    "not_found_doc": {
        "en": "This document does not mention that.",
        "ta": "இந்த ஆவணத்தில் அதைப் பற்றி எதுவும் இல்லை.",
        "hi": "इस दस्तावेज़ में इसके बारे में कुछ नहीं लिखा है।",
    },
    "unverified": {
        "en": "I couldn't confirm an answer from the agreement's own words, so I won't guess. Try asking another way, or check with the other party or a lawyer.",
        "ta": "ஒப்பந்தத்தின் வார்த்தைகளில் இருந்து பதிலை உறுதிசெய்ய முடியவில்லை, அதனால் ஊகிக்க மாட்டேன். வேறு விதமாகக் கேளுங்கள், அல்லது மற்றவரிடமோ வழக்கறிஞரிடமோ கேளுங்கள்.",
        "hi": "अनुबंध के शब्दों से मैं जवाब पक्का नहीं कर पाया, इसलिए अंदाज़ा नहीं लगाऊँगा। दूसरे तरीके से पूछें, या दूसरी पार्टी या वकील से पूछें।",
    },
    "escalate": {
        "en": "This is important. Consider speaking to a lawyer or a trusted advisor before agreeing.",
        "ta": "இது முக்கியமானது. ஒப்புக்கொள்வதற்கு முன் ஒரு வழக்கறிஞரிடமோ நம்பகமான ஆலோசகரிடமோ பேசுங்கள்.",
        "hi": "यह ज़रूरी है। सहमति देने से पहले किसी वकील या भरोसेमंद सलाहकार से बात करें।",
    },
    "said_at": {"en": "At {id}, someone said:", "ta": "{id} நேரத்தில் சொன்னது:", "hi": "{id} पर कहा गया:"},
    "says": {"en": "{ref} says:", "ta": "{ref} சொல்வது:", "hi": "{ref} में लिखा है:"},
    "according": {"en": "According to {ref}, {text}", "ta": "{ref} படி, {text}", "hi": "{ref} के अनुसार, {text}"},
    "watch_generic": {"en": "Read this part carefully before you agree.",
                      "ta": "ஒப்புக்கொள்வதற்கு முன் இந்தப் பகுதியைக் கவனமாகப் படியுங்கள்.",
                      "hi": "सहमत होने से पहले यह हिस्सा ध्यान से पढ़ें।"},
    "fill_gap": {"en": "Fill the gap, from {cite}", "ta": "காலி இடத்தை நிரப்புங்கள் ({cite})", "hi": "खाली जगह भरें ({cite})"},
    "which_section": {"en": "Which section says this?", "ta": "இதை எந்தப் பகுதி சொல்கிறது?", "hi": "यह किस हिस्से में लिखा है?"},
    "no_such_clause": {"en": "This document does not have a {word} {id}.", "ta": "இந்த ஆவணத்தில் {word} {id} இல்லை.", "hi": "इस दस्तावेज़ में {word} {id} नहीं है।"},
    "cant_find_part": {"en": "I couldn't find a part about {phrase} in this agreement.", "ta": "இந்த ஒப்பந்தத்தில் {phrase} பற்றிய பகுதி கிடைக்கவில்லை.", "hi": "इस अनुबंध में {phrase} के बारे में कोई हिस्सा नहीं मिला।"},
    "general_risks": {"en": "Okay, showing general risks.", "ta": "சரி, பொதுவான அபாயங்களைக் காட்டுகிறேன்.", "hi": "ठीक है, सामान्य जोखिम दिखा रहा हूँ।"},
    "overview": {"en": "This looks like {type}.", "ta": "இது {type} போலத் தெரிகிறது.", "hi": "यह {type} लगता है।"},
    "overview_generic": {"en": "Here is what this agreement says.", "ta": "இந்த ஒப்பந்தம் சொல்வது இதுதான்.", "hi": "यह अनुबंध यह कहता है।"},
    "sections": {"en": "It has {n} sections: {list}.", "ta": "இதில் {n} பகுதிகள் உள்ளன: {list}.", "hi": "इसमें {n} हिस्से हैं: {list}।"},
    "and": {"en": "and", "ta": "மற்றும்", "hi": "और"},
    "closing": {
        "en": "Want me to go deeper on any part? Tap the mic and ask, or try a quick check.",
        "ta": "ஏதாவது பகுதியை இன்னும் விரிவாகச் சொல்லட்டுமா? மைக்கைத் தட்டிக் கேளுங்கள், அல்லது ஒரு சிறிய சோதனை செய்யுங்கள்.",
        "hi": "क्या किसी हिस्से को और समझाऊँ? माइक दबाकर पूछें, या एक छोटी जाँच करें।",
    },
    "readback": {"en": "I heard {values}. Is that right?", "ta": "நான் கேட்டது: {values}. சரியா?", "hi": "मैंने सुना: {values}। क्या यह सही है?"},
    "rupees": {"en": "{n} rupees", "ta": "{n} ரூபாய்", "hi": "{n} रुपये"},
    "percent": {"en": "{n} percent", "ta": "{n} சதவீதம்", "hi": "{n} प्रतिशत"},
    "role_summary": {
        "en": "You are {role}. {n} clauses matter most for you; the first is {ref}: {reason}",
        "ta": "நீங்கள் {role}. உங்களுக்கு {n} பிரிவுகள் முக்கியம்; முதலாவது {ref}: {reason}",
        "hi": "आप {role} हैं। आपके लिए {n} क्लॉज़ सबसे अहम हैं; पहला {ref}: {reason}",
    },
    "role_summary_none": {
        "en": "You are {role}. Nothing here stands out as risky for you, but still read the key terms.",
        "ta": "நீங்கள் {role}. உங்களுக்கு அபாயமாகத் தோன்றும் எதுவும் இல்லை; ஆனாலும் முக்கிய விதிகளைப் படியுங்கள்.",
        "hi": "आप {role} हैं। आपके लिए कुछ खास जोखिम भरा नहीं दिखता, फिर भी मुख्य शर्तें पढ़ें।",
    },
    "role_cleared": {
        "en": "Okay, showing general risks.",
        "ta": "சரி, பொதுவான அபாயங்களைக் காட்டுகிறேன்.",
        "hi": "ठीक है, सामान्य जोखिम दिखा रहा हूँ।",
    },
    "role_set": {
        "en": "Got it. I've adjusted the risks for you as {role}.",
        "ta": "சரி. {role} என்ற முறையில் உங்களுக்கான அபாயங்களை மாற்றியுள்ளேன்.",
        "hi": "ठीक है। {role} के तौर पर आपके लिए जोखिम बदल दिए हैं।",
    },
    "quiz_intro": {
        "en": "Quick check: {n} questions. Answer by tapping, or say A, B or C.",
        "ta": "சிறிய சோதனை: {n} கேள்விகள். தட்டியோ, A, B அல்லது C என்று சொல்லியோ பதில் சொல்லுங்கள்.",
        "hi": "छोटी जाँच: {n} सवाल। टैप करके या A, B या C बोलकर जवाब दें।",
    },
    "quiz_right": {"en": "That's right.", "ta": "சரியான பதில்.", "hi": "सही जवाब।"},
    "quiz_wrong": {
        "en": "Not quite. The answer is {letter}, {option}. {explain}",
        "ta": "இல்லை. சரியான பதில் {letter}, {option}. {explain}",
        "hi": "नहीं। सही जवाब है {letter}, {option}। {explain}",
    },
    "quiz_score": {"en": "You got {score} of {total}.", "ta": "{total} இல் {score} சரி.", "hi": "आपके {total} में से {score} सही हैं।"},
    "quiz_well": {"en": "Well done.", "ta": "நன்று!", "hi": "बहुत बढ़िया।"},
    "quiz_more": {
        "en": "Tap any clause chip to hear it again, or ask me about it.",
        "ta": "மீண்டும் கேட்க எந்த பிரிவையும் தட்டுங்கள், அல்லது என்னிடம் கேளுங்கள்.",
        "hi": "दोबारा सुनने के लिए किसी भी क्लॉज़ पर टैप करें, या मुझसे पूछें।",
    },
    "quiz_unclear": {
        "en": "Sorry, I didn't catch your answer. Say A, B or C, or tap one.",
        "ta": "மன்னிக்கவும், உங்கள் பதில் புரியவில்லை. A, B அல்லது C என்று சொல்லுங்கள், அல்லது தட்டுங்கள்.",
        "hi": "माफ़ कीजिए, जवाब समझ नहीं आया। A, B या C बोलें, या टैप करें।",
    },
    "quiz_is_it": {"en": "Is it {choices}?", "ta": "{choices} — எது?", "hi": "{choices} — कौन सा?"},
    "blank": {"en": "blank", "ta": "காலி இடம்", "hi": "खाली जगह"},
    "nowhere_back": {"en": "There is nowhere to go back to yet.", "ta": "திரும்பிப் போக இன்னும் எதுவும் இல்லை.", "hi": "अभी वापस जाने के लिए कुछ नहीं है।"},
    "last_clause": {"en": "That was the last clause.", "ta": "அதுதான் கடைசிப் பிரிவு.", "hi": "यह आख़िरी क्लॉज़ था।"},
}

HEADINGS = {
    "Overview": {"ta": "சுருக்கம்", "hi": "सारांश"},
    "What this is": {"ta": "இது என்ன", "hi": "यह क्या है"},
    "What you pay": {"ta": "நீங்கள் செலுத்த வேண்டியது", "hi": "आपको क्या चुकाना है"},
    "What you must do": {"ta": "நீங்கள் செய்ய வேண்டியது", "hi": "आपको क्या करना है"},
    "How it ends": {"ta": "இது எப்படி முடிகிறது", "hi": "यह कैसे ख़त्म होता है"},
    "Things to watch": {"ta": "கவனிக்க வேண்டியவை", "hi": "ध्यान देने वाली बातें"},
    "For you": {"ta": "உங்களுக்கு", "hi": "आपके लिए"},
    "Your turn": {"ta": "இப்போது நீங்கள்", "hi": "अब आपकी बारी"},
    "Key points": {"ta": "முக்கிய விஷயங்கள்", "hi": "मुख्य बातें"},
    "What it concludes": {"ta": "முடிவு", "hi": "निष्कर्ष"},
    "Section by section": {"ta": "பகுதி பகுதியாக", "hi": "हिस्सा-दर-हिस्सा"},
}

SEVERITY = {"red": {"en": "Red", "ta": "சிவப்பு", "hi": "लाल"},
            "amber": {"en": "Amber", "ta": "மஞ்சள்", "hi": "पीला"},
            "green": {"en": "Green", "ta": "பச்சை", "hi": "हरा"}}

TYPES = {
    "rental": {"en": "a rental agreement", "ta": "ஒரு வாடகை ஒப்பந்தம்", "hi": "एक किराया अनुबंध"},
    "employment": {"en": "an employment or internship offer", "ta": "ஒரு வேலை அல்லது இன்டர்ன்ஷிப் ஆஃபர்", "hi": "एक नौकरी या इंटर्नशिप ऑफ़र"},
    "loan": {"en": "a loan agreement", "ta": "ஒரு கடன் ஒப்பந்தம்", "hi": "एक लोन अनुबंध"},
    "insurance": {"en": "an insurance policy", "ta": "ஒரு காப்பீட்டுப் பாலிசி", "hi": "एक बीमा पॉलिसी"},
    "terms_of_service": {"en": "terms of service", "ta": "சேவை விதிமுறைகள்", "hi": "सेवा की शर्तें"},
    "other": {"en": "an agreement", "ta": "ஒரு ஒப்பந்தம்", "hi": "एक अनुबंध"},
}

ROLE_NAMES = {
    "tenant": {"en": "the tenant", "ta": "வாடகைதாரர்", "hi": "किरायेदार"},
    "owner": {"en": "the owner", "ta": "உரிமையாளர்", "hi": "मकान मालिक"},
    "student": {"en": "a student or intern", "ta": "மாணவர் அல்லது இன்டர்ன்", "hi": "छात्र या इंटर्न"},
    "employee": {"en": "an employee", "ta": "ஊழியர்", "hi": "कर्मचारी"},
    "borrower": {"en": "the borrower", "ta": "கடன் வாங்குபவர்", "hi": "उधार लेने वाले"},
    "guarantor": {"en": "the guarantor", "ta": "ஜாமீன்தாரர்", "hi": "गारंटर"},
    "policyholder": {"en": "the policyholder", "ta": "பாலிசிதாரர்", "hi": "पॉलिसीधारक"},
    "nominee": {"en": "the nominee", "ta": "நாமினி", "hi": "नॉमिनी"},
    "user": {"en": "the person signing", "ta": "கையெழுத்திடுபவர்", "hi": "साइन करने वाले"},
    "business": {"en": "the business or provider", "ta": "நிறுவனம் அல்லது சேவை வழங்குநர்", "hi": "कंपनी या सेवा देने वाले"},
}

# Clause/section names in speech: "Clause 6.3" -> "பிரிவு 6.3" / "क्लॉज़ 6.3"
LABELS = {"Clause": {"en": "Clause", "ta": "பிரிவு", "hi": "क्लॉज़"},
          "Section": {"en": "Section", "ta": "பகுதி", "hi": "हिस्सा"},
          "At": {"en": "At", "ta": "நேரம்", "hi": "समय"}}

# Rule-based and personalised risk reasons (English source text -> translations)
REASONS: dict[str, dict[str, str]] = {
    "Someone becomes personally responsible for paying if the main party does not.":
        {"ta": "முக்கிய நபர் பணம் செலுத்தாவிட்டால், வேறொருவர் தனிப்பட்ட முறையில் பொறுப்பாவார்.",
         "hi": "अगर मुख्य व्यक्ति भुगतान नहीं करता, तो कोई और निजी तौर पर ज़िम्मेदार होगा।"},
    "Money you paid can be kept by the other side if a condition is not met.":
        {"ta": "ஒரு நிபந்தனை நிறைவேறாவிட்டால், நீங்கள் கொடுத்த பணத்தை மற்றவர் வைத்துக்கொள்ளலாம்.",
         "hi": "कोई शर्त पूरी न होने पर आपका दिया पैसा दूसरी पार्टी रख सकती है।"},
    "You may have to pay a fixed amount if you leave before a set period.":
        {"ta": "குறிப்பிட்ட காலத்துக்கு முன் விலகினால், ஒரு நிலையான தொகை செலுத்த வேண்டியிருக்கும்.",
         "hi": "तय समय से पहले छोड़ने पर आपको एक तय रकम देनी पड़ सकती है।"},
    "The other side can change an important term on its own.":
        {"ta": "மற்றவர் ஒரு முக்கிய நிபந்தனையைத் தானாகவே மாற்றலாம்.",
         "hi": "दूसरी पार्टी अपनी मर्ज़ी से कोई ज़रूरी शर्त बदल सकती है।"},
    "Things you create even in your own time may belong to them.":
        {"ta": "உங்கள் சொந்த நேரத்தில் நீங்கள் உருவாக்குவதும் அவர்களுக்குச் சொந்தமாகலாம்.",
         "hi": "आप अपने खाली समय में जो बनाते हैं, वह भी उनका हो सकता है।"},
    "You give up a right you would normally have.":
        {"ta": "சாதாரணமாக உங்களுக்கு இருக்கும் ஒரு உரிமையை விட்டுக்கொடுக்கிறீர்கள்.",
         "hi": "आप एक ऐसा अधिकार छोड़ रहे हैं जो आम तौर पर आपके पास होता।"},
    "This involves transferring ownership of property.":
        {"ta": "இதில் சொத்தின் உரிமை மாற்றம் அடங்கியுள்ளது.", "hi": "इसमें संपत्ति का मालिकाना हक़ बदलना शामिल है।"},
    "There is a minimum period; leaving earlier can cost you.":
        {"ta": "ஒரு குறைந்தபட்ச காலம் உள்ளது; அதற்கு முன் விலகினால் செலவாகும்.",
         "hi": "एक न्यूनतम अवधि है; उससे पहले छोड़ने पर पैसे लग सकते हैं।"},
    "It continues by itself unless someone gives notice in time.":
        {"ta": "யாரும் நேரத்தில் நோட்டீஸ் கொடுக்காவிட்டால் இது தானாகவே தொடரும்.",
         "hi": "समय पर नोटिस न देने पर यह अपने आप चलता रहेगा।"},
    "Paying late adds extra charges.":
        {"ta": "தாமதமாகச் செலுத்தினால் கூடுதல் கட்டணம் உண்டு.", "hi": "देर से भुगतान करने पर अतिरिक्त शुल्क लगता है।"},
    "The amount goes up by a fixed percentage later.":
        {"ta": "தொகை பின்னர் ஒரு குறிப்பிட்ட சதவீதம் உயரும்.", "hi": "रकम बाद में एक तय प्रतिशत से बढ़ जाती है।"},
    "Paying off early costs extra.":
        {"ta": "முன்கூட்டியே அடைத்தால் கூடுதல் செலவு.", "hi": "जल्दी चुकाने पर अतिरिक्त पैसे लगते हैं।"},
    "Money can be recovered or deducted from what you are owed.":
        {"ta": "உங்களுக்குத் தர வேண்டிய பணத்திலிருந்து தொகை பிடிக்கப்படலாம்.",
         "hi": "आपको मिलने वाले पैसे में से रकम काटी जा सकती है।"},
    "Your goods or property are pledged as security for the loan.":
        {"ta": "உங்கள் பொருட்கள் அல்லது சொத்து கடனுக்குப் பிணையாக வைக்கப்படுகின்றன.",
         "hi": "आपका सामान या संपत्ति लोन के लिए गिरवी रखी जाती है।"},
    "The whole amount can be demanded at once if you default.":
        {"ta": "தவணை தவறினால் முழுத் தொகையையும் ஒரே நேரத்தில் கேட்கலாம்.",
         "hi": "क़िस्त चूकने पर पूरी रकम एक साथ माँगी जा सकती है।"},
    "Disputes must go through a specific process or place.":
        {"ta": "தகராறுகள் ஒரு குறிப்பிட்ட முறை அல்லது இடத்தின் வழியாகவே தீர்க்கப்பட வேண்டும்.",
         "hi": "विवाद एक तय प्रक्रिया या जगह से ही सुलझाने होंगे।"},
    "Your personal information can be shared with others.":
        {"ta": "உங்கள் தனிப்பட்ட தகவல்கள் மற்றவர்களுடன் பகிரப்படலாம்.", "hi": "आपकी निजी जानकारी दूसरों के साथ साझा की जा सकती है।"},
    "You may have to cover the other side's losses.":
        {"ta": "மற்றவரின் நஷ்டத்தை நீங்கள் ஈடுகட்ட வேண்டியிருக்கும்.", "hi": "आपको दूसरी पार्टी का नुक़सान भरना पड़ सकता है।"},
    "As a tenant, moving out before the lock-in ends would cost you money.":
        {"ta": "வாடகைதாரராக, லாக்-இன் முடிவதற்கு முன் காலி செய்தால் உங்களுக்குப் பணச் செலவு.",
         "hi": "किरायेदार के तौर पर, लॉक-इन ख़त्म होने से पहले घर छोड़ने पर आपको पैसे देने होंगे।"},
    "As a tenant, you could lose part of your deposit.":
        {"ta": "வாடகைதாரராக, உங்கள் டெபாசிட்டில் ஒரு பகுதியை இழக்கலாம்.", "hi": "किरायेदार के तौर पर, आप अपने डिपॉज़िट का हिस्सा खो सकते हैं।"},
    "Deductions come out of your deposit.":
        {"ta": "பிடித்தங்கள் உங்கள் டெபாசிட்டிலிருந்து எடுக்கப்படும்.", "hi": "कटौती आपके डिपॉज़िट से होगी।"},
    "Your rent goes up by a fixed percentage.":
        {"ta": "உங்கள் வாடகை ஒரு குறிப்பிட்ட சதவீதம் உயரும்.", "hi": "आपका किराया एक तय प्रतिशत से बढ़ेगा।"},
    "Paying rent late adds charges for you.":
        {"ta": "வாடகையைத் தாமதமாகச் செலுத்தினால் உங்களுக்குக் கூடுதல் கட்டணம்.", "hi": "किराया देर से देने पर आपको अतिरिक्त शुल्क देना होगा।"},
    "It renews by itself, so you must give notice in time to leave.":
        {"ta": "இது தானாகவே புதுப்பிக்கப்படும், அதனால் விலக நேரத்தில் நோட்டீஸ் கொடுக்க வேண்டும்.",
         "hi": "यह अपने आप रिन्यू होता है, इसलिए छोड़ने के लिए समय पर नोटिस देना होगा।"},
    "This protects you as the owner: the tenant must stay for the minimum period.":
        {"ta": "உரிமையாளராக இது உங்களைப் பாதுகாக்கிறது: வாடகைதாரர் குறைந்தபட்ச காலம் தங்க வேண்டும்.",
         "hi": "मकान मालिक के तौर पर यह आपकी रक्षा करता है: किरायेदार को न्यूनतम अवधि तक रहना होगा।"},
    "This protects you as the owner if the tenant leaves early.":
        {"ta": "வாடகைதாரர் முன்கூட்டியே விலகினால் இது உரிமையாளரான உங்களைப் பாதுகாக்கிறது.",
         "hi": "किरायेदार के जल्दी छोड़ने पर यह मकान मालिक के तौर पर आपकी रक्षा करता है।"},
    "This lets you, the owner, recover costs from the deposit.":
        {"ta": "இதன் மூலம் உரிமையாளரான நீங்கள் டெபாசிட்டிலிருந்து செலவுகளை எடுக்கலாம்.",
         "hi": "इससे आप, मकान मालिक, डिपॉज़िट से ख़र्च वसूल सकते हैं।"},
    "Your rent income goes up on renewal.":
        {"ta": "புதுப்பிக்கும்போது உங்கள் வாடகை வருமானம் உயரும்.", "hi": "रिन्यू होने पर आपकी किराये की आमदनी बढ़ती है।"},
    "This protects you, the owner, against late rent.":
        {"ta": "தாமதமான வாடகையிலிருந்து இது உரிமையாளரான உங்களைப் பாதுகாக்கிறது.", "hi": "यह देर से मिलने वाले किराये से आपकी, मकान मालिक की, रक्षा करता है।"},
    "As a student, a service bond can tie you down for years or cost you a large amount.":
        {"ta": "மாணவராக, ஒரு சர்வீஸ் பாண்ட் உங்களைப் பல ஆண்டுகள் கட்டிப்போடலாம் அல்லது பெரிய தொகை செலவாகலாம்.",
         "hi": "छात्र के तौर पर, सर्विस बॉन्ड आपको सालों तक बाँध सकता है या बड़ी रकम ले सकता है।"},
    "As a student, a minimum period may clash with your studies or plans.":
        {"ta": "மாணவராக, ஒரு குறைந்தபட்ச காலம் உங்கள் படிப்பு அல்லது திட்டங்களுடன் மோதலாம்.",
         "hi": "छात्र के तौर पर, न्यूनतम अवधि आपकी पढ़ाई या योजनाओं से टकरा सकती है।"},
    "Your own projects and college work could end up belonging to them.":
        {"ta": "உங்கள் சொந்த ப்ராஜெக்ட்களும் கல்லூரி வேலைகளும் அவர்களுக்குச் சொந்தமாகலாம்.",
         "hi": "आपके अपने प्रोजेक्ट और कॉलेज का काम भी उनका हो सकता है।"},
    "Money can be recovered from your stipend.":
        {"ta": "உங்கள் உதவித்தொகையிலிருந்து பணம் பிடிக்கப்படலாம்.", "hi": "आपके स्टाइपेंड से पैसे काटे जा सकते हैं।"},
    "Money can be recovered from your salary.":
        {"ta": "உங்கள் சம்பளத்திலிருந்து பணம் பிடிக்கப்படலாம்.", "hi": "आपकी सैलरी से पैसे काटे जा सकते हैं।"},
    "Someone you know becomes responsible if you cannot repay.":
        {"ta": "நீங்கள் திருப்பிச் செலுத்த முடியாவிட்டால், உங்களுக்குத் தெரிந்த ஒருவர் பொறுப்பாவார்.",
         "hi": "आप न चुका पाएँ तो आपका कोई जानने वाला ज़िम्मेदार होगा।"},
    "Your interest, and so your EMI, can go up without your agreement.":
        {"ta": "உங்கள் சம்மதம் இல்லாமலே வட்டியும், அதனால் EMI-யும் உயரலாம்.",
         "hi": "आपकी सहमति के बिना ब्याज, और इसलिए EMI, बढ़ सकती है।"},
    "Missing payments can make the whole loan due at once.":
        {"ta": "தவணைகள் தவறினால் முழுக் கடனையும் ஒரே நேரத்தில் கட்ட வேண்டியிருக்கும்.",
         "hi": "क़िस्तें चूकने पर पूरा लोन एक साथ चुकाना पड़ सकता है।"},
    "Paying off early costs you extra.":
        {"ta": "முன்கூட்டியே அடைத்தால் உங்களுக்குக் கூடுதல் செலவு.", "hi": "जल्दी चुकाने पर आपको अतिरिक्त पैसे देने होंगे।"},
    "As the guarantor, you would have to pay the full loan if the borrower does not.":
        {"ta": "ஜாமீன்தாரராக, கடன் வாங்கியவர் செலுத்தாவிட்டால் முழுக் கடனையும் நீங்கள் செலுத்த வேண்டும்.",
         "hi": "गारंटर के तौर पर, उधार लेने वाला न चुकाए तो पूरा लोन आपको चुकाना होगा।"},
    "As the guarantor, you could be asked to pay everything at once.":
        {"ta": "ஜாமீன்தாரராக, எல்லாவற்றையும் ஒரே நேரத்தில் செலுத்தச் சொல்லலாம்.",
         "hi": "गारंटर के तौर पर, आपसे सब कुछ एक साथ चुकाने को कहा जा सकता है।"},
    "The borrower's goods are pledged, but you are still personally responsible.":
        {"ta": "கடன் வாங்கியவரின் பொருட்கள் பிணையாக உள்ளன, ஆனாலும் நீங்கள் தனிப்பட்ட முறையில் பொறுப்பு.",
         "hi": "उधार लेने वाले का सामान गिरवी है, फिर भी आप निजी तौर पर ज़िम्मेदार हैं।"},
    'If you and the owner disagree, this decides where and how it is settled.':
        {'ta': 'நீங்களும் உரிமையாளரும் முரண்பட்டால், அது எங்கே எப்படித் தீர்க்கப்படும் என்பதை இது முடிவு செய்கிறது.', 'hi': 'अगर आप और मकान मालिक में असहमति हो, तो यह तय करता है कि मामला कहाँ और कैसे सुलझेगा।'},
    "You could have to cover the owner's losses or costs.":
        {'ta': 'உரிமையாளரின் இழப்புகள் அல்லது செலவுகளை நீங்கள் ஏற்க வேண்டியிருக்கலாம்.', 'hi': 'आपको मकान मालिक के नुकसान या खर्च उठाने पड़ सकते हैं।'},
    'It renews by itself, so give notice in time if you want the room back.':
        {'ta': 'இது தானாகவே புதுப்பிக்கப்படும்; அறை திரும்ப வேண்டுமென்றால் சரியான நேரத்தில் நோட்டீஸ் கொடுங்கள்.', 'hi': 'यह अपने आप रिन्यू होता है, इसलिए कमरा वापस चाहिए तो समय पर नोटिस दें।'},
    'Disputes go to a process the agreement fixes in advance.':
        {'ta': 'தகராறுகள் ஒப்பந்தம் முன்பே நிர்ணயித்த முறைக்குச் செல்லும்.', 'hi': 'विवाद अनुबंध में पहले से तय प्रक्रिया से सुलझेंगे।'},
    'Leaving before the bond period ends could cost you a large amount.':
        {'ta': 'பாண்ட் காலம் முடிவதற்கு முன் விலகினால் உங்களுக்குப் பெரிய தொகை செலவாகலாம்.', 'hi': 'बॉन्ड की अवधि ख़त्म होने से पहले छोड़ने पर आपको बड़ी रकम चुकानी पड़ सकती है।'},
    'You must stay for a minimum period.':
        {'ta': 'நீங்கள் குறைந்தபட்சக் காலம் தங்கியிருக்க வேண்டும்.', 'hi': 'आपको एक न्यूनतम अवधि तक रुकना होगा।'},
    'Work you do in your own time could belong to the employer.':
        {'ta': 'உங்கள் சொந்த நேரத்தில் செய்யும் வேலை முதலாளிக்குச் சொந்தமாகலாம்.', 'hi': 'अपने समय में किया गया काम भी नियोक्ता का हो सकता है।'},
    'Disputes with the employer go to a fixed place or process.':
        {'ta': 'முதலாளியுடனான தகராறுகள் நிர்ணயிக்கப்பட்ட இடம் அல்லது முறைக்குச் செல்லும்.', 'hi': 'नियोक्ता से विवाद एक तय जगह या प्रक्रिया से सुलझेंगे।'},
    'Disputes go to a fixed place or process, which may be far from you.':
        {'ta': 'தகராறுகள் நிர்ணயிக்கப்பட்ட இடம் அல்லது முறைக்குச் செல்லும்; அது உங்களுக்குத் தொலைவில் இருக்கலாம்.', 'hi': 'विवाद एक तय जगह या प्रक्रिया से सुलझेंगे, जो आपसे दूर हो सकती है।'},
    'Late instalments add penal interest for you.':
        {'ta': 'தவணை தாமதமானால் உங்களுக்கு அபராத வட்டி சேரும்.', 'hi': 'किस्त देर से देने पर आप पर दंड ब्याज लगेगा।'},
    'Your goods or stock are pledged: the lender can take them if you default.':
        {'ta': 'உங்கள் பொருட்கள் அல்லது சரக்கு அடமானம் வைக்கப்பட்டுள்ளன: நீங்கள் கட்டத் தவறினால் கடன் கொடுத்தவர் அவற்றை எடுக்கலாம்.', 'hi': 'आपका सामान या स्टॉक गिरवी है: चूकने पर ऋणदाता उसे ले सकता है।'},
    'Disputes with the lender go to a fixed place or process.':
        {'ta': 'கடன் கொடுத்தவருடனான தகராறுகள் நிர்ணயிக்கப்பட்ட இடம் அல்லது முறைக்குச் செல்லும்.', 'hi': 'ऋणदाता से विवाद एक तय जगह या प्रक्रिया से सुलझेंगे।'},
    'The lender can change the loan terms, and you still guarantee all of it.':
        {'ta': 'கடன் கொடுத்தவர் கடன் விதிகளை மாற்றலாம்; அப்போதும் முழுவதற்கும் நீங்கள் உத்தரவாதம்.', 'hi': 'ऋणदाता लोन की शर्तें बदल सकता है, और फिर भी पूरी रकम की गारंटी आपकी है।'},
    'Penal interest on missed instalments adds to what you may have to pay.':
        {'ta': 'தவறிய தவணைகளுக்கான அபராத வட்டி நீங்கள் செலுத்த வேண்டிய தொகையைக் கூட்டும்.', 'hi': 'छूटी किस्तों पर दंड ब्याज, आपको चुकानी पड़ सकने वाली रकम बढ़ा देता है।'},
    'This is a charge for the borrower, not you.':
        {'ta': 'இது கடன் வாங்குபவருக்கான கட்டணம், உங்களுக்கு அல்ல.', 'hi': 'यह शुल्क उधार लेने वाले पर है, आप पर नहीं।'},
    'The insurer can change the terms or premium without asking you.':
        {'ta': 'காப்பீட்டு நிறுவனம் உங்களைக் கேட்காமல் விதிகளையோ பிரீமியத்தையோ மாற்றலாம்.', 'hi': 'बीमा कंपनी आपसे पूछे बिना शर्तें या प्रीमियम बदल सकती है।'},
    'You give up a right you might need when you claim.':
        {'ta': 'க்ளெய்ம் செய்யும்போது உங்களுக்குத் தேவைப்படக்கூடிய ஓர் உரிமையை விட்டுக்கொடுக்கிறீர்கள்.', 'hi': 'आप एक ऐसा अधिकार छोड़ते हैं जो क्लेम के समय ज़रूरी हो सकता है।'},
    'The policy renews and the premium is charged by itself unless you stop it.':
        {'ta': 'நீங்கள் நிறுத்தாவிட்டால் பாலிசி புதுப்பிக்கப்பட்டு பிரீமியம் தானாகவே வசூலிக்கப்படும்.', 'hi': 'आप न रोकें तो पॉलिसी रिन्यू होगी और प्रीमियम अपने आप कटेगा।'},
    'Money can be deducted from what the insurer pays you.':
        {'ta': 'காப்பீட்டு நிறுவனம் உங்களுக்குக் கொடுக்கும் தொகையிலிருந்து பணம் கழிக்கப்படலாம்.', 'hi': 'बीमा कंपनी जो रकम देगी, उसमें से पैसे काटे जा सकते हैं।'},
    'Your personal and health information can be shared.':
        {'ta': 'உங்கள் தனிப்பட்ட மற்றும் உடல்நலத் தகவல்கள் பகிரப்படலாம்.', 'hi': 'आपकी निजी और स्वास्थ्य जानकारी साझा की जा सकती है।'},
    'Claim disputes go to a fixed process before any court.':
        {'ta': 'க்ளெய்ம் தகராறுகள் நீதிமன்றத்துக்கு முன் ஒரு நிர்ணயிக்கப்பட்ட முறைக்குச் செல்லும்.', 'hi': 'क्लेम के विवाद अदालत से पहले एक तय प्रक्रिया से गुज़रेंगे।'},
    'A late premium can cost you extra or stop your cover.':
        {'ta': 'பிரீமியம் தாமதமானால் கூடுதல் செலவாகலாம் அல்லது காப்பீடு நின்றுவிடலாம்.', 'hi': 'प्रीमियम देर से देने पर ज़्यादा पैसे लग सकते हैं या कवर रुक सकता है।'},
    'A right you would need to make a claim may have been given up.':
        {'ta': 'க்ளெய்ம் செய்ய உங்களுக்குத் தேவையான ஓர் உரிமை விட்டுக்கொடுக்கப்பட்டிருக்கலாம்.', 'hi': 'क्लेम करने के लिए ज़रूरी एक अधिकार छोड़ा जा चुका हो सकता है।'},
    'If a claim is refused, this decides how you can challenge it.':
        {'ta': 'க்ளெய்ம் மறுக்கப்பட்டால், அதை நீங்கள் எப்படி எதிர்க்கலாம் என்பதை இது முடிவு செய்கிறது.', 'hi': 'अगर क्लेम ठुकराया जाए, तो यह तय करता है कि आप उसे कैसे चुनौती दे सकते हैं।'},
    'Deductions reduce what you would receive.':
        {'ta': 'கழிவுகள் நீங்கள் பெறும் தொகையைக் குறைக்கும்.', 'hi': 'कटौतियाँ आपको मिलने वाली रकम घटा देंगी।'},
    'Automatic renewal keeps the cover, and your benefit, running.':
        {'ta': 'தானியங்கிப் புதுப்பித்தல் காப்பீட்டையும் உங்கள் பலனையும் தொடரச் செய்கிறது.', 'hi': 'अपने आप रिन्यू होने से कवर, और आपका लाभ, चालू रहता है।'},
    'Your personal data can be shared with others.':
        {'ta': 'உங்கள் தனிப்பட்ட தரவு மற்றவர்களுடன் பகிரப்படலாம்.', 'hi': 'आपका निजी डेटा दूसरों के साथ साझा किया जा सकता है।'},
    'They can change the terms or price without your agreement.':
        {'ta': 'உங்கள் ஒப்புதல் இல்லாமல் அவர்கள் விதிகளையோ விலையையோ மாற்றலாம்.', 'hi': 'वे आपकी सहमति के बिना शर्तें या कीमत बदल सकते हैं।'},
    'You give up a right, such as going to court or a class action.':
        {'ta': 'நீதிமன்றம் செல்வது அல்லது கூட்டு வழக்கு போன்ற ஓர் உரிமையை நீங்கள் விட்டுக்கொடுக்கிறீர்கள்.', 'hi': 'आप अदालत जाने या सामूहिक मुकदमे जैसा कोई अधिकार छोड़ते हैं।'},
    'You could have to pay their costs or losses.':
        {'ta': 'அவர்களின் செலவுகளையோ இழப்புகளையோ நீங்கள் செலுத்த வேண்டியிருக்கலாம்.', 'hi': 'आपको उनके खर्च या नुकसान चुकाने पड़ सकते हैं।'},
    'It renews and charges you again unless you cancel in time.':
        {'ta': 'சரியான நேரத்தில் ரத்து செய்யாவிட்டால் இது புதுப்பிக்கப்பட்டு மீண்டும் கட்டணம் வசூலிக்கும்.', 'hi': 'समय पर रद्द न करें तो यह रिन्यू होकर फिर से पैसे काटेगा।'},
    'Disputes go to their chosen process or city.':
        {'ta': 'தகராறுகள் அவர்கள் தேர்ந்தெடுத்த முறை அல்லது நகரத்துக்குச் செல்லும்.', 'hi': 'विवाद उनकी चुनी प्रक्रिया या शहर में सुलझेंगे।'},
    'Paying late costs you extra.':
        {'ta': 'தாமதமாகச் செலுத்தினால் கூடுதல் செலவாகும்.', 'hi': 'देर से भुगतान करने पर ज़्यादा पैसे लगेंगे।'},
    'You could lose money you have already paid.':
        {'ta': 'ஏற்கெனவே செலுத்திய பணத்தை நீங்கள் இழக்கலாம்.', 'hi': 'आप पहले से दिए पैसे खो सकते हैं।'},
    'You are tied in for a minimum period.':
        {'ta': 'குறைந்தபட்சக் காலத்துக்கு நீங்கள் கட்டுப்பட்டிருக்கிறீர்கள்.', 'hi': 'आप एक न्यूनतम अवधि के लिए बंधे हैं।'},
    "You must handle customers' data as promised here, or you are exposed.":
        {'ta': 'வாடிக்கையாளர் தரவை இங்கே உறுதியளித்தபடி கையாள வேண்டும்; இல்லையெனில் நீங்கள் பொறுப்பாவீர்கள்.', 'hi': 'ग्राहकों का डेटा यहाँ किए वादे के मुताबिक संभालना होगा, वरना आप ज़िम्मेदार होंगे।'},
    'This gives you, the provider, room to change terms.':
        {'ta': 'சேவை வழங்குநரான உங்களுக்கு விதிகளை மாற்ற இது இடம் தருகிறது.', 'hi': 'यह आपको, सेवा देने वाले को, शर्तें बदलने की गुंजाइश देता है।'},
    'This limits claims against you.':
        {'ta': 'இது உங்களுக்கு எதிரான கோரிக்கைகளைக் கட்டுப்படுத்துகிறது.', 'hi': 'यह आपके ख़िलाफ़ दावों को सीमित करता है।'},
    'This protects you: the customer covers certain losses.':
        {'ta': 'இது உங்களைப் பாதுகாக்கிறது: சில இழப்புகளை வாடிக்கையாளர் ஏற்கிறார்.', 'hi': 'यह आपकी रक्षा करता है: कुछ नुकसान ग्राहक उठाता है।'},
    'Renewals keep the customer without a new sign-up.':
        {'ta': 'புதிதாகப் பதிவு செய்யாமலேயே புதுப்பித்தல் வாடிக்கையாளரைத் தக்கவைக்கிறது.', 'hi': 'रिन्यूअल से ग्राहक बिना नए साइन-अप के बना रहता है।'},
    'Disputes go to the process you chose.':
        {'ta': 'தகராறுகள் நீங்கள் தேர்ந்தெடுத்த முறைக்குச் செல்லும்.', 'hi': 'विवाद आपकी चुनी प्रक्रिया से सुलझेंगे।'},
    'This protects you against late payment.':
        {'ta': 'தாமதமான கட்டணத்திலிருந்து இது உங்களைப் பாதுகாக்கிறது.', 'hi': 'यह आपको देर से भुगतान से बचाता है।'},
}


def t(key: str, lang: str | None = "en", **kw) -> str:
    lang = norm(lang)
    entry = _P[key]
    return (entry.get(lang) or entry["en"]).format(**kw)


def heading(h: str, lang: str | None) -> str:
    lang = norm(lang)
    return h if lang == "en" else HEADINGS.get(h, {}).get(lang, h)


def severity(sev: str, lang: str | None) -> str:
    return SEVERITY[sev][norm(lang)]


def reason(text: str, lang: str | None) -> str:
    lang = norm(lang)
    return text if lang == "en" else REASONS.get(text, {}).get(lang, text)


def label(lbl: str, lang: str | None) -> str:
    return LABELS.get(lbl, {}).get(norm(lang), lbl)


def ref_id(clause_id: str, lbl: str, lang: str | None) -> str:
    lang = norm(lang)
    if clause_id == "preamble":
        return {"en": "The opening section", "ta": "தொடக்கப் பகுதி", "hi": "शुरुआती हिस्सा"}[lang]
    if clause_id == "signatures":
        return {"en": "The signature section", "ta": "கையொப்பப் பகுதி", "hi": "हस्ताक्षर वाला हिस्सा"}[lang]
    return f"{label(lbl, lang)} {clause_id}"


def ref(clause, lang: str | None) -> str:
    """Spoken/written name of a clause in the chosen language."""
    lang = norm(lang)
    if lang == "en":
        return clause.name
    if clause.clause_id == "preamble":
        return {"ta": "தொடக்கப் பகுதி", "hi": "शुरुआती हिस्सा"}[lang]
    if clause.clause_id == "signatures":
        return {"ta": "கையொப்பப் பகுதி", "hi": "हस्ताक्षर वाला हिस्सा"}[lang]
    return f"{label(clause.label, lang)} {clause.clause_id}"

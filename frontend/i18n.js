/* SaySure interface language: English, Tamil, Hindi.
   Strings are keyed by their English text, so the same table translates the static markup
   (applied by walking the page) and messages built in app.js / voice.js (via Lang.t). Quotes from
   the document itself are never translated: SaySure explains around them, it doesn't rewrite them. */
(() => {
  "use strict";
  const KEY = "saysure.language";
  const SPEECH = { en: "en-IN", ta: "ta-IN", hi: "hi-IN" };
  const NATIVE = { en: "English", ta: "தமிழ்", hi: "हिन्दी" };

  // English -> [Tamil, Hindi]
  const T = {
    "Get help": ["உதவி", "मदद"],
    "End session": ["முடி", "खत्म करें"],
    "SaySure explains what your documents and agreements say. It is not legal advice.":
      ["ஒப்பந்தம் என்ன சொல்கிறது என்பதை SaySure விளக்குகிறது. இது சட்ட ஆலோசனை அல்ல.",
       "SaySure बताता है कि अनुबंध में क्या लिखा है। यह कानूनी सलाह नहीं है।"],
    "Hear what you're signing.": ["நீங்கள் கையெழுத்திடுவதைக் கேளுங்கள்.", "जिस पर साइन कर रहे हैं, उसे सुनिए।"],
    "Give SaySure any agreement or document. It explains it out loud in plain words, in English, தமிழ் or हिन्दी, answers whatever you ask, and shows you the exact line behind every answer.":
      ["எந்த ஒப்பந்தத்தையும் ஆவணத்தையும் SaySure-இடம் கொடுங்கள். அதை எளிய சொற்களில் சத்தமாக விளக்கும், நீங்கள் கேட்பதற்குப் பதில் சொல்லும், ஒவ்வொரு பதிலுக்கும் பின்னாலுள்ள சரியான வரியைக் காட்டும்.",
       "कोई भी अनुबंध या दस्तावेज़ SaySure को दीजिए। वह उसे आसान शब्दों में बोलकर समझाता है, आपके हर सवाल का जवाब देता है, और हर जवाब के पीछे की सही लाइन दिखाता है।"],
    "Choose a PDF or photo": ["PDF அல்லது புகைப்படத்தைத் தேர்ந்தெடுங்கள்", "PDF या फ़ोटो चुनें"],
    "or drop it here. Scans and phone photos of paper work too.": ["அல்லது இங்கே விடுங்கள். ஸ்கேன், போன் புகைப்படமும் போதும்.", "या यहाँ छोड़ें। स्कैन और फ़ोन से ली गई फ़ोटो भी चलेगी।"],
    "No document handy? Hear one of ours.": ["ஆவணம் கையில் இல்லையா? எங்களுடையதில் ஒன்றைக் கேளுங்கள்.", "दस्तावेज़ पास नहीं? हमारा एक सुनिए।"],
    "Lock-in, deposit, notice": ["லாக்-இன், வைப்புத்தொகை, அறிவிப்பு", "लॉक-इन, जमा राशि, नोटिस"],
    "Stipend, bond, IP rights": ["உதவித்தொகை, பத்திரம், IP உரிமை", "स्टाइपेंड, बॉन्ड, IP अधिकार"],
    "Project report": ["திட்ட அறிக்கை", "प्रोजेक्ट रिपोर्ट"],
    "Not an agreement": ["ஒப்பந்தம் அல்ல", "अनुबंध नहीं"],
    "Main point, sections, dates": ["முக்கியக் கருத்து, பகுதிகள், தேதிகள்", "मुख्य बात, हिस्से, तारीखें"],
    "EMI, prepayment, guarantor": ["EMI, முன்கூட்டிச் செலுத்துதல், உத்தரவாதம்", "EMI, प्रीपेमेंट, गारंटर"],
    "SaySure says": ["SaySure சொல்வது", "SaySure कहता है"],
    "When the browser does the listening (no AI key, or as a backup), Chrome sends your voice to Google and Edge to Microsoft to turn it into text.":
      ["உலாவியே கேட்கும்போது (AI சாவி இல்லாதபோது அல்லது மாற்றாக), உங்கள் குரலை எழுத்தாக்க Chrome அதை Google-க்கும் Edge அதை Microsoft-க்கும் அனுப்பும்.",
       "जब ब्राउज़र सुनता है (AI कुंजी न होने पर या बैकअप के रूप में), तो आपकी आवाज़ को टेक्स्ट में बदलने के लिए Chrome उसे Google को और Edge उसे Microsoft को भेजता है।"],
    "Read photos and scans faster with AI": ["புகைப்படங்களையும் ஸ்கேன்களையும் AI மூலம் வேகமாகப் படி", "फ़ोटो और स्कैन AI से जल्दी पढ़ें"],
    "The image goes to the AI service as it is, so names and numbers on it are not hidden. Leave it off to read privately on this server.":
      ["படம் அப்படியே AI சேவைக்குச் செல்லும்; அதிலுள்ள பெயர்களும் எண்களும் மறைக்கப்படாது. இந்தச் சர்வரிலேயே தனிப்பட்ட முறையில் படிக்க இதை அணைத்தே வையுங்கள்.",
       "तस्वीर जैसी है वैसी ही AI सेवा को जाती है, इसलिए उस पर लिखे नाम और नंबर छिपाए नहीं जाते। इसी सर्वर पर निजी तौर पर पढ़ने के लिए इसे बंद रखें।"],
    "Reading the photo privately on this server. This can take up to a minute.":
      ["புகைப்படத்தை இந்தச் சர்வரிலேயே தனிப்பட்ட முறையில் படிக்கிறோம். ஒரு நிமிடம் வரை ஆகலாம்.",
       "फ़ोटो को इसी सर्वर पर निजी तौर पर पढ़ा जा रहा है। इसमें एक मिनट तक लग सकता है।"],
    "Paste the agreement or terms first.": ["முதலில் ஒப்பந்தத்தையோ விதிமுறைகளையோ ஒட்டுங்கள்.", "पहले अनुबंध या शर्तें चिपकाएँ।"],
    "That text is too short to explain. Paste the full agreement or terms.": ["விளக்க இந்த உரை மிகச் சிறியது. முழு ஒப்பந்தத்தையும் ஒட்டுங்கள்.", "समझाने के लिए यह टेक्स्ट बहुत छोटा है। पूरा अनुबंध चिपकाएँ।"],
    "Type or paste a link first.": ["முதலில் ஒரு இணைப்பைத் தட்டச்சு செய்யுங்கள் அல்லது ஒட்டுங்கள்.", "पहले एक लिंक लिखें या चिपकाएँ।"],
    "Use a link that starts with http:// or https://.": ["http:// அல்லது https:// என்று தொடங்கும் இணைப்பைப் பயன்படுத்துங்கள்.", "http:// या https:// से शुरू होने वाला लिंक दें।"],
    "SaySure reads PDFs and photos (JPG, PNG). For text, use Paste text.": ["SaySure PDF-களையும் புகைப்படங்களையும் (JPG, PNG) படிக்கும். உரைக்கு 'Paste text' பயன்படுத்துங்கள்.", "SaySure PDF और फ़ोटो (JPG, PNG) पढ़ता है। टेक्स्ट के लिए 'Paste text' इस्तेमाल करें।"],
    "Upload any agreement or document. SaySure explains it out loud in English, தமிழ் or हिन्दी, answers your questions, and shows the line behind every answer.":
      ["எந்த ஒப்பந்தத்தையும் ஆவணத்தையும் பதிவேற்றுங்கள். SaySure அதை எளிய சொற்களில் சத்தமாக விளக்கி, உங்கள் கேள்விகளுக்குப் பதில் சொல்லி, ஒவ்வொரு பதிலின் பின்னாலுள்ள வரியையும் காட்டும்.", "कोई भी अनुबंध या दस्तावेज़ अपलोड करें। SaySure उसे आसान शब्दों में बोलकर समझाता है, आपके सवालों का जवाब देता है, और हर जवाब के पीछे की लाइन दिखाता है।"],
    "The image goes to the AI as it is, names and numbers included. Leave it off to read it privately here.":
      ["படம் பெயர்கள், எண்களுடன் அப்படியே AI-க்குச் செல்லும். இங்கேயே தனிப்பட்ட முறையில் படிக்க இதை அணைத்தே வையுங்கள்.", "तस्वीर नाम और नंबरों समेत जैसी है वैसी AI को जाती है। यहीं निजी तौर पर पढ़ने के लिए इसे बंद रखें।"],
    "SaySure explains; it is not legal advice. For anything serious, talk to a lawyer first. These free government services can help:":
      ["SaySure விளக்கும்; இது சட்ட ஆலோசனை அல்ல. முக்கியமான எதற்கும் முதலில் வழக்கறிஞரிடம் பேசுங்கள். இந்த இலவச அரசு சேவைகள் உதவும்:", "SaySure समझाता है; यह कानूनी सलाह नहीं है। किसी भी गंभीर बात के लिए पहले वकील से बात करें। ये मुफ़्त सरकारी सेवाएँ मदद कर सकती हैं:"],
    "Without a key, SaySure uses the document's own words. A free key lets it explain in its own words and answer anything, still citing every line and checking every number.":
      ["சாவி இல்லாமல், SaySure ஆவணத்தின் சொற்களையே பயன்படுத்தும். இலவச சாவி இருந்தால் சொந்த சொற்களில் விளக்கி எதற்கும் பதில் சொல்லும்; ஒவ்வொரு வரியையும் மேற்கோள் காட்டி, ஒவ்வொரு எண்ணையும் சரிபார்க்கும்.", "बिना की के SaySure दस्तावेज़ के अपने शब्दों का इस्तेमाल करता है। मुफ़्त की से वह अपने शब्दों में समझाता है और हर सवाल का जवाब देता है, फिर भी हर लाइन का हवाला देता है और हर संख्या जाँचता है।"],
    "For a call with a landlord, employer or lender. SaySure writes down what was said, with times, and picks out the promises. Tell everyone first: secret recording is unfair and can be illegal.":
      ["வீட்டு உரிமையாளர், வேலை தருபவர் அல்லது கடன் தருபவருடனான அழைப்புக்கு. சொல்லப்பட்டதை நேரத்துடன் எழுதி, வாக்குறுதிகளைத் தனியாகக் காட்டும். முதலில் எல்லோரிடமும் சொல்லுங்கள்: ரகசியப் பதிவு நியாயமற்றது, சட்டவிரோதமாகவும் இருக்கலாம்.", "मकान-मालिक, नियोक्ता या कर्ज़ देने वाले से बातचीत के लिए। SaySure कही गई बातें समय के साथ लिखता है और वादे अलग से बताता है। पहले सबको बताएँ: छिपकर रिकॉर्ड करना गलत है और गैरकानूनी भी हो सकता है।"],
    "Choose the old or new version. SaySure tells you what changed, clause by clause.":
      ["பழைய அல்லது புதிய பதிப்பைத் தேர்ந்தெடுங்கள். என்ன மாறியது என்பதைப் பிரிவு வாரியாக SaySure சொல்லும்.", "पुराना या नया संस्करण चुनें। SaySure धारा-दर-धारा बताएगा कि क्या बदला।"],
    "Only this summary is shared: not the document, and no names or ID numbers.":
      ["இந்தச் சுருக்கம் மட்டுமே பகிரப்படும்: ஆவணமோ, பெயர்களோ, அடையாள எண்களோ அல்ல.", "सिर्फ़ यह सारांश साझा होगा: दस्तावेज़ नहीं, और कोई नाम या पहचान नंबर नहीं।"],
    "Deleted when you end the session":
      ["அமர்வை முடித்ததும் நீக்கப்படும்", "सत्र खत्म करते ही हटा दिया जाता है"],
    "Phone, PAN and Aadhaar hidden from the AI":
      ["போன், PAN, ஆதார் எண்கள் AI-க்குக் காட்டப்படாது", "फ़ोन, PAN और आधार AI से छिपे रहते हैं"],
    "Explains, never legal advice":
      ["விளக்கம் மட்டுமே, சட்ட ஆலோசனை அல்ல", "सिर्फ़ समझाता है, कानूनी सलाह नहीं"],
    "Voice typing in the browser uses Google (Chrome) or Microsoft (Edge).":
      ["உலாவியின் குரல் உள்ளீடு Google (Chrome) அல்லது Microsoft (Edge) சேவையைப் பயன்படுத்தும்.", "ब्राउज़र में आवाज़ से लिखने के लिए Google (Chrome) या Microsoft (Edge) का इस्तेमाल होता है।"],
    "Basic mode: answers use the document's own words. Add a free AI key for fuller explanations.":
      ["அடிப்படை முறை: பதில்கள் ஆவணத்தின் சொற்களிலேயே. முழுமையான விளக்கத்துக்கு இலவச AI சாவியைச் சேர்க்கவும்.", "बेसिक मोड: जवाब दस्तावेज़ के अपने शब्दों में। पूरे स्पष्टीकरण के लिए मुफ़्त AI की जोड़ें।"],
    "Your answer": ["உங்கள் பதில்", "आपका जवाब"],
    "Not in the document": ["ஆவணத்தில் இல்லை", "दस्तावेज़ में नहीं"],
    "Spoken answer": ["சொல்லப்படும் பதில்", "बोला गया जवाब"],
    "Spoken briefing": ["சொல்லப்படும் சுருக்கம்", "बोली गई जानकारी"],
    "of": ["/", "/"],
    "Rental agreement": ["வாடகை ஒப்பந்தம்", "किराया अनुबंध"],
    "Leave before 6 months and you lose Rs. 25,000 of your deposit.": ["6 மாதத்துக்குள் வெளியேறினால், வைப்புத்தொகையில் Rs. 25,000 இழப்பீர்கள்.", "6 महीने से पहले छोड़ा तो जमा राशि में से Rs. 25,000 कट जाएँगे।"],
    "Take the job and quit within two years, and you owe Rs. 1,50,000.": ["வேலையை ஏற்று இரண்டு வருடத்துக்குள் விலகினால், Rs. 1,50,000 செலுத்த வேண்டும்.", "नौकरी लेकर दो साल के अंदर छोड़ी तो Rs. 1,50,000 देने होंगे।"],
    "Pay the loan off in the first year and you are charged 4% extra.": ["முதல் வருடத்திலேயே கடனை அடைத்தால் 4% கூடுதல் கட்டணம்.", "पहले साल में लोन चुकाया तो 4% ज़्यादा देना होगा।"],
    "The paper": ["மூல ஆவணம்", "मूल दस्तावेज़"],
    "See the paper": ["மூல ஆவணத்தைப் பார்", "मूल दस्तावेज़ देखें"],
    "Explain this": ["இதை விளக்கு", "इसे समझाओ"],
    "Serious": ["முக்கியம்", "गंभीर"], "Check": ["சரிபார்", "जाँचें"], "Check this": ["சரிபாருங்கள்", "जाँच लें"], "Fine": ["சரி", "ठीक"],
    "If I leave after 4 months, what do I pay?": ["4 மாதம் கழித்து வெளியேறினால் எவ்வளவு கட்ட வேண்டும்?", "4 महीने बाद छोड़ूँ तो कितना देना होगा?"],
    "When is rent due?": ["வாடகை எப்போது கட்ட வேண்டும்?", "किराया कब देना है?"],
    "How long is the notice period?": ["அறிவிப்புக் காலம் எவ்வளவு?", "नोटिस अवधि कितनी है?"],
    "What are the risks?": ["என்ன அபாயங்கள் உள்ளன?", "क्या जोखिम हैं?"],
    "If I leave after 6 months, what happens?": ["6 மாதம் கழித்து விலகினால் என்ன ஆகும்?", "6 महीने बाद छोड़ूँ तो क्या होगा?"],
    "What is my stipend?": ["என் உதவித்தொகை எவ்வளவு?", "मेरा स्टाइपेंड कितना है?"],
    "Summarise this for me": ["இதைச் சுருக்கமாகச் சொல்லுங்கள்", "इसका सार बताइए"],
    "Can I prepay the loan after 6 months?": ["6 மாதம் கழித்துக் கடனை முன்கூட்டி அடைக்கலாமா?", "क्या 6 महीने बाद लोन पहले चुका सकता हूँ?"],
    "What happens if I miss two instalments?": ["இரண்டு தவணை தவறினால் என்ன ஆகும்?", "दो किस्तें छूट गईं तो क्या होगा?"],
    "What is the EMI?": ["EMI எவ்வளவு?", "EMI कितनी है?"],
    "What is the main point?": ["முக்கியக் கருத்து என்ன?", "मुख्य बात क्या है?"],
    "What should happen next?": ["அடுத்து என்ன நடக்க வேண்டும்?", "आगे क्या होना चाहिए?"],
    "Explain every section": ["ஒவ்வொரு பகுதியையும் விளக்கு", "हर हिस्सा समझाओ"],
    "Explain every clause": ["ஒவ்வொரு பிரிவையும் விளக்கு", "हर क्लॉज़ समझाओ"],
    "What must I do?": ["நான் என்ன செய்ய வேண்டும்?", "मुझे क्या करना है?"],
    "What was promised?": ["என்ன வாக்குறுதி கொடுக்கப்பட்டது?", "क्या वादा किया गया?"],
    "When will I get the deposit back?": ["வைப்புத்தொகை எப்போது திரும்ப வரும்?", "जमा राशि कब वापस मिलेगी?"],
    "Can they share my data?": ["என் தரவைப் பகிரலாமா?", "क्या वे मेरा डेटा साझा कर सकते हैं?"],
    "How do I cancel?": ["எப்படி ரத்து செய்வது?", "कैसे रद्द करूँ?"],
    "What is not covered?": ["எது காப்பீட்டில் இல்லை?", "क्या कवर नहीं है?"],
    "How do I make a claim?": ["கோரிக்கை எப்படிச் செய்வது?", "क्लेम कैसे करूँ?"],
    "Upload a rental agreement, offer letter, loan or policy. SaySure reads it out to you in plain words: what you pay, what you must do and what to watch out for. Then just ask, out loud. Every answer shows the clause it came from.":
      ["வாடகை ஒப்பந்தம், வேலை வாய்ப்புக் கடிதம், கடன் அல்லது பாலிசியைப் பதிவேற்றுங்கள். நீங்கள் என்ன செலுத்த வேண்டும், என்ன செய்ய வேண்டும், எதில் கவனமாக இருக்க வேண்டும் என்பதை SaySure எளிய சொற்களில் படித்துச் சொல்லும். பிறகு குரலில் கேளுங்கள். ஒவ்வொரு பதிலும் அது வந்த பிரிவைக் காட்டும்.",
       "किराया अनुबंध, ऑफ़र लेटर, लोन या पॉलिसी अपलोड करें। SaySure आसान शब्दों में पढ़कर सुनाता है: आपको क्या देना है, क्या करना है और किस बात से सावधान रहना है। फिर बोलकर पूछिए। हर जवाब दिखाता है कि वह किस क्लॉज़ से आया।"],
    "Choose a PDF": ["PDF-ஐத் தேர்ந்தெடுங்கள்", "PDF चुनें"],
    "or drop it here. Photos of paper agreements work too.":
      ["அல்லது இங்கே இழுத்து விடுங்கள். காகித ஒப்பந்தத்தின் புகைப்படமும் போதும்.",
       "या यहाँ छोड़ें। काग़ज़ी अनुबंध की फ़ोटो भी चलेगी।"],
    "Take a photo": ["புகைப்படம் எடு", "फ़ोटो लें"],
    "Paste text": ["உரையை ஒட்டு", "टेक्स्ट चिपकाएँ"],
    "Use a link": ["இணைப்பைப் பயன்படுத்து", "लिंक दें"],
    "Explain this text": ["இந்த உரையை விளக்கு", "यह टेक्स्ट समझाएँ"],
    "Explain this page": ["இந்தப் பக்கத்தை விளக்கு", "यह पेज समझाएँ"],
    "No agreement handy? Try one of ours:": ["ஒப்பந்தம் கையில் இல்லையா? எங்களுடையதில் ஒன்றை முயலுங்கள்:", "अनुबंध पास नहीं है? हमारा एक आज़माइए:"],
    "PG rental agreement": ["PG வாடகை ஒப்பந்தம்", "PG किराया अनुबंध"],
    "Internship offer": ["இன்டர்ன்ஷிப் வாய்ப்பு", "इंटर्नशिप ऑफ़र"],
    "With a service bond": ["சேவைப் பத்திரத்துடன்", "सर्विस बॉन्ड के साथ"],
    "Shop loan": ["கடைக் கடன்", "दुकान का लोन"],
    "With a personal guarantee": ["தனிப்பட்ட உத்தரவாதத்துடன்", "निजी गारंटी के साथ"],
    "Saved on this device": ["இந்தச் சாதனத்தில் சேமித்தவை", "इस डिवाइस पर सहेजे गए"],
    "Your document is kept only for this session and deleted when you end it. Phone, PAN and Aadhaar numbers are hidden before any text is sent to the AI.":
      ["உங்கள் ஆவணம் இந்த அமர்வுக்கு மட்டுமே வைக்கப்பட்டு, நீங்கள் முடிக்கும்போது நீக்கப்படும். AI-க்கு அனுப்பும் முன் தொலைபேசி, PAN, ஆதார் எண்கள் மறைக்கப்படும்.",
       "आपका दस्तावेज़ सिर्फ़ इस सत्र के लिए रखा जाता है और खत्म करने पर मिटा दिया जाता है। AI को भेजने से पहले फ़ोन, PAN और आधार नंबर छिपा दिए जाते हैं।"],
    "Reading your document": ["உங்கள் ஆவணத்தைப் படிக்கிறோம்", "आपका दस्तावेज़ पढ़ा जा रहा है"],
    "Reading the pages": ["பக்கங்களைப் படிக்கிறோம்", "पन्ने पढ़े जा रहे हैं"],
    "Finding clauses and pages": ["பிரிவுகளையும் பக்கங்களையும் கண்டறிகிறோம்", "क्लॉज़ और पन्ने ढूँढे जा रहे हैं"],
    "Checking for risks": ["அபாயங்களைச் சரிபார்க்கிறோம்", "जोखिम जाँचे जा रहे हैं"],
    "Preparing your spoken briefing": ["உங்கள் குரல் விளக்கத்தைத் தயாரிக்கிறோம்", "आपकी बोली गई जानकारी तैयार हो रही है"],
    "Choose a different file": ["வேறு கோப்பைத் தேர்ந்தெடு", "दूसरी फ़ाइल चुनें"],
    "You are": ["நீங்கள்", "आप हैं"],
    "Compare with another version": ["வேறொரு பதிப்புடன் ஒப்பிடு", "दूसरे संस्करण से तुलना करें"],
    "Compare versions": ["பதிப்புகளை ஒப்பிடு", "संस्करणों की तुलना"],
    "Share summary": ["சுருக்கத்தைப் பகிர்", "सारांश साझा करें"],
    "Save for later": ["பின்னர் பார்க்கச் சேமி", "बाद के लिए सहेजें"],
    "Briefing": ["விளக்கம்", "जानकारी"],
    "Previous sentence": ["முந்தைய வாக்கியம்", "पिछला वाक्य"],
    "Play briefing": ["விளக்கத்தை இயக்கு", "जानकारी सुनाएँ"],
    "Next sentence": ["அடுத்த வாக்கியம்", "अगला वाक्य"],
    "Slower": ["மெதுவாக", "धीरे"],
    "Quick check": ["சிறு சோதனை", "छोटी जाँच"],
    "Next question": ["அடுத்த கேள்வி", "अगला सवाल"],
    "Back to briefing": ["விளக்கத்திற்குத் திரும்பு", "जानकारी पर लौटें"],
    "What we read": ["நாங்கள் படித்தது", "हमने क्या पढ़ा"],
    "Transcript": ["உரை", "लिखित रूप"],
    "Risks": ["அபாயங்கள்", "जोखिम"],
    "What you owe": ["நீங்கள் செலுத்த வேண்டியது", "आपको क्या देना है"],
    "Clauses": ["பிரிவுகள்", "क्लॉज़"],
    "What changed": ["என்ன மாறியது", "क्या बदला"],
    "Ask about it": ["இதைப் பற்றிக் கேளுங்கள்", "इसके बारे में पूछिए"],
    "Try “What happens if I leave after four months?”, “Skip to payment terms”, or “Read clause 6.3 slowly”.":
      ["“நான்கு மாதம் கழித்து வெளியேறினால் என்ன ஆகும்?”, “payment terms-க்கு போ”, அல்லது “clause 6.3 மெதுவா படி” என்று முயலுங்கள்.",
       "“चार महीने बाद छोड़ूँ तो क्या होगा?”, “payment terms पर जाओ”, या “clause 6.3 धीरे से पढ़ो” आज़माइए।"],
    "Yes, ask it": ["ஆம், கேள்", "हाँ, पूछो"],
    "Let me fix it": ["நான் திருத்துகிறேன்", "मैं ठीक करता हूँ"],
    "Voice:": ["குரல்:", "आवाज़:"],
    "server AI": ["சர்வர் AI", "सर्वर AI"],
    "Voice: browser speech": ["குரல்: உலாவி", "आवाज़: ब्राउज़र"],
    "retry server": ["சர்வரை மீண்டும் முயல்", "सर्वर फिर आज़माएँ"],
    "use server": ["சர்வரைப் பயன்படுத்து", "सर्वर इस्तेमाल करें"],
    "Using your browser's speech recognition.": ["உங்கள் உலாவியின் பேச்சு அறிதல் பயன்படுகிறது.", "आपके ब्राउज़र की स्पीच पहचान इस्तेमाल हो रही है।"],
    "Checking the voice service…": ["குரல் சேவையைச் சரிபார்க்கிறது…", "आवाज़ सेवा जाँची जा रही है…"],
    "Voice service is back.": ["குரல் சேவை மீண்டும் வந்தது.", "आवाज़ सेवा वापस आ गई।"],
    "The voice service is still resting. Your browser is listening for now.": ["குரல் சேவை இன்னும் ஓய்வில் உள்ளது. இப்போதைக்கு உங்கள் உலாவி கேட்கிறது.", "आवाज़ सेवा अभी आराम पर है। फ़िलहाल आपका ब्राउज़र सुन रहा है।"],
    "Voice service busy, so your browser's transcript was used.": ["குரல் சேவை பிஸி; உங்கள் உலாவி கேட்டது பயன்படுத்தப்பட்டது.", "आवाज़ सेवा व्यस्त थी, इसलिए ब्राउज़र ने जो सुना वह इस्तेमाल हुआ।"],
    "Voice service is busy. Tap the mic again: your browser will listen.": ["குரல் சேவை பிஸி. மைக்கை மீண்டும் தட்டுங்கள்: உங்கள் உலாவி கேட்கும்.", "आवाज़ सेवा व्यस्त है। माइक फिर दबाएँ: आपका ब्राउज़र सुनेगा।"],
    "Voice service is busy. Please type your question.": ["குரல் சேவை பிஸி. கேள்வியை எழுதுங்கள்.", "आवाज़ सेवा व्यस्त है। कृपया सवाल लिखें।"],
    "Speech recognition needs an internet connection. Please type your question.": ["பேச்சு அறிதலுக்கு இணையம் தேவை. கேள்வியை எழுதுங்கள்.", "स्पीच पहचान के लिए इंटरनेट चाहिए। कृपया सवाल लिखें।"],
    "Please type your question.": ["கேள்வியை எழுதுங்கள்.", "कृपया सवाल लिखें।"],
    "This browser has no speech recognition. Please type.": ["இந்த உலாவியில் பேச்சு அறிதல் இல்லை. எழுதுங்கள்.", "इस ब्राउज़र में स्पीच पहचान नहीं है। कृपया लिखें।"],
    "AI:": ["AI:", "AI:"],
    "on": ["இயக்கத்தில்", "चालू"],
    "You:": ["நீங்கள்:", "आप:"],
    "AI busy for a moment: document's own words": ["AI சற்று பிஸி: ஆவணத்தின் சொந்த வார்த்தைகள்", "AI थोड़ी देर व्यस्त: दस्तावेज़ के अपने शब्द"],
    "AI resting: document's own words": ["AI ஓய்வில்: ஆவணத்தின் சொந்த வார்த்தைகள்", "AI आराम पर: दस्तावेज़ के अपने शब्द"],
    "Basic mode: no AI key": ["அடிப்படை முறை: AI சாவி இல்லை", "बेसिक मोड: AI की नहीं"],
    "For you": ["உங்களுக்கு", "आपके लिए"],
    "Got it. I've adjusted the risks for you.": ["சரி. உங்களுக்கான அபாயங்களை மாற்றியுள்ளேன்.", "ठीक है। आपके लिए जोखिम बदल दिए हैं।"],
    "Okay, showing general risks.": ["சரி, பொதுவான அபாயங்களைக் காட்டுகிறேன்.", "ठीक है, सामान्य जोखिम दिखा रहा हूँ।"],
    "Policyholder": ["பாலிசிதாரர்", "पॉलिसीधारक"],
    "Nominee": ["நாமினி", "नॉमिनी"],
    "User or customer": ["பயனர் அல்லது வாடிக்கையாளர்", "उपयोगकर्ता या ग्राहक"],
    "Person signing": ["கையெழுத்திடுபவர்", "साइन करने वाले"],
    "Business or provider": ["நிறுவனம் அல்லது வழங்குநர்", "कंपनी या सेवा देने वाले"],
    "Type a question": ["கேள்வியை எழுதுங்கள்", "सवाल लिखें"],
    "Send question": ["கேள்வியை அனுப்பு", "सवाल भेजें"],
    "Tap to speak": ["பேசத் தட்டுங்கள்", "बोलने के लिए दबाएँ"],
    "Stop speaking": ["பேசுவதை நிறுத்து", "बोलना बंद करें"],
    "Read it aloud": ["சத்தமாகப் படி", "पढ़कर सुनाएँ"],
    "Close": ["மூடு", "बंद करें"],
    "Cancel": ["ரத்து", "रद्द करें"],
    "Free help from a person": ["ஒருவரிடமிருந்து இலவச உதவி", "किसी व्यक्ति से मुफ़्त मदद"],
    "Share a summary": ["சுருக்கத்தைப் பகிருங்கள்", "सारांश साझा करें"],
    "Share on WhatsApp": ["WhatsApp-ல் பகிர்", "WhatsApp पर साझा करें"],
    "Copy text": ["உரையை நகலெடு", "टेक्स्ट कॉपी करें"],
    "Save for later?": ["பின்னர் பார்க்கச் சேமிக்கவா?", "बाद के लिए सहेजें?"],
    "Save encrypted for 7 days": ["7 நாட்களுக்கு மறையாக்கிச் சேமி", "7 दिन के लिए एन्क्रिप्ट करके सहेजें"],
    "Don't save": ["சேமிக்க வேண்டாம்", "मत सहेजें"],
    "Choose the other version": ["மற்ற பதிப்பைத் தேர்ந்தெடு", "दूसरा संस्करण चुनें"],
    // Messages from voice.js / app.js
    "Listening… pause when you're done.": ["கேட்கிறேன்… முடிந்ததும் நிறுத்துங்கள்.", "सुन रहा हूँ… बोल लें तो रुकिए।"],
    "Understanding what you said…": ["நீங்கள் சொன்னதைப் புரிந்துகொள்கிறேன்…", "आपकी बात समझ रहा हूँ…"],
    "I didn't hear anything. Tap the mic when you're ready.": ["எதுவும் கேட்கவில்லை. தயாரானதும் மைக்கைத் தட்டுங்கள்.", "कुछ सुनाई नहीं दिया। तैयार हों तो माइक दबाइए।"],
    "Sorry, I didn't catch that. Could you say it again?": ["மன்னிக்கவும், புரியவில்லை. மீண்டும் சொல்ல முடியுமா?", "माफ़ कीजिए, समझ नहीं आया। फिर से बोलेंगे?"],
    " You can also type your question below.": [" உங்கள் கேள்வியைக் கீழே தட்டச்சும் செய்யலாம்.", " आप नीचे सवाल लिख भी सकते हैं।"],
    "It's a bit noisy. Hold the phone closer and speak clearly.": ["சத்தம் அதிகம். போனை அருகில் வைத்துத் தெளிவாகப் பேசுங்கள்.", "थोड़ा शोर है। फ़ोन पास रखकर साफ़ बोलिए।"],
    "Microphone permission was denied. Allow it in your browser settings, or type instead.":
      ["மைக் அனுமதி மறுக்கப்பட்டது. உலாவி அமைப்பில் அனுமதியுங்கள், அல்லது தட்டச்சு செய்யுங்கள்.", "माइक की अनुमति नहीं मिली। ब्राउज़र सेटिंग में अनुमति दें, या लिखकर पूछें।"],
    "Say yes, or no.": ["ஆமா அல்லது இல்லை என்று சொல்லுங்கள்.", "हाँ या नहीं बोलिए।"],
    "Your browser has no speech voice available. Read along on screen and use the arrows to move on.":
      ["உங்கள் உலாவியில் குரல் இல்லை. திரையில் படித்து, அம்புக்குறிகளால் முன்னேறுங்கள்.", "आपके ब्राउज़र में आवाज़ उपलब्ध नहीं है। स्क्रीन पर पढ़ें और तीरों से आगे बढ़ें।"],
    "This browser has no voice for this language, so the briefing is read in English where needed. Text on screen is in your language.":
      ["இந்த உலாவியில் இந்த மொழிக்குக் குரல் இல்லை. திரையில் உள்ள உரை உங்கள் மொழியில் உள்ளது.", "इस ब्राउज़र में इस भाषा की आवाज़ नहीं है। स्क्रीन पर लिखा आपकी भाषा में है।"],
    "Rental agreement": ["வாடகை ஒப்பந்தம்", "किराया अनुबंध"],
    "Offer letter": ["வேலை வாய்ப்புக் கடிதம்", "ऑफ़र लेटर"],
    "Loan agreement": ["கடன் ஒப்பந்தம்", "लोन अनुबंध"],
    "Insurance policy": ["காப்பீட்டுப் பாலிசி", "बीमा पॉलिसी"],
    "Terms of service": ["சேவை விதிமுறைகள்", "सेवा की शर्तें"],
    "Document": ["ஆவணம்", "दस्तावेज़"],
    "AI explanations": ["AI விளக்கம்", "AI व्याख्या"],
    "Basic mode": ["அடிப்படை முறை", "बेसिक मोड"],
    "page": ["பக்கம்", "पेज"], "pages": ["பக்கங்கள்", "पेज"],
    "Your questions and SaySure's answers appear here.": ["உங்கள் கேள்விகளும் SaySure பதில்களும் இங்கே வரும்.", "आपके सवाल और SaySure के जवाब यहाँ दिखेंगे।"],
    "Basic mode: these are the agreement's own words. Add an OpenAI key for plain-English explanations.":
      ["அடிப்படை முறை: இவை ஒப்பந்தத்தின் சொந்த வார்த்தைகள். எளிய விளக்கத்திற்கு OpenAI key சேர்க்கவும்.",
       "बेसिक मोड: ये अनुबंध के अपने शब्द हैं। आसान व्याख्या के लिए OpenAI key जोड़ें।"],
    "Tenant": ["வாடகைதாரர்", "किरायेदार"], "Owner": ["உரிமையாளர்", "मकान मालिक"],
    "Student or intern": ["மாணவர் / இன்டர்ன்", "छात्र या इंटर्न"], "Employee": ["ஊழியர்", "कर्मचारी"],
    "Borrower": ["கடன் வாங்குபவர்", "कर्ज़दार"], "Guarantor": ["உத்தரவாதம் அளிப்பவர்", "गारंटर"],
    "This is important. Consider speaking to a lawyer or trusted advisor before agreeing.":
      ["இது முக்கியமானது. ஒப்புக்கொள்ளும் முன் வழக்கறிஞர் அல்லது நம்பகமான ஆலோசகரிடம் பேசுங்கள்.",
       "यह ज़रूरी है। हामी भरने से पहले किसी वकील या भरोसेमंद सलाहकार से बात करें।"],
    "Free legal help": ["இலவச சட்ட உதவி", "मुफ़्त कानूनी मदद"],
    "At": ["நேரம்", "समय"],
    "Recorded conversation": ["பதிவு செய்த உரையாடல்", "रिकॉर्ड की गई बातचीत"],
    "What we heard": ["நாங்கள் கேட்டது", "हमने क्या सुना"],
    "lines, with times": ["வரிகள், நேரத்துடன்", "पंक्तियाँ, समय के साथ"],
    "Record a conversation": ["உரையாடலைப் பதிவு செய்", "बातचीत रिकॉर्ड करें"],
    "Record a spoken agreement": ["வாய்மொழி ஒப்பந்தத்தைப் பதிவு செய்யுங்கள்", "बोले गए समझौते को रिकॉर्ड करें"],
    "For a call or a talk with a landlord, employer or lender. SaySure writes down what was said, with the time, and picks out what was promised. Recording someone without telling them is unfair and can be illegal, so tell everyone first.":
      ["வீட்டு உரிமையாளர், முதலாளி அல்லது கடன் கொடுப்பவருடனான அழைப்பு அல்லது பேச்சுக்கு. சொல்லப்பட்டதை நேரத்துடன் SaySure எழுதி, என்ன வாக்குறுதி கொடுக்கப்பட்டது என்பதைப் பிரித்தெடுக்கும். சொல்லாமல் ஒருவரைப் பதிவு செய்வது நியாயமற்றது, சட்டவிரோதமாகவும் இருக்கலாம். முதலில் அனைவரிடமும் சொல்லுங்கள்.",
       "मकान मालिक, नियोक्ता या कर्ज़ देने वाले से कॉल या बातचीत के लिए। SaySure कही गई बातें समय के साथ लिखता है और बताता है कि क्या वादा किया गया। किसी को बताए बिना रिकॉर्ड करना गलत है और गैरकानूनी हो सकता है, इसलिए पहले सबको बताइए।"],
    "Everyone in this conversation knows it is being recorded and has agreed":
      ["இந்த உரையாடலில் உள்ள அனைவருக்கும் பதிவு செய்யப்படுவது தெரியும், அவர்கள் ஒப்புக்கொண்டனர்", "इस बातचीत में सभी को पता है कि रिकॉर्डिंग हो रही है और सबने हामी भरी है"],
    "Start recording": ["பதிவைத் தொடங்கு", "रिकॉर्डिंग शुरू करें"],
    "Stop and explain": ["நிறுத்தி விளக்கு", "रोकें और समझाएँ"],
    "Recording. Speak normally; keep the phone between you.": ["பதிவாகிறது. இயல்பாகப் பேசுங்கள்; போனை இருவருக்கும் நடுவில் வையுங்கள்.", "रिकॉर्डिंग हो रही है। आम तरह से बोलिए; फ़ोन दोनों के बीच रखिए।"],
    "Live captions need Chrome or Edge, or an OpenAI key for recordings.": ["நேரடி வசனங்களுக்கு Chrome அல்லது Edge, அல்லது OpenAI key தேவை.", "लाइव कैप्शन के लिए Chrome या Edge, या OpenAI key चाहिए।"],
    "Nothing was heard yet. Try again closer to the speaker.": ["இன்னும் எதுவும் கேட்கவில்லை. பேசுபவருக்கு அருகில் மீண்டும் முயலுங்கள்.", "अभी तक कुछ सुनाई नहीं दिया। बोलने वाले के पास फिर कोशिश करें।"],
    "Photos and scans are read by an AI service here, so names and numbers on the image are not masked.":
      ["இங்கே புகைப்படங்களும் ஸ்கேன்களும் OpenAI மூலம் படிக்கப்படுகின்றன; படத்தில் உள்ள பெயர்கள், எண்கள் மறைக்கப்படாது.",
       "यहाँ फ़ोटो और स्कैन OpenAI पढ़ता है, इसलिए तस्वीर पर लिखे नाम और नंबर छिपाए नहीं जाते।"],
    "Short briefing": ["சுருக்க விளக்கம்", "छोटी जानकारी"],
    "Every clause": ["ஒவ்வொரு பிரிவும்", "हर क्लॉज़"],
    "General meaning, not from your document": ["பொது அர்த்தம், உங்கள் ஆவணத்திலிருந்து அல்ல", "सामान्य अर्थ, आपके दस्तावेज़ से नहीं"],
    "Worked out from the clause": ["பிரிவிலிருந்து கணக்கிடப்பட்டது", "क्लॉज़ से हिसाब लगाया गया"],
    "Connect a free AI": ["இலவச AI-ஐ இணை", "मुफ़्त AI जोड़ें"],
    "Manage AI": ["AI-ஐ நிர்வகி", "AI प्रबंधित करें"],
    "AI explanations are on": ["AI விளக்கங்கள் இயக்கத்தில்", "AI व्याख्या चालू है"],
    "Basic mode: SaySure explains using the document's own words. Connect a free AI key for fuller explanations and answers.":
      ["அடிப்படை முறை: ஆவணத்தின் சொந்த வார்த்தைகளைக் கொண்டு SaySure விளக்குகிறது. முழுமையான விளக்கத்துக்கு இலவச AI key-ஐ இணையுங்கள்.",
       "बेसिक मोड: SaySure दस्तावेज़ के अपने शब्दों से समझाता है। पूरी व्याख्या के लिए मुफ़्त AI key जोड़ें।"],
    "Whoever runs this SaySure can add a free Gemini or Groq key.": ["இந்த SaySure-ஐ இயக்குபவர் இலவச Gemini அல்லது Groq key-ஐச் சேர்க்கலாம்.", "इस SaySure को चलाने वाला मुफ़्त Gemini या Groq key जोड़ सकता है।"],
    "Get fuller explanations": ["முழுமையான விளக்கங்கள் பெறுங்கள்", "पूरी व्याख्या पाएँ"],
    "Save and test": ["சேமித்துச் சோதி", "सहेजें और जाँचें"],
    "Paste your key first.": ["முதலில் key-ஐ ஒட்டுங்கள்.", "पहले key चिपकाएँ।"],
    "Testing the key…": ["key சோதிக்கப்படுகிறது…", "key जाँची जा रही है…"],
    "Remove": ["நீக்கு", "हटाएँ"],
    "resting after an error": ["பிழைக்குப் பின் ஓய்வில்", "त्रुटि के बाद रुका है"],
    "Every section": ["ஒவ்வொரு பகுதியும்", "हर हिस्सा"],
    "Sections": ["பகுதிகள்", "हिस्से"],
    "Try “What is the main point?”, “What does section 2 say?”, or “Explain every section”.":
      ["“முக்கியக் கருத்து என்ன?”, “பகுதி 2 என்ன சொல்கிறது?”, அல்லது “ஒவ்வொரு பகுதியையும் விளக்கு” என்று முயலுங்கள்.",
       "“मुख्य बात क्या है?”, “सेक्शन 2 में क्या है?”, या “हर हिस्सा समझाओ” आज़माइए।"],
    "Report": ["அறிக்கை", "रिपोर्ट"], "Proposal": ["திட்ட முன்மொழிவு", "प्रस्ताव"], "Letter": ["கடிதம்", "पत्र"],
    "Notice": ["அறிவிப்பு", "सूचना"], "Resume": ["சுயவிவரம்", "बायोडाटा"], "Invoice": ["பில்", "बिल"],
    "Research paper": ["ஆய்வுக் கட்டுரை", "शोध पत्र"], "Policy": ["கொள்கை", "नीति"], "Manual": ["வழிகாட்டி", "गाइड"],
    "Red": ["சிவப்பு", "लाल"], "Amber": ["மஞ்சள்", "पीला"], "Green": ["பச்சை", "हरा"],
  };

  let code = "en";
  try { code = localStorage.getItem(KEY) || "en"; } catch { /* storage blocked */ }
  if (!SPEECH[code]) code = "en";

  const t = (en) => (code === "en" || !T[en] ? en : T[en][code === "ta" ? 0 : 1]);

  // Translate elements whose own text, placeholder or label is a known English string.
  function apply(root = document) {
    document.documentElement.lang = code;
    for (const el of root.querySelectorAll("body *:not(script):not(style)")) {
      if (el.closest("[data-no-i18n]")) continue;
      if (!el.children.length) {
        const en = el.dataset.en ?? el.textContent.trim();
        if (T[en]) { el.dataset.en = en; el.textContent = t(en); }
      } else {
        // label with an <input> inside: translate its trailing text node only
        for (const n of el.childNodes) {
          if (n.nodeType !== 3) continue;
          const en = n.__en ?? n.textContent.trim();
          if (en && T[en]) { n.__en = en; n.textContent = t(en); }
        }
      }
      for (const attr of ["placeholder", "aria-label"]) {
        const key = `en${attr === "placeholder" ? "Ph" : "Aria"}`;
        const en = el.dataset[key] ?? el.getAttribute(attr);
        if (en && T[en]) { el.dataset[key] = en; el.setAttribute(attr, t(en)); }
      }
    }
  }

  const listeners = [];
  function set(next) {
    if (!SPEECH[next] || next === code) return;
    code = next;
    try { localStorage.setItem(KEY, code); } catch { /* ignore */ }
    apply();
    listeners.forEach((fn) => fn(code));
  }

  // Split text into runs by script so English quotes from the document are spoken with an
  // English voice and Tamil/Hindi explanation with the matching voice.
  function runs(text) {
    if (code === "en") return [{ text, lang: SPEECH.en }];
    const native = code === "ta" ? /[\u0B80-\u0BFF]/ : /[\u0900-\u097F]/;
    const out = [];
    let cur = null;
    for (const w of text.split(/\s+/).filter(Boolean)) {
      // numbers and punctuation stay with whatever run they are in
      const kind = native.test(w) ? SPEECH[code] : /[A-Za-z]{2,}/.test(w) ? SPEECH.en : null;
      if (!cur) cur = { text: w, lang: kind || SPEECH[code] };
      else if (!kind || kind === cur.lang) cur.text += " " + w;
      else { out.push(cur); cur = { text: w, lang: kind }; }
    }
    if (cur) out.push(cur);
    // a short English word inside Tamil/Hindi ("PDF", "lock-in") is read in the native voice
    if (out.length > 1) for (const r of out) if (r.lang === SPEECH.en && r.text.split(" ").length < 3) r.lang = SPEECH[code];
    const res = [];
    for (const r of out) {
      const last = res[res.length - 1];
      if (last && last.lang === r.lang) last.text += " " + r.text; else res.push(r);
    }
    return res.length ? res : [{ text, lang: SPEECH[code] }];
  }

  function mountPicker() {
    const sel = document.getElementById("language");
    if (!sel) return;
    sel.value = code;
    sel.addEventListener("change", () => set(sel.value));
  }

  window.Lang = {
    get code() { return code; }, get speech() { return SPEECH[code]; }, NATIVE, SPEECH,
    t, set, apply, runs, onChange: (fn) => listeners.push(fn),
  };
  document.addEventListener("DOMContentLoaded", () => { mountPicker(); apply(); });
})();

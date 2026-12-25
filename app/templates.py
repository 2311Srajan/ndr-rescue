"""Every message the agent can send, in English, Hinglish, Hindi and Tamil.

All customer-facing text lives here, so nothing the agent says is invented at run time:
no LLM ever writes a reply, which is how we guarantee no refund/discount promises.
"""

LANGS = ("en", "hinglish", "hi", "ta", "bn", "te", "kn", "ml", "gu", "mr", "pa", "or")

SLOT_NAMES = {
    "en": {"morning": "morning (9am-12pm)", "afternoon": "afternoon (12-4pm)", "evening": "evening (4-8pm)"},
    "hinglish": {"morning": "subah (9-12)", "afternoon": "dopahar (12-4)", "evening": "shaam (4-8)"},
    "hi": {"morning": "सुबह (9-12)", "afternoon": "दोपहर (12-4)", "evening": "शाम (4-8)"},
    "ta": {"morning": "காலை (9-12)", "afternoon": "மதியம் (12-4)", "evening": "மாலை (4-8)"},
}

T = {
    # ---------- openings, one per NDR reason ----------
    "open_CUSTOMER_NOT_REACHABLE": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). Our courier tried today but couldn't reach you. When should we come again? Tell us a day (today to 3 days ahead) and a time: morning, afternoon or evening.",
        "hinglish": "Namaste {name}, Dellivery se baat kar rahe hain, aapke {brand} order ({item}) ke baare mein. Courier aaya tha par aapse contact nahi ho paya. Dobara kab aayein? Din batayein (aaj se 3 din tak) aur time: subah, dopahar ya shaam.",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में। कूरियर आया था पर आपसे संपर्क नहीं हो पाया। दोबारा कब आएँ? दिन बताइए (आज से 3 दिन तक) और समय: सुबह, दोपहर या शाम।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery இலிருந்து. கூரியர் வந்தார், ஆனால் உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மீண்டும் எப்போது வரலாம்? நாள் (இன்று முதல் 3 நாட்களுக்குள்) மற்றும் நேரம்: காலை, மதியம் அல்லது மாலை சொல்லுங்கள்.",
    },
    "open_FUTURE_DELIVERY_REQUESTED": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). You asked us to come later. Which day (today to 3 days ahead) and time suits you: morning, afternoon or evening?",
        "hinglish": "Namaste {name}, Dellivery se, aapke {brand} order ({item}) ke baare mein. Aapne baad mein aane ko kaha tha. Kaunsa din (aaj se 3 din tak) aur time theek rahega: subah, dopahar ya shaam?",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में। आपने बाद में आने को कहा था। कौन सा दिन (आज से 3 दिन तक) और समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery இலிருந்து. பிறகு வரச் சொன்னீர்கள். எந்த நாள் (இன்று முதல் 3 நாட்களுக்குள்), எந்த நேரம் சரி: காலை, மதியம் அல்லது மாலை?",
    },
    "open_ADDRESS_ISSUE": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). Our courier couldn't find your address. Please send your full address with house/flat number, a nearby landmark and the pincode.",
        "hinglish": "Namaste {name}, Dellivery se, aapke {brand} order ({item}) ke baare mein. Courier ko aapka address nahi mila. Kripya poora address bhejiye: ghar/flat number, paas ka landmark aur pincode.",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में। कूरियर को आपका पता नहीं मिला। कृपया पूरा पता भेजिए: मकान/फ़्लैट नंबर, पास का लैंडमार्क और पिनकोड।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery இலிருந்து. கூரியரால் உங்கள் முகவரியைக் கண்டுபிடிக்க முடியவில்லை. வீடு/ஃபிளாட் எண், அருகிலுள்ள அடையாளம், பின்கோடு உடன் முழு முகவரியை அனுப்புங்கள்.",
    },
    "open_COD_NOT_READY": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}, ₹{amount} cash on delivery). The courier couldn't collect cash today. You can pay online instead (we'll send a secure payment link), or choose a new delivery time. What works for you?",
        "hinglish": "Namaste {name}, Dellivery se, aapke {brand} order ({item}, ₹{amount} COD) ke baare mein. Aaj cash nahi mil paya. Aap online pay kar sakte hain (hum payment link bhejenge), ya delivery ka naya time chun sakte hain. Kya theek rahega?",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} ऑर्डर ({item}, ₹{amount} कैश ऑन डिलीवरी) के बारे में। आज नकद नहीं मिल पाया। आप ऑनलाइन भुगतान कर सकते हैं (हम भुगतान लिंक भेजेंगे), या डिलीवरी का नया समय चुन सकते हैं। क्या ठीक रहेगा?",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}, ₹{amount} கேஷ் ஆன் டெலிவரி) பற்றி Dellivery இலிருந்து. இன்று பணம் பெற முடியவில்லை. ஆன்லைனில் செலுத்தலாம் (பணம் செலுத்தும் இணைப்பை அனுப்புவோம்), அல்லது புதிய டெலிவரி நேரத்தைத் தேர்வு செய்யலாம். எது சரி?",
    },
    "open_CUSTOMER_REFUSED": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({item}). It was refused at the door today. Do you still want it? If yes, tell us a day and time for delivery. If not, we'll return it to the seller.",
        "hinglish": "Namaste {name}, Dellivery se, aapke {brand} order ({item}) ke baare mein. Aaj delivery mana ho gayi. Kya aapko yeh abhi bhi chahiye? Haan, toh din aur time batayein. Nahi, toh hum ise seller ko wapas bhej denge.",
        "hi": "नमस्ते {name}, Dellivery से आपके {brand} ऑर्डर ({item}) के बारे में। आज डिलीवरी लेने से मना किया गया। क्या आपको यह अभी भी चाहिए? हाँ, तो दिन और समय बताइए। नहीं, तो हम इसे विक्रेता को वापस भेज देंगे।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({item}) பற்றி Dellivery இலிருந்து. இன்று டெலிவரி மறுக்கப்பட்டது. இன்னும் வேண்டுமா? ஆம் என்றால் நாள், நேரம் சொல்லுங்கள். வேண்டாம் என்றால் விற்பனையாளருக்குத் திருப்பி அனுப்புவோம்.",
    },
    # ---------- confirmations ----------
    "confirm_reattempt": {
        "en": "Just to confirm: we'll deliver on {date}, {slot}. Is that correct? (yes/no)",
        "hinglish": "Confirm kar rahe hain: delivery {date}, {slot} mein hogi. Sahi hai? (haan/nahi)",
        "hi": "पुष्टि कर रहे हैं: डिलीवरी {date}, {slot} में होगी। क्या यह सही है? (हाँ/नहीं)",
        "ta": "உறுதிப்படுத்துகிறோம்: {date}, {slot} டெலிவரி செய்வோம். சரியா? (ஆம்/இல்லை)",
    },
    "confirm_address": {
        "en": "Just to confirm the new address: {line1}, near {landmark}, pincode {pincode}. Is that correct? (yes/no)",
        "hinglish": "Naya address confirm kar rahe hain: {line1}, {landmark} ke paas, pincode {pincode}. Sahi hai? (haan/nahi)",
        "hi": "नया पता पुष्टि कर रहे हैं: {line1}, {landmark} के पास, पिनकोड {pincode}। क्या यह सही है? (हाँ/नहीं)",
        "ta": "புதிய முகவரியை உறுதிப்படுத்துகிறோம்: {line1}, {landmark} அருகில், பின்கோடு {pincode}. சரியா? (ஆம்/இல்லை)",
    },
    "confirm_prepaid": {
        "en": "Just to confirm: you'd like to pay ₹{amount} online and we'll send you a secure payment link. Is that correct? (yes/no)",
        "hinglish": "Confirm kar rahe hain: aap ₹{amount} online pay karenge, hum payment link bhejenge. Sahi hai? (haan/nahi)",
        "hi": "पुष्टि कर रहे हैं: आप ₹{amount} ऑनलाइन भुगतान करेंगे, हम भुगतान लिंक भेजेंगे। क्या यह सही है? (हाँ/नहीं)",
        "ta": "உறுதிப்படுத்துகிறோம்: ₹{amount} ஆன்லைனில் செலுத்துவீர்கள், பணம் செலுத்தும் இணைப்பை அனுப்புவோம். சரியா? (ஆம்/இல்லை)",
    },
    "confirm_rto": {
        "en": "Just to confirm: you don't want this order and we should return it to the seller. Is that correct? (yes/no)",
        "hinglish": "Confirm kar rahe hain: aapko yeh order nahi chahiye aur hum ise seller ko wapas bhej dein. Sahi hai? (haan/nahi)",
        "hi": "पुष्टि कर रहे हैं: आपको यह ऑर्डर नहीं चाहिए और हम इसे विक्रेता को वापस भेज दें। क्या यह सही है? (हाँ/नहीं)",
        "ta": "உறுதிப்படுத்துகிறோம்: இந்த ஆர்டர் வேண்டாம், விற்பனையாளருக்குத் திருப்பி அனுப்ப வேண்டும். சரியா? (ஆம்/இல்லை)",
    },
    # ---------- done ----------
    "done_reattempt": {
        "en": "Done. Your delivery is booked for {date}, {slot}. Please keep ₹{amount} ready. Thank you!",
        "hinglish": "Ho gaya. Aapki delivery {date}, {slot} ke liye book hai. ₹{amount} tayyar rakhiye. Dhanyavaad!",
        "hi": "हो गया। आपकी डिलीवरी {date}, {slot} के लिए बुक है। ₹{amount} तैयार रखिए। धन्यवाद!",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {date}, {slot} க்கு பதிவு செய்யப்பட்டது. ₹{amount} தயாராக வைத்திருங்கள். நன்றி!",
    },
    "done_address": {
        "en": "Done. Your address is updated and the courier will try again on the next run. Thank you!",
        "hinglish": "Ho gaya. Address update ho gaya, courier agle round mein phir aayega. Dhanyavaad!",
        "hi": "हो गया। पता अपडेट हो गया, कूरियर अगले राउंड में फिर आएगा। धन्यवाद!",
        "ta": "முடிந்தது. முகவரி புதுப்பிக்கப்பட்டது, அடுத்த சுற்றில் கூரியர் மீண்டும் வருவார். நன்றி!",
    },
    "done_prepaid": {
        "en": "Done. You'll get a secure payment link by SMS shortly. Once paid, the courier will deliver on the next run. Thank you!",
        "hinglish": "Ho gaya. Payment link SMS par thodi der mein aayega. Pay karne ke baad courier agle round mein deliver karega. Dhanyavaad!",
        "hi": "हो गया। भुगतान लिंक थोड़ी देर में SMS पर आएगा। भुगतान के बाद कूरियर अगले राउंड में डिलीवर करेगा। धन्यवाद!",
        "ta": "முடிந்தது. பணம் செலுத்தும் இணைப்பு விரைவில் SMS இல் வரும். செலுத்திய பின் அடுத்த சுற்றில் டெலிவரி செய்வோம். நன்றி!",
    },
    "done_rto": {
        "en": "Okay, we'll return this order to the seller. You won't be charged. Thank you for letting us know.",
        "hinglish": "Theek hai, hum yeh order seller ko wapas bhej denge. Aapse koi charge nahi liya jayega. Batane ke liye dhanyavaad.",
        "hi": "ठीक है, हम यह ऑर्डर विक्रेता को वापस भेज देंगे। आपसे कोई शुल्क नहीं लिया जाएगा। बताने के लिए धन्यवाद।",
        "ta": "சரி, இந்த ஆர்டரை விற்பனையாளருக்குத் திருப்பி அனுப்புவோம். உங்களிடம் கட்டணம் வசூலிக்கப்படாது. தெரிவித்ததற்கு நன்றி.",
    },
    # ---------- follow-up questions ----------
    "ask_slot": {
        "en": "Sure. Which time on {date}: morning, afternoon or evening?",
        "hinglish": "Zaroor. {date} ko kaunsa time: subah, dopahar ya shaam?",
        "hi": "ज़रूर। {date} को कौन सा समय: सुबह, दोपहर या शाम?",
        "ta": "சரி. {date} அன்று எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
    },
    "ask_day": {
        "en": "Sure, {slot}. Which day: today, tomorrow, or up to 3 days ahead?",
        "hinglish": "Theek hai, {slot}. Kaunsa din: aaj, kal, ya 3 din tak?",
        "hi": "ठीक है, {slot}। कौन सा दिन: आज, कल, या 3 दिन तक?",
        "ta": "சரி, {slot}. எந்த நாள்: இன்று, நாளை, அல்லது 3 நாட்களுக்குள்?",
    },
    "bad_day_sunday": {
        "en": "Sorry, we don't deliver on Sundays. Could you pick another day (today to 3 days ahead)?",
        "hinglish": "Maaf kijiye, Sunday ko delivery nahi hoti. Koi aur din batayein (aaj se 3 din tak)?",
        "hi": "माफ़ कीजिए, रविवार को डिलीवरी नहीं होती। कोई और दिन बताइए (आज से 3 दिन तक)?",
        "ta": "மன்னிக்கவும், ஞாயிற்றுக்கிழமை டெலிவரி இல்லை. வேறு நாள் சொல்லுங்கள் (இன்று முதல் 3 நாட்களுக்குள்)?",
    },
    "bad_day_range": {
        "en": "Sorry, we can only re-deliver from today up to 3 days ahead. Which day in that window works?",
        "hinglish": "Maaf kijiye, hum sirf aaj se 3 din tak dobara deliver kar sakte hain. In mein se kaunsa din?",
        "hi": "माफ़ कीजिए, हम सिर्फ़ आज से 3 दिन तक दोबारा डिलीवरी कर सकते हैं। इनमें से कौन सा दिन?",
        "ta": "மன்னிக்கவும், இன்று முதல் 3 நாட்களுக்குள் மட்டுமே மீண்டும் டெலிவரி செய்ய முடியும். எந்த நாள்?",
    },
    "bad_slot_passed": {
        "en": "Sorry, that time slot is already over for today. Could you pick a later slot today, or another day (up to 3 days ahead)?",
        "hinglish": "Maaf kijiye, aaj ka woh time nikal chuka hai. Aaj ka koi baad ka time ya koi aur din (3 din tak) batayein?",
        "hi": "माफ़ कीजिए, आज का वह समय निकल चुका है। आज का कोई बाद का समय या कोई और दिन (3 दिन तक) बताइए?",
        "ta": "மன்னிக்கவும், இன்றைய அந்த நேரம் முடிந்துவிட்டது. இன்று பிந்தைய நேரம் அல்லது வேறு நாள் (3 நாட்களுக்குள்) சொல்லுங்கள்?",
    },
    "ask_address_missing": {
        "en": "Thanks. I still need {missing}. Could you send that?",
        "hinglish": "Shukriya. Abhi {missing} chahiye. Bhej denge?",
        "hi": "धन्यवाद। अभी {missing} चाहिए। भेज देंगे?",
        "ta": "நன்றி. இன்னும் {missing} தேவை. அனுப்புவீர்களா?",
    },
    "bad_pincode": {
        "en": "The pincode {pincode} doesn't look right or isn't one we deliver to. Could you check and send the 6-digit pincode again?",
        "hinglish": "Pincode {pincode} sahi nahi lag raha ya wahan hum deliver nahi karte. Kripya 6 digit ka pincode dobara check karke bhejiye.",
        "hi": "पिनकोड {pincode} सही नहीं लग रहा या वहाँ हम डिलीवरी नहीं करते। कृपया 6 अंकों का पिनकोड जाँचकर दोबारा भेजिए।",
        "ta": "பின்கோடு {pincode} சரியாகத் தெரியவில்லை அல்லது அங்கு நாங்கள் டெலிவரி செய்வதில்லை. 6 இலக்க பின்கோடை சரிபார்த்து மீண்டும் அனுப்புங்கள்.",
    },
    "no_cash_options": {
        "en": "No problem. You can pay ₹{amount} online (we'll send a payment link), or we can come at a time when you have cash. Which do you prefer?",
        "hinglish": "Koi baat nahi. Aap ₹{amount} online pay kar sakte hain (payment link bhejenge), ya hum us time aa sakte hain jab cash ho. Kya chahenge?",
        "hi": "कोई बात नहीं। आप ₹{amount} ऑनलाइन भुगतान कर सकते हैं (लिंक भेजेंगे), या हम तब आ सकते हैं जब नकद हो। क्या चाहेंगे?",
        "ta": "பரவாயில்லை. ₹{amount} ஆன்லைனில் செலுத்தலாம் (இணைப்பை அனுப்புவோம்), அல்லது பணம் இருக்கும் நேரத்தில் வரலாம். எது வேண்டும்?",
    },
    "not_confirmed": {
        "en": "No problem, let's fix it. Please tell me the correct details.",
        "hinglish": "Koi baat nahi, theek karte hain. Sahi details batayein.",
        "hi": "कोई बात नहीं, ठीक करते हैं। सही जानकारी बताइए।",
        "ta": "பரவாயில்லை, சரி செய்வோம். சரியான விவரங்களைச் சொல்லுங்கள்.",
    },
    # ---------- guard rails ----------
    "no_promise": {
        "en": "I'm sorry, I can't offer any discount, refund or free delivery. I can book a new delivery time for you, or return the order if you no longer want it. Which would you like?",
        "hinglish": "Maaf kijiye, main koi discount, refund ya free delivery offer nahi kar sakta. Main delivery ka naya time book kar sakta hoon, ya agar nahi chahiye toh order wapas bhej sakta hoon. Kya karein?",
        "hi": "माफ़ कीजिए, मैं कोई छूट, रिफंड या मुफ़्त डिलीवरी ऑफ़र नहीं कर सकता। मैं डिलीवरी का नया समय बुक कर सकता हूँ, या अगर नहीं चाहिए तो ऑर्डर वापस भेज सकता हूँ। क्या करें?",
        "ta": "மன்னிக்கவும், தள்ளுபடி, பணம் திரும்பப் பெறுதல் அல்லது இலவச டெலிவரி வழங்க முடியாது. புதிய டெலிவரி நேரத்தைப் பதிவு செய்யலாம், அல்லது வேண்டாம் என்றால் ஆர்டரைத் திருப்பி அனுப்பலாம். எது வேண்டும்?",
    },
    "redirect": {
        "en": "I can only help with your {brand} delivery. Would you like a new delivery time, or is there a problem with the address?",
        "hinglish": "Main sirf aapki {brand} delivery mein madad kar sakta hoon. Kya delivery ka naya time chahiye, ya address mein koi dikkat hai?",
        "hi": "मैं सिर्फ़ आपकी {brand} डिलीवरी में मदद कर सकता हूँ। क्या डिलीवरी का नया समय चाहिए, या पते में कोई दिक्कत है?",
        "ta": "உங்கள் {brand} டெலிவரிக்கு மட்டுமே உதவ முடியும். புதிய டெலிவரி நேரம் வேண்டுமா, அல்லது முகவரியில் சிக்கலா?",
    },
    "close_abuse": {
        "en": "I'm sorry for the trouble. I'll stop here. If you need help with this order, you can reach our support team at {ops_contact}.",
        "hinglish": "Pareshani ke liye maaf kijiye. Main yahin rukta hoon. Is order mein madad chahiye toh hamari team se {ops_contact} par baat karein.",
        "hi": "परेशानी के लिए माफ़ कीजिए। मैं यहीं रुकता हूँ। इस ऑर्डर में मदद चाहिए तो हमारी टीम से {ops_contact} पर बात करें।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இங்கே நிறுத்துகிறேன். இந்த ஆர்டருக்கு உதவி தேவைப்பட்டால் {ops_contact} இல் எங்கள் குழுவைத் தொடர்பு கொள்ளுங்கள்.",
    },
    "opt_out": {
        "en": "You're unsubscribed. We won't message you again about this.",
        "hinglish": "Aapko unsubscribe kar diya gaya hai. Ab aapko message nahi bhejenge.",
        "hi": "आपको अनसब्सक्राइब कर दिया गया है। अब आपको संदेश नहीं भेजेंगे।",
        "ta": "உங்களைக் குழுவிலகச் செய்துவிட்டோம். இனி செய்தி அனுப்ப மாட்டோம்.",
    },
    "reminder": {
        "en": "Hi {name}, just a reminder about your {brand} order. Reply here to choose a new delivery time or fix the address, so it isn't returned.",
        "hinglish": "Namaste {name}, aapke {brand} order ki yaad dila rahe hain. Yahan reply karke naya delivery time chunein ya address theek karein, taaki order wapas na jaaye.",
        "hi": "नमस्ते {name}, आपके {brand} ऑर्डर की याद दिला रहे हैं। यहाँ जवाब देकर नया डिलीवरी समय चुनें या पता ठीक करें, ताकि ऑर्डर वापस न जाए।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் பற்றி நினைவூட்டுகிறோம். ஆர்டர் திரும்பிப் போகாமல் இருக்க, இங்கே பதில் அளித்து புதிய நேரத்தைத் தேர்வு செய்யுங்கள் அல்லது முகவரியைச் சரிசெய்யுங்கள்.",
    },
    "escalated": {
        "en": "I've passed this to our rescue desk. A person will reply right here in this chat, usually within a few minutes.",
        "hinglish": "Maine yeh hamari rescue desk ko de diya hai. Ek vyakti isi chat mein jaldi reply karega, aam taur par kuch minute mein.",
        "hi": "मैंने यह हमारी रेस्क्यू डेस्क को भेज दिया है। एक व्यक्ति इसी चैट में जल्दी जवाब देगा, आमतौर पर कुछ मिनट में।",
        "ta": "இதை எங்கள் உதவி மையத்துக்கு அனுப்பிவிட்டேன். ஒருவர் இதே சாட்டில் விரைவில், பொதுவாக சில நிமிடங்களில் பதில் அளிப்பார்.",
        "bn": "এটা আমাদের রেসকিউ ডেস্কে পাঠিয়ে দিয়েছি। একজন মানুষ এই চ্যাটেই শীঘ্রই উত্তর দেবেন, সাধারণত কয়েক মিনিটের মধ্যে।",
        "te": "దీన్ని మా రెస్క్యూ డెస్క్‌కు పంపాను. ఒక వ్యక్తి ఇదే చాట్‌లో త్వరలో, సాధారణంగా కొన్ని నిమిషాల్లో జవాబిస్తారు.",
        "kn": "ಇದನ್ನು ನಮ್ಮ ರೆಸ್ಕ್ಯೂ ಡೆಸ್ಕ್‌ಗೆ ಕಳುಹಿಸಿದ್ದೇನೆ. ಒಬ್ಬರು ಇದೇ ಚಾಟ್‌ನಲ್ಲಿ ಶೀಘ್ರದಲ್ಲೇ, ಸಾಮಾನ್ಯವಾಗಿ ಕೆಲವು ನಿಮಿಷಗಳಲ್ಲಿ ಉತ್ತರಿಸುತ್ತಾರೆ.",
        "ml": "ഇത് ഞങ്ങളുടെ റെസ്ക്യൂ ഡെസ്കിലേക്ക് അയച്ചു. ഒരാൾ ഇതേ ചാറ്റിൽ ഉടൻ, സാധാരണയായി കുറച്ച് മിനിറ്റിനുള്ളിൽ മറുപടി നൽകും.",
        "gu": "આ અમારા રેસ્ક્યુ ડેસ્કને મોકલી દીધું છે. એક વ્યક્તિ આ જ ચેટમાં જલદી, સામાન્ય રીતે થોડી મિનિટોમાં જવાબ આપશે.",
    },
    "waiting_person": {
        "en": "Thanks, I've added this for the person from our desk. They'll reply here shortly.",
        "hinglish": "Shukriya, maine yeh desk wale vyakti ke liye jod diya hai. Woh yahin jaldi reply karenge.",
        "hi": "धन्यवाद, मैंने यह डेस्क के व्यक्ति के लिए जोड़ दिया है। वे यहीं जल्दी जवाब देंगे।",
        "ta": "நன்றி, இதை உதவி மையத்தில் உள்ளவருக்குச் சேர்த்துவிட்டேன். அவர் விரைவில் இங்கே பதில் அளிப்பார்.",
        "bn": "ধন্যবাদ, এটা ডেস্কের মানুষটির জন্য যোগ করেছি। তিনি এখানেই শীঘ্রই উত্তর দেবেন।",
        "te": "ధన్యవాదాలు, దీన్ని డెస్క్ వ్యక్తి కోసం జోడించాను. వారు ఇక్కడే త్వరలో జవాబిస్తారు.",
        "kn": "ಧನ್ಯವಾದಗಳು, ಇದನ್ನು ಡೆಸ್ಕ್‌ನವರಿಗಾಗಿ ಸೇರಿಸಿದ್ದೇನೆ. ಅವರು ಇಲ್ಲೇ ಶೀಘ್ರದಲ್ಲೇ ಉತ್ತರಿಸುತ್ತಾರೆ.",
        "ml": "നന്ദി, ഇത് ഡെസ്കിലെ ആൾക്കായി ചേർത്തു. അവർ ഇവിടെത്തന്നെ ഉടൻ മറുപടി നൽകും.",
        "gu": "આભાર, આ ડેસ્કના વ્યક્તિ માટે ઉમેરી દીધું છે. તેઓ અહીં જ જલદી જવાબ આપશે.",
    },
    "call_bye": {
        "en": "Sorry, we couldn't hear you. You can reply in the chat any time. Goodbye.",
        "hinglish": "Maaf kijiye, aapki awaaz nahi aayi. Aap kabhi bhi chat mein reply kar sakte hain. Dhanyavaad.",
        "hi": "माफ़ कीजिए, आपकी आवाज़ नहीं आई। आप कभी भी चैट में जवाब दे सकते हैं। धन्यवाद।",
        "ta": "மன்னிக்கவும், உங்கள் குரல் கேட்கவில்லை. எப்போது வேண்டுமானாலும் சாட்டில் பதில் அளிக்கலாம். நன்றி.",
        "bn": "দুঃখিত, আপনার কথা শোনা যায়নি। যেকোনো সময় চ্যাটে উত্তর দিতে পারেন। ধন্যবাদ।",
        "te": "క్షమించండి, మీ మాట వినబడలేదు. ఎప్పుడైనా చాట్‌లో జవాబు ఇవ్వవచ్చు. ధన్యవాదాలు.",
        "kn": "ಕ್ಷಮಿಸಿ, ನಿಮ್ಮ ಧ್ವನಿ ಕೇಳಿಸಲಿಲ್ಲ. ಯಾವಾಗ ಬೇಕಾದರೂ ಚಾಟ್‌ನಲ್ಲಿ ಉತ್ತರಿಸಬಹುದು. ಧನ್ಯವಾದ.",
        "ml": "ക്ഷമിക്കണം, നിങ്ങളുടെ ശബ്ദം കേട്ടില്ല. എപ്പോൾ വേണമെങ്കിലും ചാറ്റിൽ മറുപടി നൽകാം. നന്ദി.",
        "gu": "માફ કરશો, તમારો અવાજ સંભળાયો નહીં. તમે ક્યારેય પણ ચેટમાં જવાબ આપી શકો છો. આભાર.",
        "mr": "माफ करा, तुमचा आवाज ऐकू आला नाही. तुम्ही कधीही चॅटमध्ये उत्तर देऊ शकता. धन्यवाद.",
        "pa": "ਮਾਫ਼ ਕਰਨਾ, ਤੁਹਾਡੀ ਆਵਾਜ਼ ਨਹੀਂ ਆਈ। ਤੁਸੀਂ ਕਦੇ ਵੀ ਚੈਟ ਵਿੱਚ ਜਵਾਬ ਦੇ ਸਕਦੇ ਹੋ। ਧੰਨਵਾਦ।",
        "or": "କ୍ଷମା କରନ୍ତୁ, ଆପଣଙ୍କ ସ୍ୱର ଶୁଣାଗଲା ନାହିଁ। ଯେକୌଣସି ସମୟରେ ଚାଟରେ ଉତ୍ତର ଦେଇପାରିବେ। ଧନ୍ୟବାଦ।",
    },
    "desk_delay": {
        "en": "Sorry for the wait. Our desk is busy right now, but a person will still reply here. If it's urgent, you can also reach {ops_contact}.",
        "hinglish": "Intezaar ke liye maaf kijiye. Hamari desk abhi busy hai, par ek vyakti yahin reply karega. Zaroori ho toh {ops_contact} par bhi baat kar sakte hain.",
        "hi": "इंतज़ार के लिए माफ़ कीजिए। हमारी डेस्क अभी व्यस्त है, पर एक व्यक्ति यहीं जवाब देगा। ज़रूरी हो तो {ops_contact} पर भी बात कर सकते हैं।",
        "ta": "காத்திருப்புக்கு மன்னிக்கவும். எங்கள் உதவி மையம் இப்போது பரபரப்பாக உள்ளது, ஆனாலும் ஒருவர் இங்கே பதில் அளிப்பார். அவசரம் என்றால் {ops_contact} ஐத் தொடர்பு கொள்ளலாம்.",
        "bn": "অপেক্ষার জন্য দুঃখিত। আমাদের ডেস্ক এখন ব্যস্ত, তবে একজন মানুষ এখানেই উত্তর দেবেন। জরুরি হলে {ops_contact}-এ যোগাযোগ করতে পারেন।",
        "te": "వేచి ఉన్నందుకు క్షమించండి. మా డెస్క్ ఇప్పుడు బిజీగా ఉంది, అయినా ఒక వ్యక్తి ఇక్కడే జవాబిస్తారు. అత్యవసరమైతే {ops_contact} ను సంప్రదించవచ్చు.",
        "kn": "ಕಾಯಿಸಿದ್ದಕ್ಕೆ ಕ್ಷಮಿಸಿ. ನಮ್ಮ ಡೆಸ್ಕ್ ಈಗ ಬ್ಯುಸಿಯಾಗಿದೆ, ಆದರೂ ಒಬ್ಬರು ಇಲ್ಲೇ ಉತ್ತರಿಸುತ್ತಾರೆ. ತುರ್ತು ಇದ್ದರೆ {ops_contact} ಅನ್ನು ಸಂಪರ್ಕಿಸಬಹುದು.",
        "ml": "കാത്തിരുന്നതിന് ക്ഷമിക്കണം. ഞങ്ങളുടെ ഡെസ്ക് ഇപ്പോൾ തിരക്കിലാണ്, എങ്കിലും ഒരാൾ ഇവിടെ മറുപടി നൽകും. അടിയന്തരമെങ്കിൽ {ops_contact} യുമായി ബന്ധപ്പെടാം.",
        "gu": "રાહ જોવડાવવા બદલ માફ કરશો. અમારું ડેસ્ક અત્યારે વ્યસ્ત છે, છતાં એક વ્યક્તિ અહીં જ જવાબ આપશે. તાત્કાલિક હોય તો {ops_contact} પર સંપર્ક કરી શકો.",
        "mr": "वाट पाहायला लावल्याबद्दल माफ करा. आमचा डेस्क सध्या व्यस्त आहे, तरीही एक व्यक्ती इथेच उत्तर देईल. तातडीचे असल्यास {ops_contact} वर संपर्क करू शकता.",
        "pa": "ਉਡੀਕ ਲਈ ਮਾਫ਼ ਕਰਨਾ। ਸਾਡਾ ਡੈਸਕ ਹੁਣ ਰੁੱਝਿਆ ਹੈ, ਪਰ ਇੱਕ ਵਿਅਕਤੀ ਇੱਥੇ ਹੀ ਜਵਾਬ ਦੇਵੇਗਾ। ਜ਼ਰੂਰੀ ਹੋਵੇ ਤਾਂ {ops_contact} ਤੇ ਸੰਪਰਕ ਕਰ ਸਕਦੇ ਹੋ।",
        "or": "ଅପେକ୍ଷା କରାଇଥିବାରୁ କ୍ଷମା କରନ୍ତୁ। ଆମ ଡେସ୍କ ଏବେ ବ୍ୟସ୍ତ ଅଛି, ତଥାପି ଜଣେ ବ୍ୟକ୍ତି ଏଠାରେ ଉତ୍ତର ଦେବେ। ଜରୁରୀ ହେଲେ {ops_contact} ରେ ଯୋଗାଯୋଗ କରିପାରିବେ।",
    },
    "handoff": {
        "en": "Thanks. A member of our team will take it from here.",
        "hinglish": "Shukriya. Hamari team ka ek member ab aapki madad karega.",
        "hi": "धन्यवाद। अब हमारी टीम का एक सदस्य आपकी मदद करेगा।",
        "ta": "நன்றி. இனி எங்கள் குழுவைச் சேர்ந்த ஒருவர் உதவுவார்.",
    },
    "write_failed": {
        "en": "Thanks. Our system is slow right now; our team will finish this for you shortly.",
        "hinglish": "Shukriya. Hamara system abhi slow hai, hamari team thodi der mein yeh poora kar degi.",
        "hi": "धन्यवाद। हमारा सिस्टम अभी धीमा है, हमारी टीम थोड़ी देर में इसे पूरा कर देगी।",
        "ta": "நன்றி. எங்கள் அமைப்பு இப்போது மெதுவாக உள்ளது; எங்கள் குழு விரைவில் இதை முடிக்கும்.",
    },
    "closed": {
        "en": "This request is already closed. For anything else, please contact {ops_contact}.",
        "hinglish": "Yeh request band ho chuki hai. Kuch aur ho toh {ops_contact} par sampark karein.",
        "hi": "यह अनुरोध बंद हो चुका है। कुछ और हो तो {ops_contact} पर संपर्क करें।",
        "ta": "இந்தக் கோரிக்கை முடிந்துவிட்டது. வேறு ஏதேனும் இருந்தால் {ops_contact} ஐத் தொடர்பு கொள்ளுங்கள்.",
    },
}

MISSING = {
    "line1": {"en": "your house/flat number and street", "hinglish": "ghar/flat number aur gali",
              "hi": "मकान/फ़्लैट नंबर और गली", "ta": "வீடு/ஃபிளாட் எண் மற்றும் தெரு"},
    "landmark": {"en": "a nearby landmark", "hinglish": "paas ka koi landmark",
                 "hi": "पास का कोई लैंडमार्क", "ta": "அருகிலுள்ள அடையாளம்"},
    "pincode": {"en": "the 6-digit pincode", "hinglish": "6 digit ka pincode",
                "hi": "6 अंकों का पिनकोड", "ta": "6 இலக்க பின்கோடு"},
}
AND = {"en": " and ", "hinglish": " aur ", "hi": " और ", "ta": " மற்றும் "}

WEEKDAY_NAMES = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hinglish": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
    "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"],
}


def render(key: str, lang: str, **kw) -> str:
    lang = lang if lang in LANGS else "en"
    return T[key].get(lang, T[key]["en"]).format(**kw)


MONTHS = {
    "hi": ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
    "ta": ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்", "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"],
}


def fmt_date(d, lang: str) -> str:
    lang = lang if lang in WEEKDAY_NAMES else "en"
    month = MONTHS[lang][d.month - 1] if lang in MONTHS else d.strftime("%b")
    return f"{WEEKDAY_NAMES[lang][d.weekday()]} {d.day} {month}"


def formal(text: str, lang: str, name: str) -> str:
    """Brand tone "formal": respectful greeting, no casual words."""
    if not name:
        return text
    swaps = {
        "en": [(f"Hi {name},", f"Dear {name},"), ("Thank you!", "Thank you."), ("Sure.", "Certainly.")],
        "hinglish": [(f"Namaste {name},", f"Namaste {name} ji,"), ("Zaroor.", "Ji zaroor.")],
        "hi": [(f"नमस्ते {name},", f"नमस्ते {name} जी,")],
        "ta": [(f"வணக்கம் {name},", f"வணக்கம் {name} அவர்களே,")],
    }
    for a, b in swaps.get(lang, []):
        text = text.replace(a, b)
    return text


# ---- extra languages (bn, te, kn, ml, gu), merged into the tables above ----
import re as _re  # noqa: E402

from . import templates_extra as _x  # noqa: E402
from . import templates_extra2 as _x2  # noqa: E402

for _k, _v in _x.EXTRA.items():
    T[_k].update(_v)
SLOT_NAMES.update(_x.SLOT_NAMES)
for _k, _v in _x.MISSING.items():
    MISSING[_k].update(_v)
AND.update(_x.AND)
WEEKDAY_NAMES.update(_x.WEEKDAY_NAMES)
MONTHS.update(_x.MONTHS)
for _mod in (_x2,):
    for _k, _v in _mod.EXTRA.items():
        T[_k].update(_v)
    SLOT_NAMES.update(_mod.SLOT_NAMES)
    for _k, _v in _mod.MISSING.items():
        MISSING[_k].update(_v)
    AND.update(_mod.AND)
    WEEKDAY_NAMES.update(_mod.WEEKDAY_NAMES)
    MONTHS.update(_mod.MONTHS)

# "Yes, I still want it" after a refusal: the opening question without its greeting and its
# "we couldn't reach you" line (the first two sentences in every language).
T["ask_when"] = {_l: _re.split(r"(?<=[.।])\s+", _t, maxsplit=2)[2]
                 for _l, _t in T["open_CUSTOMER_NOT_REACHABLE"].items()}

# "Where is my order?" while nothing is booked: the opening without its greeting, so it says what
# happened at the door and what we need now. STATUS_ASK is only the second half.
for _k in [k for k in T if k.startswith("open_")]:
    T["status_" + _k[5:]] = {_l: _re.split(r"(?<=[.।])\s+", _t, maxsplit=1)[1] for _l, _t in T[_k].items()}
    T["fact_" + _k[5:]] = {_l: _re.split(r"(?<=[.।])\s+", _t, maxsplit=2)[1] for _l, _t in T[_k].items()}
# Once something is booked: the "done" message without its first word ("Done.").
for _k in ("done_reattempt", "done_address", "done_prepaid"):
    T["status_" + _k] = {_l: _re.split(r"(?<=[.।])\s+", _t, maxsplit=1)[1] for _l, _t in T[_k].items()}

# Quick replies shown as buttons in the customer chat; tapping one sends exactly this text.
TRACK_ASK = {"en": "Where is my order?", "hinglish": "Mera order kahan hai?", "hi": "मेरा ऑर्डर कहाँ है?",
             "ta": "என் ஆர்டர் எங்கே?", "bn": "আমার অর্ডার কোথায়?", "te": "నా ఆర్డర్ ఎక్కడ ఉంది?",
             "kn": "ನನ್ನ ಆರ್ಡರ್ ಎಲ್ಲಿದೆ?", "ml": "എന്റെ ഓർഡർ എവിടെ?", "gu": "મારો ઓર્ડર ક્યાં છે?",
             "mr": "माझी ऑर्डर कुठे आहे?", "pa": "ਮੇਰਾ ਆਰਡਰ ਕਿੱਥੇ ਹੈ?", "or": "ମୋ ଅର୍ଡର କେଉଁଠି?"}
QUICK_YES_NO = {"en": ("Yes", "No"), "hinglish": ("Haan", "Nahi"), "hi": ("हाँ", "नहीं"), "ta": ("ஆம்", "இல்லை"),
                "bn": ("হ্যাঁ", "না"), "te": ("అవును", "కాదు"), "kn": ("ಹೌದು", "ಇಲ್ಲ"), "ml": ("അതെ", "ഇല്ല"),
                "gu": ("હા", "ના"), "mr": ("होय", "नाही"), "pa": ("ਹਾਂ", "ਨਹੀਂ"), "or": ("ହଁ", "ନା")}

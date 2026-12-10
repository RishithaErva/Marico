"""Language -> speech locale / voice mapping for browser (Web Speech API), server TTS and Twilio."""
import os
import re

LANGUAGES = {
    # name: (BCP-47 locale, Twilio <Say> voice, native-script note for the LLM)
    "Hindi": ("hi-IN", "Google.hi-IN-Standard-A", "write in Devanagari script, never Roman letters (e.g. 'नमस्ते जी, कितने पीस भेज दूँ?'); natural Hinglish words are fine"),
    "English": ("en-IN", "Google.en-IN-Standard-A", "simple Indian English"),
    "Tamil": ("ta-IN", "Google.ta-IN-Standard-A", "write in Tamil script, never Roman letters (e.g. 'வணக்கம், எத்தனை பீஸ் அனுப்பட்டும்?')"),
    "Telugu": ("te-IN", "Google.te-IN-Standard-A", "write in Telugu script, never Roman letters (e.g. 'నమస్తే, ఎన్ని పీసులు పంపాలి?')"),
    "Kannada": ("kn-IN", "Google.kn-IN-Standard-A", "write in Kannada script, never Roman letters"),
    "Malayalam": ("ml-IN", "Google.ml-IN-Standard-A", "write in Malayalam script, never Roman letters"),
    "Marathi": ("mr-IN", "Google.mr-IN-Standard-A", "write Marathi in Devanagari script, never Roman letters"),
    "Gujarati": ("gu-IN", "Google.gu-IN-Standard-A", "write in Gujarati script, never Roman letters"),
    "Bengali": ("bn-IN", "Google.bn-IN-Standard-A", "write in Bengali script, never Roman letters"),
    # Assamese uses the same alphabet as Bengali plus ৰ (ra) and ৱ (wa); the words and grammar are Assamese.
    "Assamese": ("as-IN", "Google.bn-IN-Standard-A", "write in Assamese (অসমীয়া) using the Assamese alphabet with ৰ and "
                 "ৱ, never Roman letters and never Bengali words (e.g. 'নমস্কাৰ, কিমান পিচ পঠিয়াম?')"),
    "Odia": ("or-IN", "Google.hi-IN-Standard-A", "write in Odia script, never Roman letters (e.g. 'ନମସ୍କାର, କେତେ ପିସ୍ ପଠାଇବି?')"),
}

# Voices: the free voice service (edge-tts) has no Assamese or Odia voice. Microsoft's Azure Speech does
# (free tier: 0.5 million characters a month). With AZURE_SPEECH_KEY + AZURE_SPEECH_REGION in .env those two
# languages use Azure's own voices. Without a key, Assamese is read by the Bengali voice (same alphabet, so it
# is understandable but has a Bengali accent), and Odia (its own script, which no free voice can read) falls back
# to Hindi, with the agent offering English.
AZURE_VOICES = {"Assamese": "as-IN-YashicaNeural", "Odia": "or-IN-SubhasiniNeural"}


def azure_enabled() -> bool:
    return bool(os.getenv("AZURE_SPEECH_KEY") and os.getenv("AZURE_SPEECH_REGION"))


def resolve(language: str) -> str:
    lang = (language or "Hindi").strip().title()
    if lang == "Odia" and not azure_enabled():
        lang = "Hindi"
    return lang if lang in LANGUAGES else "Hindi"


def azure_voice(language: str):
    """Azure voice to use for this language, or None (then edge-tts is used)."""
    return AZURE_VOICES.get(resolve(language)) if azure_enabled() else None


def locale(language: str) -> str:
    return LANGUAGES[resolve(language)][0]


def twilio_voice(language: str) -> str:
    return LANGUAGES[resolve(language)][1]


def script_hint(language: str) -> str:
    return LANGUAGES[resolve(language)][2]


# Neural voices used for the web simulator's server-side TTS (edge-tts). Female, to match the persona
# ("मैं Marico से बोल रही हूँ"). Male alternatives: hi-IN-MadhurNeural, en-IN-PrabhatNeural, etc.
EDGE_VOICES = {
    "Hindi": "hi-IN-SwaraNeural", "English": "en-IN-NeerjaNeural", "Tamil": "ta-IN-PallaviNeural",
    "Telugu": "te-IN-ShrutiNeural", "Kannada": "kn-IN-SapnaNeural", "Malayalam": "ml-IN-SobhanaNeural",
    "Marathi": "mr-IN-AarohiNeural", "Gujarati": "gu-IN-DhwaniNeural", "Bengali": "bn-IN-TanishaaNeural",
    "Assamese": "bn-IN-TanishaaNeural",  # no free Assamese voice: the Bengali one reads the shared alphabet
}


def edge_voice(language: str) -> str:
    return EDGE_VOICES.get(resolve(language), EDGE_VOICES["Hindi"])


# What a person says while working, by what they're doing (masks model latency like a human "ji, ek second...").
# The web simulator picks the kind from what the retailer just said; it never plays the same line twice in a row.
FILLERS = {
    "Hindi": {"default": ["जी, एक सेकंड।", "जी, बस एक पल।"], "items": ["जी, लिख रही हूँ।", "अच्छा जी, जोड़ रही हूँ।"],
              "total": ["जी, बिल बना रही हूँ।", "जी, एक बार जोड़ लेती हूँ।"], "confirm": ["जी, ऑर्डर पक्का कर रही हूँ।"]},
    "English": {"default": ["Sure, one moment.", "Okay, just a second."], "items": ["Okay, noting that down.", "Sure, adding that."],
                "total": ["Okay, let me total it up."], "confirm": ["Great, placing the order now."]},
    "Marathi": {"default": ["हो, एक सेकंद."], "items": ["हो, लिहून घेते."], "total": ["हो, बिल करते."],
                "confirm": ["हो, ऑर्डर पक्की करते."]},
    "Gujarati": {"default": ["હા, એક સેકન્ડ."], "items": ["હા, લખી લઉં છું."], "total": ["હા, બિલ બનાવું છું."],
                 "confirm": ["હા, ઓર્ડર કન્ફર્મ કરું છું."]},
    "Assamese": {"default": ["বাৰু, এক মিনিট।"], "items": ["বাৰু, লিখি লৈছোঁ।"], "total": ["বাৰু, বিল কৰি আছোঁ।"],
                 "confirm": ["বাৰু, অৰ্ডাৰ কনফাৰ্ম কৰি আছোঁ।"]},
    "Odia": {"default": ["ହଉ, ଗୋଟେ ମିନିଟ୍।"], "items": ["ହଉ, ଲେଖୁଛି।"], "total": ["ହଉ, ବିଲ୍ କରୁଛି।"],
             "confirm": ["ହଉ, ଅର୍ଡର କନଫର୍ମ କରୁଛି।"]},
    "Bengali": {"default": ["ঠিক আছে, এক সেকেন্ড।"], "items": ["ঠিক আছে, লিখে নিচ্ছি।"], "total": ["ঠিক আছে, বিল করছি।"],
                "confirm": ["ঠিক আছে, অর্ডার কনফার্ম করছি।"]},
    "Tamil": {"default": ["சரி, ஒரு நிமிடம்."], "items": ["சரி, எழுதிக்கொள்கிறேன்."], "total": ["சரி, பில் போடுகிறேன்."],
              "confirm": ["சரி, ஆர்டர் உறுதி செய்கிறேன்."]},
    "Telugu": {"default": ["సరే, ఒక్క క్షణం."], "items": ["సరే, రాసుకుంటున్నాను."], "total": ["సరే, బిల్ చేస్తున్నాను."],
               "confirm": ["సరే, ఆర్డర్ కన్ఫర్మ్ చేస్తున్నాను."]},
    "Kannada": {"default": ["ಸರಿ, ಒಂದು ಕ್ಷಣ."], "items": ["ಸರಿ, ಬರೆದುಕೊಳ್ಳುತ್ತಿದ್ದೇನೆ."], "total": ["ಸರಿ, ಬಿಲ್ ಮಾಡುತ್ತಿದ್ದೇನೆ."],
                "confirm": ["ಸರಿ, ಆರ್ಡರ್ ಕನ್ಫರ್ಮ್ ಮಾಡುತ್ತಿದ್ದೇನೆ."]},
    "Malayalam": {"default": ["ശരി, ഒരു നിമിഷം."], "items": ["ശരി, എഴുതിയെടുക്കുന്നു."], "total": ["ശരി, ബിൽ ആക്കുന്നു."],
                  "confirm": ["ശരി, ഓർഡർ ഉറപ്പാക്കുന്നു."]},
}

# Tiny "I'm listening" sounds a rep makes while the retailer is still listing items.
BACKCHANNELS = {
    "Hindi": ["हाँ जी", "जी", "अच्छा"], "English": ["Mm-hmm", "Okay", "Right"], "Marathi": ["हो", "बरं"],
    "Gujarati": ["હા", "હા જી"], "Bengali": ["হ্যাঁ", "আচ্ছা"], "Assamese": ["হয়", "বাৰু"], "Odia": ["ହଁ", "ହଉ"], "Tamil": ["சரி", "ஆமாம்"], "Telugu": ["సరే", "హా"],
    "Kannada": ["ಸರಿ", "ಹೌದು"], "Malayalam": ["ശരി", "ഉം"],
}


def filler(language: str) -> str:
    return FILLERS[resolve(language)]["default"][0]


def voice_kit(language: str) -> dict:
    lang = resolve(language)
    return {"fillers": FILLERS[lang], "backchannels": BACKCHANNELS[lang]}


# Fixed lines for the few moments code speaks instead of the model (the model failed twice to answer).
CALLBACK_OK = {
    "Hindi": "ठीक है जी, मैं आपको {time} call करूँगी। धन्यवाद!", "English": "Sure, I'll call you back {time}. Thank you!",
    "Marathi": "ठीक आहे जी, मी तुम्हाला नंतर call करते. धन्यवाद!", "Gujarati": "ઠીક છે જી, હું તમને પછી call કરીશ. આભાર!",
    "Bengali": "ঠিক আছে, আমি আপনাকে পরে call করব। ধন্যবাদ!", "Assamese": "বাৰু, মই আপোনাক পিছত call কৰিম। ধন্যবাদ!",
    "Odia": "ହଉ, ମୁଁ ଆପଣଙ୍କୁ ପରେ call କରିବି। ଧନ୍ୟବାଦ!", "Tamil": "சரி, நான் உங்களுக்கு பிறகு call பண்றேன். நன்றி!",
    "Telugu": "సరే, నేను మీకు తర్వాత call చేస్తాను. ధన్యవాదాలు!", "Kannada": "ಸರಿ, ನಾನು ನಿಮಗೆ ನಂತರ call ಮಾಡುತ್ತೇನೆ. ಧನ್ಯವಾದಗಳು!",
    "Malayalam": "ശരി, ഞാൻ നിങ്ങളെ പിന്നീട് call ചെയ്യാം. നന്ദി!",
}
PLACE_OR_CHANGE = {
    "Hindi": "जी, बस एक बात पक्की कर लूँ: क्या मैं यह order place कर दूँ, या इसमें कुछ बदलना है?",
    "English": "Just to be sure: shall I place this order, or would you like to change something?",
    "Marathi": "फक्त खात्री करते: हा order place करू का, की काही बदलायचं आहे?",
    "Gujarati": "ફક્ત ખાતરી કરી લઉં: આ order place કરું, કે કંઈ બદલવું છે?",
    "Bengali": "একটু নিশ্চিত হয়ে নিই: অর্ডারটা place করব, নাকি কিছু বদলাতে চান?",
    "Assamese": "অলপ নিশ্চিত হৈ লওঁ: অৰ্ডাৰটো place কৰিম নে, নে কিবা সলনি কৰিব বিচাৰে?",
    "Odia": "ଟିକେ ନିଶ୍ଚିତ କରିନିଏ: ଏହି order place କରିବି, ନା କିଛି ବଦଳାଇବେ?",
    "Tamil": "ஒரு முறை உறுதி செய்கிறேன்: இந்த order-ஐ place செய்யட்டுமா, அல்லது ஏதாவது மாற்ற வேண்டுமா?",
    "Telugu": "ఒక్కసారి నిర్ధారించుకుంటాను: ఈ order place చేయనా, లేక ఏదైనా మార్చాలా?",
    "Kannada": "ಒಮ್ಮೆ ಖಚಿತಪಡಿಸಿಕೊಳ್ಳುತ್ತೇನೆ: ಈ order place ಮಾಡಲೇ, ಅಥವಾ ಏನಾದರೂ ಬದಲಾಯಿಸಬೇಕೇ?",
    "Malayalam": "ഒന്ന് ഉറപ്പാക്കട്ടെ: ഈ order place ചെയ്യട്ടെ, അതോ എന്തെങ്കിലും മാറ്റണോ?",
}


def line(table: dict, language: str, **kw) -> str:
    return table[resolve(language)].format(**kw)

STILL_THERE = {
    "Hindi": "हेलो जी, क्या आप मुझे सुन पा रहे हैं?", "English": "Hello, can you hear me?",
    "Marathi": "हॅलो, तुम्हाला माझा आवाज येतोय का?", "Gujarati": "હેલો, તમને મારો અવાજ સંભળાય છે?",
    "Bengali": "হ্যালো, আপনি কি আমার কথা শুনতে পাচ্ছেন?", "Assamese": "হেল্ল', আপুনি মোৰ কথা শুনিব পাইছে নে?",
    "Odia": "ହେଲୋ, ଆପଣ ମୋ କଥା ଶୁଣିପାରୁଛନ୍ତି କି?", "Tamil": "ஹலோ, நான் பேசுவது கேட்கிறதா?",
    "Telugu": "హలో, నా మాట వినిపిస్తోందా?", "Kannada": "ಹಲೋ, ನನ್ನ ಮಾತು ಕೇಳಿಸುತ್ತಿದೆಯಾ?",
    "Malayalam": "ഹലോ, ഞാൻ പറയുന്നത് കേൾക്കാമോ?",
}
NO_REPLY_BYE = {
    "Hindi": "लगता है आवाज़ नहीं आ रही। मैं आपको बाद में call करती हूँ। धन्यवाद!",
    "English": "It seems the line isn't clear. I'll call you back later. Thank you!",
    "Marathi": "आवाज येत नाहीये असं दिसतं. मी तुम्हाला नंतर call करते. धन्यवाद!",
    "Gujarati": "લાગે છે અવાજ નથી આવતો. હું તમને પછી call કરીશ. આભાર!",
    "Bengali": "মনে হচ্ছে আওয়াজ আসছে না। আমি আপনাকে পরে call করব। ধন্যবাদ!",
    "Assamese": "মাত শুনা পোৱা নাই যেন লাগিছে। মই আপোনাক পিছত call কৰিম। ধন্যবাদ!",
    "Odia": "ସ୍ୱର ଶୁଣାଯାଉନି ବୋଧେ। ମୁଁ ଆପଣଙ୍କୁ ପରେ call କରିବି। ଧନ୍ୟବାଦ!",
    "Tamil": "குரல் கேட்கவில்லை போல. நான் பிறகு call பண்றேன். நன்றி!",
    "Telugu": "వాయిస్ వినిపించడం లేదనిపిస్తోంది. నేను తర్వాత call చేస్తాను. ధన్యవాదాలు!",
    "Kannada": "ಧ್ವನಿ ಕೇಳಿಸುತ್ತಿಲ್ಲ ಅನಿಸುತ್ತದೆ. ನಾನು ನಂತರ call ಮಾಡುತ್ತೇನೆ. ಧನ್ಯವಾದಗಳು!",
    "Malayalam": "ശബ്ദം കേൾക്കുന്നില്ലെന്ന് തോന്നുന്നു. ഞാൻ പിന്നീട് call ചെയ്യാം. നന്ദി!",
}


# Pack sizes for the voice. Indian-language voices misread English units next to other numbers (Telugu read
# "1 litre 10 pieces" as "okati ganta", "one hour"): say the unit in the language's own script and pause
# before the next number ("1 లీటరు, 10 పీసులు"). Only the audio changes; the screen text stays as written.
_UNITS = {  # litre, ml, kg, g
    "Telugu": ("లీటర్లు", "మిల్లీలీటర్లు", "కిలో", "గ్రాములు"),
    "Tamil": ("லிட்டர்", "மில்லி லிட்டர்", "கிலோ", "கிராம்"),
    "Kannada": ("ಲೀಟರ್", "ಮಿಲಿ ಲೀಟರ್", "ಕಿಲೋ", "ಗ್ರಾಂ"),
    "Malayalam": ("ലിറ്റർ", "മില്ലി ലിറ്റർ", "കിലോ", "ഗ്രാം"),
    "Marathi": ("लिटर", "मिली लिटर", "किलो", "ग्रॅम"),
    "Gujarati": ("લિટર", "મિલી લિટર", "કિલો", "ગ્રામ"),
    "Bengali": ("লিটার", "মিলি লিটার", "কেজি", "গ্রাম"),
    "Assamese": ("লিটাৰ", "মিলি লিটাৰ", "কেজি", "গ্ৰাম"),
    "Odia": ("ଲିଟର", "ମିଲି ଲିଟର", "କିଲୋ", "ଗ୍ରାମ"),
}
_PACK = re.compile(r"(\d+(?:\.\d+)?)\s*(litres?|liters?|ltrs?|l|ml|kgs?|g|gm|grams?)(?![a-z])(?=(\s+\d)?)", re.I)


_TE_NUM = {"1": "ఒక", "2": "రెండు", "3": "మూడు", "4": "నాలుగు", "5": "ఐదు", "10": "పది"}


def for_speech(text: str, language: str) -> str:
    language = resolve(language)
    units = _UNITS.get(resolve(language))
    if not units:  # Hindi and English voices read these well
        return text
    def unit(m):
        u = m.group(2).lower()
        word = units[1] if u == "ml" else units[2] if u.startswith("kg") else units[3] if u.startswith("g") else units[0]
        n = m.group(1)
        if language == "Telugu" and n in _TE_NUM:  # the Telugu voice reads a bare "1" here as "1½" or "1 hour"
            n, word = _TE_NUM[n], ("లీటరు" if n == "1" and word == "లీటర్లు" else word)
        return f"{n} {word}" + ("," if m.group(3) else "")
    return _PACK.sub(unit, text)


# The Indian scripts share one Unicode layout (same letter, same offset in each block), so a letter the model
# wrote in the wrong script ("ನಮస్తే ਜੀ" in a Kannada reply: Telugu and Gurmukhi letters) maps exactly onto the
# right one. Hindi is left alone.
_BLOCK = {"Marathi": 0x0900, "Bengali": 0x0980, "Assamese": 0x0980, "Gujarati": 0x0A80, "Odia": 0x0B00,
          "Tamil": 0x0B80, "Telugu": 0x0C00, "Kannada": 0x0C80, "Malayalam": 0x0D00}


def fix_script(text: str, language: str) -> str:
    base = _BLOCK.get(resolve(language))
    if not base or not text:
        return text
    import unicodedata
    # Urdu/Arabic-script words ("ಒಂದು چھوٹا suggestion"): none of these languages uses that script
    text = re.sub(r"\s*[\u0600-\u06FF\u0750-\u077F]+", "", text)
    out = []
    for ch in text:
        c = ord(ch)
        if 0x0900 <= c <= 0x0D7F and not base <= c < base + 0x80 and c not in (0x0964, 0x0965):  # keep the danda
            t = chr(base + (c & 0x7F))
            out.append(t if unicodedata.name(t, "") else ch)
        else:
            out.append(ch)
    return "".join(out)


# "Can we talk for two minutes?" said naturally (the model wrote "ఇద్దరు నిమిషాలు", "two PEOPLE minutes", in Telugu).
TWO_MINUTES = {
    "English": "Do you have two minutes to talk now?", "Telugu": "ఇప్పుడు రెండు నిమిషాలు మాట్లాడగలరా?",
    "Tamil": "இப்போ ரெண்டு நிமிஷம் பேசலாமா?", "Kannada": "ಈಗ ಎರಡು ನಿಮಿಷ ಮಾತಾಡಬಹುದಾ?",
    "Malayalam": "ഇപ്പോൾ രണ്ട് മിനിറ്റ് സംസാരിക്കാമോ?", "Marathi": "आता दोन मिनिटं बोलू शकतो का?",
    "Gujarati": "અત્યારે બે મિનિટ વાત કરી શકીએ?", "Bengali": "এখন দুই মিনিট কথা বলা যাবে?",
    "Assamese": "এতিয়া দুমিনিট কথা পাতিব পাৰিমনে?", "Odia": "ଏବେ ଦୁଇ ମିନିଟ୍ କଥା ହୋଇପାରିବା କି?",
}


# Extra guidance for each language (not Hindi). In live tests the model slipped into Hindi when the language shares
# or resembles Hindi: Marathi came out as Hindi ("मैं Marico से बोल रही हूँ"), Odia used "କ୍ଯା" (kya), and Assamese
# said "আজি" (today) for an order weeks old. Each gets its own word for "last time" and a short example.
_EXTRA = {
    "Marathi": "speak MARATHI, not Hindi: मी / आहे / तुम्ही / केले / किती / पाठवू, never मैं / है / आप / किया / कितना / "
               "भेजूँ. \"last time\" = मागच्या वेळी. Example: 'नमस्कार Patel ji! मी Marico कडून बोलत आहे.' / 'मागच्या वेळी "
               "तुम्ही Parachute 500 ml चे 12 pieces घेतले होते. या वेळी किती पाठवू?'",
    "Telugu": "\"last time\" = గతసారి",
    "Tamil": "\"last time\" = போன தடவை",
    "Kannada": "\"last time\" = ಹಿಂದಿನ ಸಲ",
    "Malayalam": "\"last time\" = കഴിഞ്ഞ തവണ",
    "Gujarati": "\"last time\" = ગયા વખતે",
    "Bengali": "\"last time\" = গতবার",
    "Assamese": "\"last time\" = আগৰ বাৰ (আজি means today: only for an order placed today)",
    "Odia": "\"last time\" = ଗତଥର; ask 'ମୁଁ order place କରିଦେବି କି?'",
}


def language_guide(language: str) -> str:
    """The prompt's language line: script, plus (not for Hindi) vocabulary rules for this language."""
    lang = resolve(language)
    hint = script_hint(lang)
    if lang in _EXTRA:
        hint += f"; {_EXTRA[lang]}; never use Hindi words (क्या / kya, है, मैं, आप) written in {lang} letters"
    return hint


def fix_marathi(text: str, language: str) -> str:
    """Hindi words the model still slips into Marathi (same script), seen in live tests: "एक बार", "क्या मी ...?"."""
    if resolve(language) != "Marathi" or not text:
        return text
    text = text.replace("एक बार", "एकदा")
    return re.sub(r"(^|[\s.,!?।])क्या\s+", r"\1", text)

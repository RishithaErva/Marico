"""Language -> speech locale / voice mapping for browser (Web Speech API), server TTS and Twilio."""
import os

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

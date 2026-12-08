"""Language -> speech locale / voice mapping for browser (Web Speech API), server TTS and Twilio."""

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
}

# Languages in the data without reliable STT/TTS support on our free stack: fall back
# and offer the retailer a choice in the greeting. (Production: add a vendor that supports them.)
FALLBACK = {"Odia": "Hindi", "Assamese": "Hindi"}


def resolve(language: str) -> str:
    lang = (language or "Hindi").strip().title()
    lang = FALLBACK.get(lang, lang)
    return lang if lang in LANGUAGES else "Hindi"


def locale(language: str) -> str:
    return LANGUAGES[resolve(language)][0]


def twilio_voice(language: str) -> str:
    return LANGUAGES[resolve(language)][1]


def script_hint(language: str) -> str:
    return LANGUAGES[resolve(language)][2]


# Neural voices used for the web simulator's server-side TTS (edge-tts). Female, to match the "Asha" persona.
EDGE_VOICES = {
    "Hindi": "hi-IN-SwaraNeural", "English": "en-IN-NeerjaNeural", "Tamil": "ta-IN-PallaviNeural",
    "Telugu": "te-IN-ShrutiNeural", "Kannada": "kn-IN-SapnaNeural", "Malayalam": "ml-IN-SobhanaNeural",
    "Marathi": "mr-IN-AarohiNeural", "Gujarati": "gu-IN-DhwaniNeural", "Bengali": "bn-IN-TanishaaNeural",
}


def edge_voice(language: str) -> str:
    return EDGE_VOICES[resolve(language)]


# Short acknowledgement the web simulator plays if the reply takes a moment (masks LLM latency, like a human "ji...").
FILLERS = {
    "Hindi": "जी, एक सेकंड।", "English": "Sure, one moment.", "Tamil": "சரி, ஒரு நிமிடம்.",
    "Telugu": "సరే, ఒక్క క్షణం.", "Kannada": "ಸರಿ, ಒಂದು ಕ್ಷಣ.", "Malayalam": "ശരി, ഒരു നിമിഷം.",
    "Marathi": "हो, एक सेकंद.", "Gujarati": "હા, એક સેકન્ડ.", "Bengali": "ঠিক আছে, এক সেকেন্ড।",
}


def filler(language: str) -> str:
    return FILLERS[resolve(language)]

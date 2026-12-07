"""Language -> speech locale / voice mapping for browser (Web Speech API), server TTS and Twilio."""

LANGUAGES = {
    # name: (BCP-47 locale, Twilio <Say> voice, native-script note for the LLM)
    "Hindi": ("hi-IN", "Google.hi-IN-Standard-A", "Devanagari script; natural Hinglish with English product names is fine"),
    "English": ("en-IN", "Google.en-IN-Standard-A", "simple Indian English"),
    "Tamil": ("ta-IN", "Google.ta-IN-Standard-A", "Tamil script"),
    "Telugu": ("te-IN", "Google.te-IN-Standard-A", "Telugu script"),
    "Kannada": ("kn-IN", "Google.kn-IN-Standard-A", "Kannada script"),
    "Malayalam": ("ml-IN", "Google.ml-IN-Standard-A", "Malayalam script"),
    "Marathi": ("mr-IN", "Google.mr-IN-Standard-A", "Devanagari script (Marathi)"),
    "Gujarati": ("gu-IN", "Google.gu-IN-Standard-A", "Gujarati script"),
    "Bengali": ("bn-IN", "Google.bn-IN-Standard-A", "Bengali script"),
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

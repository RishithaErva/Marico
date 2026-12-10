"""Deterministic checks on what the retailer actually said, used as guardrails on the LLM.

These are deliberately conservative: when in doubt they make the agent ASK rather than act.
Coverage: Hindi/Hinglish (Roman + Devanagari) and English, plus common yes-words in the other
supported languages. Production would replace this with a small multilingual classifier.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List

from .data import Product

_YES = ["haan", "han", "haa", "ha ji", "haanji", "hanji", "ji haan", "yes", "yeah", "yep", "ok", "okay", "theek",
        "thik", "sahi", "confirm", "kar do", "kardo", "kar dijiye", "bilkul", "pakka", "chalega", "done", "sure",
        "go ahead", "place it", "bhej do", "हाँ", "हां", "हा", "जी", "ठीक", "सही", "कन्फर्म", "कंफर्म", "पक्का",
        "बिल्कुल", "कर दो", "कर दीजिए", "भेज दो", "चलेगा",
        "aamaam", "sari", "ஆமா", "சரி", "avunu", "అవును", "సరే", "houdu", "ಹೌದು", "ಸರಿ", "athe", "അതെ", "ശരി",
        "ho", "हो", "हो जाओ", "હા", "બરાબર", "hyan", "হ্যাঁ", "ঠিক", "হয়", "বাৰু", "ହଁ", "ହଉ", "ଠିକ୍",
        # Telugu: "avunandi", "alaage", "ok cheyandi", "pettandi" (place it), "tappakunda" (sure)
        "అవునండి", "avunandi", "sare", "ఓకే", "అలాగే", "alage", "alaage", "తప్పకుండా", "tappakunda", "చేయండి",
        "cheyandi", "చేసేయండి", "chesey", "పెట్టండి", "pettandi", "పెట్టేయండి", "pettey", "హాం", "హా ", "కన్ఫర్మ్",
        # Tamil, Kannada, Malayalam, Marathi, Gujarati, Bengali
        "aamam", "seri", "ஓகே", "பண்ணுங்க", "pannunga", "போடுங்க", "podunga", "ಓಕೆ", "ಆಯ್ತು", "aaytu", "ಮಾಡಿ ",
        "ഓക്കെ", "ഓക്കേ", "ഉവ്വ്", "sheri", "ചെയ്തോളൂ", "चालेल", "chalel", "ઓકે", "ચાલશે", "chalse", "ওকে", "হাঁ"]
_NO = ["nahi", "nahin", "nai", "na ", "mat ", "no", "not", "don't", "dont", "wait", "ruko", "ruk ", "galat", "wrong",
       "change", "badal", "नहीं", "नही", "मत", "रुको", "गलत", "बदल", "illa", "இல்லை", "ledu", "లేదు", "illa", "ಇಲ್ಲ",
       "venda", "വേണ്ട", "nako", "नको", "ના", "না", "নহয়", "নালাগে", "ନା", "ନାହିଁ", "ଦରକାର ନାହିଁ",
       "వద్దు", "vaddu", "ఆగండి", "aagandi", "ఆపండి", "కాదు", "kaadu", "మార్చండి", "வேண்டாம்", "vendam",
       "ಬೇಡ", "beda", "નહીં", "नको ", "cancel"]
# "Nothing else" is not a "no" to the order: "అవును, ఇంకేమీ లేదు" = "yes, nothing more". Removed before judging.
_NOTHING_ELSE = ["aur kuch nahi", "aur kuchh nahi", "kuch aur nahi", "और कुछ नहीं", "कुछ और नहीं", "nothing else",
                 "ఇంకేమీ లేదు", "ఇంకేం లేదు", "ఇంకా ఏమీ లేదు", "ఇంకేమి లేదు", "ఇంకేం వద్దు", "inkemi ledu",
                 "inkem ledu", "inka emi ledu", "inkem vaddu", "வேற எதுவும் இல்லை", "வேற ஒன்னும் இல்லை",
                 "ಬೇರೆ ಏನೂ ಇಲ್ಲ", "ಬೇರೆ ಏನೂ ಬೇಡ", "വേറെ ഒന്നും വേണ്ട", "വേറെ ഒന്നുമില്ല", "आणखी काही नको",
                 "બીજું કંઈ નહીં", "আর কিছু না", "আর কিছু লাগবে না", "ଆଉ କିଛି ନାହିଁ"]


def _has(text: str, words: Iterable[str]) -> bool:
    t = f" {text.lower()} "
    for w in words:
        w = w.lower()
        if re.match(r"^[a-z' ]+$", w.strip()):  # latin word: match on word boundaries
            if re.search(rf"(?<![a-z]){re.escape(w.strip())}(?![a-z])", t):
                return True
        elif w in t:
            return True
    return False


def is_affirmative(text: str) -> bool:
    """True for a clear yes. 'Haan, aur kuch nahi' = yes; 'Nahi, bas' = not a yes."""
    for p in _NOTHING_ELSE:
        text = re.sub(re.escape(p), " ", text or "", flags=re.I)
    if not text or not _has(text, _YES):
        return False
    if not _has(text, _NO):
        return True
    t = text.lower().strip()
    if any(t.startswith(w) for w in ("haan", "han", "yes", "ok", "theek", "ji haan", "हाँ", "हां", "confirm")):
        # "Haan, aur kuch nahi" is a yes ("nothing else"); "haan, par abhi mat karo" is not ("but don't, yet")
        parts = re.split(r"[,.;!?।|]+", t)
        later = " ".join(parts[1:]) if len(parts) > 1 and " ".join(parts[1:]).strip() else t.split(" ", 1)[-1]
        return not _has(" " + later + " ", ["mat ", "don't", "dont", "wait", "ruko", "ruk ", "galat", "wrong",
                                            "cancel", "abhi nahi", "not now", "मत ", "रुको", "गलत"])
    # Blunt or rude retailers: "faltu time waste mat karo, haan theek hai confirm". The "mat" (don't) belongs
    # to the grumble; what counts is the last clause that says yes or no.
    clauses = [c for c in re.split(r"[,.;!?।|]+", t) if _has(c, _YES) or _has(c, _NO)]
    return bool(clauses) and _has(clauses[-1], _YES) and not _has(clauses[-1], _NO)


_NUM_WORDS = ["ek", "do", "teen", "char", "chaar", "paanch", "panch", "chhe", "chhah", "che", "saat", "aath", "nau",
              "das", "gyarah", "barah", "terah", "chaudah", "pandrah", "solah", "satrah", "atharah", "unnis", "bees",
              "pachees", "tees", "chalis", "pachas", "darjan", "dozen", "one", "two", "three", "four", "five", "six",
              "seven", "eight", "nine", "ten", "eleven", "twelve", "fifteen", "twenty", "thirty", "fifty", "hundred",
              "sau", "एक", "दो", "तीन", "चार", "पांच", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "बारह", "पंद्रह", "बीस",
              "दर्जन", "पच्चीस", "तीस", "पचास", "पाच", "सहा", "डझन",
              # Telugu, Tamil, Kannada, Malayalam, Bengali, Gujarati (speech recognisers sometimes spell numbers out)
              "ఒకటి", "రెండు", "మూడు", "నాలుగు", "ఐదు", "ఎనిమిది", "తొమ్మిది", "పది", "ఇరవై", "ముప్పై", "యాభై", "వంద", "డజను",
              "ஒன்று", "இரண்டு", "மூன்று", "நான்கு", "ஐந்து", "எட்டு", "ஒன்பது", "பத்து", "இருபது", "ஐம்பது", "நூறு", "டஜன்",
              "ಒಂದು", "ಎರಡು", "ಮೂರು", "ನಾಲ್ಕು", "ಐದು", "ಎಂಟು", "ಒಂಬತ್ತು", "ಹತ್ತು", "ಇಪ್ಪತ್ತು", "ಐವತ್ತು", "ನೂರು", "ಡಜನ್",
              "ഒന്ന്", "രണ്ട്", "മൂന്ന്", "നാല്", "അഞ്ച്", "പത്ത്", "ഇരുപത്", "അമ്പത്", "നൂറ്",
              "দুই", "তিন", "পাঁচ", "দশ", "বিশ", "পঞ্চাশ", "ডজন", "ત્રણ", "પાંચ", "દસ", "વીસ", "પચાસ", "ડઝન",
              # Assamese, Odia
              "দুটা", "তিনিটা", "চাৰিটা", "পাঁচটা", "দহটা", "বাৰটা", "কুৰিটা", "পঞ্চাছটা",
              "ଗୋଟେ", "ଦୁଇଟା", "ତିନିଟା", "ଚାରିଟା", "ପାଞ୍ଚଟା", "ଦଶଟା", "କୋଡ଼ିଏ", "ପଚାଶ"]
# More number words in the other scripts (6-9, 11-19, 25, 30-40...): a missing word made the agent re-ask the
# quantity. Hindi text can't contain these scripts, so Hindi calls read exactly as before.
_NUM_WORDS += [
    "ఒక్కటి", "ఆరు", "ఏడు", "పదకొండు", "పన్నెండు", "పదమూడు", "పద్నాలుగు", "పదిహేను", "పదహారు", "పదిహేడు",
    "పద్దెనిమిది", "పందొమ్మిది", "నలభై", "రెండొందలు",
    "ஒண்ணு", "ஒன்னு", "ரெண்டு", "மூணு", "நாலு", "அஞ்சு", "ஆறு", "ஏழு", "பதினொன்று", "பன்னிரண்டு", "பதிமூன்று",
    "பதினான்கு", "பதினைந்து", "பதினாறு", "பதினேழு", "பதினெட்டு", "பத்தொன்பது", "இருபத்", "முப்பது", "நாற்பது", "பத்து",
    "ಆರು", "ಏಳು", "ಹನ್ನೊಂದು", "ಹನ್ನೆರಡು", "ಹದಿಮೂರು", "ಹದಿನಾಲ್ಕು", "ಹದಿನೈದು", "ಹದಿನಾರು", "ಹದಿನೇಳು", "ಹದಿನೆಂಟು",
    "ಹತ್ತೊಂಬತ್ತು", "ಇಪ್ಪತ್ತ", "ಮೂವತ್ತು", "ನಲವತ್ತು",
    "രണ്ടു", "അഞ്ചു", "പത്തു", "ആറ്", "ഏഴ്", "എട്ട്", "ഒമ്പത്", "പതിനൊന്ന്", "പന്ത്രണ്ട്", "പതിമൂന്ന്", "പതിനാല്",
    "പതിനഞ്ച്", "പതിനാറ്", "ഇരുപത്", "മുപ്പത്", "നാല്പത്", "ഡസൻ",
    # short words that are also parts of other words ("છ" in "છે", Bengali "নয়" also means "not") only as whole words
    "একটা", " এক ", " চার ", "ছয়", " সাত ", " আট ", "এগারো", "বারো", "পনেরো", "কুড়ি", "পঁচিশ", "তিরিশ", "চল্লিশ",
    "একশো", "দুটা", "ছটা", "দহটা", "বাৰটা", "পোন্ধৰটা",
    " એક ", " બે ", " ચાર ", " છ ", " સાત ", " આઠ ", " નવ ", "અગિયાર", " બાર ", "પંદર", "પચ્ચીસ", "ત્રીસ", "ચાલીસ", " સો ",
    " ଏକ ", "ଦୁଇ", "ତିନି", "ଚାରି", "ପାଞ୍ଚ", " ଛଅ ", " ସାତ ", " ଆଠ ", " ନଅ ", " ଦଶ ", " ବାର ", "ପନ୍ଦର", "ଶହେ"]
# Words that are numbers only in ONE language (romanised Telugu/Tamil..., Marathi in Devanagari): checked only on
# a call in that language, so a Hindi call reads exactly as before.
_NUM_BY_LANG = {
    "Telugu": ["okati", "okkati", "rendu", "moodu", "mudu", "nalugu", "naalugu", "aidu", "aaru", "edu", "enimidi",
               "tommidi", "padi", "padakondu", "pannendu", "padihenu", "iravai", "muppai", "yabhai", "vanda"],
    "Tamil": ["onnu", "rendu", "moonu", "naalu", "anju", "aaru", "ezhu", "ettu", "ombodhu", "pathu", "pannendu",
              "padinanju", "irupathu", "muppathu", "aimbathu", "nooru"],
    "Kannada": ["ondu", "eradu", "mooru", "naalku", "aidu", "aaru", "elu", "entu", "ombattu", "hattu", "hanneradu",
                "hadinaidu", "ippattu", "aivattu", "nooru"],
    "Malayalam": ["onnu", "randu", "moonnu", "naalu", "anchu", "aaru", "ezhu", "ettu", "ombathu", "pathu",
                  "panthrandu", "pathinanchu", "irupathu", "ambathu", "nooru"],
    "Marathi": ["दोन", "दहा", "नऊ", "अकरा", "बारा", "तेरा", "चौदा", "पंधरा", "सोळा", "वीस", "पंचवीस", "चाळीस",
                "पन्नास", "शंभर", "don", "daha", "pandhra", "pannas"],
    "Gujarati": ["be", "chha", "nav", "das", "bar", "pandar", "vis", "pachis", "pachas"],
    "Bengali": ["ek", "dui", "tin", "char", "panch", "choy", "das", "dosh", "baro", "ponero", "kuri", "ponchash"],
    "Assamese": ["এটা", "ebar", "duta", "tinita", "doh"],  # "এটা" is "this" in Bengali
    "Odia": ["gote", "dui", "tini", "chari", "pancha", "dasa", "bara", "pandara", "kodie"],
}
_SAME = ["same", "pichhli baar jitna", "pichli baar jitna", "last time jitna", "wahi", "vahi", "utna hi", "utne hi",
         "jitna pichhli", "पिछली बार जितना", "उतना ही", "वही", "as last time", "same as"]

_SAME += ["గతసారి లాగే", "అదే", "అన్నే", "போன தடவை மாதிரி", "அதே", "அவ்வளவே", "ಹಿಂದಿನ ಸಲದಂತೆ", "ಅಷ್ಟೇ", "ಅದೇ",
          "കഴിഞ്ഞ തവണത്തെ പോലെ", "അതേ", "അത്രയും", "मागच्या वेळेसारखं", "तेवढेच", "તેટલું જ", "છેલ્લી વખત જેટલું",
          "আগের বারের মতো", "আগেরবারের মতো", "ওই একই", "আগৰ দৰে", "ସେତିକି", "ଆଗଥର ପରି"]

_CATALOGUE_PACKS = {"500 ml", "200 ml", "1 litre", "5 litre", "500 g", "1 kg", "40 g", "100 ml", "50 ml",
                    "250 g", "150 ml", "100 g", "340 g"}
_PACK_RE = r"\d+(?:\.\d+)?\s*(?:ml|g|gm|gram|kg|l|ltr|litre|liter|लीटर)\b"


_CONTAINERS = ["box", "boxes", "dabba", "dabbe", "dibba", "dibbe", "carton", "cartons", "peti", "petti", "crate", "bundle", "डब्बा", "डब्बे", "डिब्बा", "डिब्बे", "पेटी", "बॉक्स", "कार्टन", "पेटी", "खोका",
               "பெட்டி", "బాక్స్", "పెట్టె", "ಬಾಕ್ಸ್", "ಪೆಟ್ಟಿಗೆ", "പെട്ടി", "ബോക്സ്", "বাক্স", "বক্স", "પેટી", "બોક્સ", "ବାକ୍ସ"]
_PIECES = ["piece", "pieces", "pcs", "pc", "unit", "units", "packet", "packets", "pack", "packs", "bottle", "bottles",
           "पीस", "नग", "पैकेट", "बोतल", "பீஸ்", "పీస్", "ಪೀಸ್", "പീസ്", "পিস", "পিচ", "પીસ", "ପିସ"]


def container_without_pieces(text: str) -> bool:
    """'10 box' / '2 peti' with no piece count: the data has no box-to-piece conversion, so it can't be guessed."""
    t = normalise(text)
    boxed = _has(t, _CONTAINERS) or re.search(r"\d+\s*cases?\b", t)  # "is case mein" is just "in that case"
    return bool(boxed) and not _has(t, _PIECES)


def asks_same_as_last(text: str) -> bool:
    return _has(normalise(text), _SAME)


def mentions_quantity(text: str, language: str = "") -> bool:
    """Retailer stated an explicit number (digits or number words) or 'same as last time'.
    Pack sizes ('500 ml') are not quantities."""
    text = normalise(text)
    if _has(text, _NUM_BY_LANG.get(language, [])):
        return True
    # strip only real catalogue pack sizes ("500 ml"); "10 litre" of Saffola Gold is a quantity
    for n, u in re.findall(r"(\d+(?:\.\d+)?)\s*(ml|g|gm|gram|kg|l|ltr|litre|liter|लीटर)\b", text):
        norm = {"gm": "g", "gram": "g", "ltr": "litre", "l": "litre", "liter": "litre", "लीटर": "litre"}.get(u, u)
        if f"{n} {norm}" in _CATALOGUE_PACKS:
            text = re.sub(rf"\b{re.escape(n)}\s*{re.escape(u)}\b", " ", text)
    if re.search(r"\d", text):
        return True
    return _has(text, _NUM_WORDS) or _has(text, _SAME)


# ---- product ambiguity -------------------------------------------------------------------------
_BRANDS = {"parachute": "Parachute", "पैराशूट": "Parachute", "saffola": "Saffola", "सफोला": "Saffola",
           "livon": "Livon", "लिवॉन": "Livon", "set wet": "Set Wet", "setwet": "Set Wet", "nihar": "Nihar",
           "निहार": "Nihar"}
_STOP = {"oil", "coconut", "the", "and", "pack", "piece", "pieces", "bottle"}


def _pack_tokens(text: str) -> List[str]:
    out = []
    for n, u in re.findall(r"(\d+(?:\.\d+)?)\s*(ml|g|gm|gram|kg|l|ltr|litre|liter|लीटर)\b", text.lower()):
        u = {"gm": "g", "gram": "g", "ltr": "litre", "l": "litre", "liter": "litre", "लीटर": "litre"}.get(u, u)
        out.append(f"{n} {u}")
    return out


# Speech recognition in Indian languages writes English product words in the local script
# ("सफोला गोल्ड 1 लीटर"). Map them to the catalogue's English words before matching.
_NATIVE = {
    # Devanagari (Hindi / Marathi)
    "पैराशूट": "parachute", "पेराशूट": "parachute", "सफोला": "saffola", "सफ़ोला": "saffola", "लिवॉन": "livon",
    "लिवोन": "livon", "लिवान": "livon", "निहार": "nihar", "सेट वेट": "set wet", "सेटवेट": "set wet",
    "गोल्ड": "gold", "एक्टिव": "active", "ऐक्टिव": "active", "ओट्स": "oats", "मसाला": "masala",
    "जैस्मिन": "jasmine", "जैसमिन": "jasmine", "जैस्मीन": "jasmine", "जैसमीन": "jasmine", "चमेली": "jasmine",
    "एलोवेरा": "aloe vera", "एलो वेरा": "aloe vera", "एडवांस्ड": "advansed", "एडवांस": "advansed",
    "सीरम": "serum", "जेल": "gel", "डियो": "deodorant", "डिओडरेंट": "deodorant", "डियोडरेंट": "deodorant",
    "हेयर": "hair", "क्रीम": "cream", "हनी": "honey", "शहद": "honey", "पीनट": "peanut", "बटर": "butter",
    "नेचुरल्स": "naturals", "कोकोनट": "coconut", "नारियल": "coconut", "तेल": "oil",
    "लीटर": "litre", "लिटर": "litre", "एमएल": "ml", "मिली": "ml", "ग्राम": "g", "किलो": "kg",
    # Telugu
    "పారాచూట్": "parachute", "పారాషూట్": "parachute", "సఫోలా": "saffola", "లివాన్": "livon", "లివోన్": "livon",
    "నిహార్": "nihar", "సెట్ వెట్": "set wet", "గోల్డ్": "gold", "యాక్టివ్": "active", "ఓట్స్": "oats",
    "సీరం": "serum", "జెల్": "gel", "హనీ": "honey", "జాస్మిన్": "jasmine", "లీటర్": "litre", "కిలో": "kg",
    # Tamil
    "பாராசூட்": "parachute", "பாராசூட": "parachute", "சஃபோலா": "saffola", "சபோலா": "saffola", "லிவான்": "livon",
    "நிஹார்": "nihar", "நிகார்": "nihar", "கோல்டு": "gold", "கோல்ட்": "gold", "ஆக்டிவ்": "active", "ஓட்ஸ்": "oats",
    "சீரம்": "serum", "ஜெல்": "gel", "லிட்டர்": "litre", "கிலோ": "kg",
    # Kannada
    "ಪ್ಯಾರಾಚೂಟ್": "parachute", "ಪ್ಯಾರಾಶೂಟ್": "parachute", "ಸಫೋಲಾ": "saffola", "ಲಿವಾನ್": "livon", "ನಿಹಾರ್": "nihar",
    "ಗೋಲ್ಡ್": "gold", "ಆಕ್ಟಿವ್": "active", "ಓಟ್ಸ್": "oats", "ಸೀರಮ್": "serum", "ಜೆಲ್": "gel", "ಲೀಟರ್": "litre",
    "ಕೆಜಿ": "kg",
    # Bengali / Assamese (same alphabet; Assamese adds ৰ ৱ)
    "প্যারাসুট": "parachute", "প্যারাশুট": "parachute", "পেৰাচুট": "parachute", "পেৰাছুট": "parachute",
    "সাফোলা": "saffola", "স্যাফোলা": "saffola", "চাফোলা": "saffola", "ছাফোলা": "saffola", "লিভন": "livon",
    "নিহার": "nihar", "নিহাৰ": "nihar", "সেট ওয়েট": "set wet", "ছেট ৱেট": "set wet", "গোল্ড": "gold",
    "ওটস": "oats", "সিরাম": "serum", "ছিৰাম": "serum", "লিটার": "litre", "লিটাৰ": "litre", "কেজি": "kg",
    # Odia
    "ପାରାସୁଟ": "parachute", "ପାରାଚୁଟ": "parachute", "ସଫୋଲା": "saffola", "ଲିଭନ": "livon", "ନିହାର": "nihar",
    "ସେଟ ୱେଟ": "set wet", "ଗୋଲ୍ଡ": "gold", "ଓଟସ": "oats", "ଲିଟର": "litre", "କେଜି": "kg",
}
_NATIVE.update({
    # Marathi / Gujarati spellings with the "ॅ" vowel (पॅराशूट), which Hindi speech recognition doesn't produce
    "पॅराशूट": "parachute", "पॅराशुट": "parachute", "पॅरॅशूट": "parachute", "सॅफोला": "saffola", "लिव्हॉन": "livon",
    "लिव्होन": "livon", "सेटवेट": "set wet", "ऍक्टिव्ह": "active", "ॲक्टिव्ह": "active", "ओट्स": "oats",
    "પૅરાશૂટ": "parachute", "સૅફોલા": "saffola",
    # Malayalam
    "പാരച്യൂട്ട്": "parachute", "പാരച്യൂട്": "parachute", "പാരാച്യൂട്ട്": "parachute", "പാരഷൂട്ട്": "parachute",
    "സഫോള": "saffola", "സഫോല": "saffola", "ലിവോൺ": "livon", "നിഹാർ": "nihar", "സെറ്റ് വെറ്റ്": "set wet",
    "ഗോൾഡ്": "gold", "ആക്ടീവ്": "active", "ആക്ടിവ്": "active", "ഓട്സ്": "oats", "സീറം": "serum", "ജെൽ": "gel",
    "ലിറ്റർ": "litre", "കിലോ": "kg", "വെളിച്ചെണ്ണ": "coconut oil",
    # Gujarati
    "પેરાશૂટ": "parachute", "પેરાશુટ": "parachute", "પેરાસુટ": "parachute", "સફોલા": "saffola", "લિવોન": "livon",
    "નિહાર": "nihar", "સેટ વેટ": "set wet", "ગોલ્ડ": "gold", "એક્ટિવ": "active", "ઓટ્સ": "oats", "સીરમ": "serum",
    "જેલ": "gel", "લિટર": "litre", "કિલો": "kg", "નાળિયેર": "coconut",
    # more spellings speech recognisers produce (Telugu, Tamil, Kannada, Bengali, Odia)
    "పారాచ్యూట్": "parachute", "సెట్వెట్": "set wet", "ఆయిల్": "oil", "కొబ్బరి నూనె": "coconut oil", "కొబ్బరి": "coconut",
    "డియో": "deodorant", "హెయిర్": "hair", "ఎంఎల్": "ml", "మిల్లీ": "ml", "గ్రాములు": "g",
    "பாராசூட்டு": "parachute", "செட் வெட்": "set wet", "தேங்காய் எண்ணெய்": "coconut oil", "மில்லி": "ml",
    "ಸೆಟ್ ವೆಟ್": "set wet", "ತೆಂಗಿನ ಎಣ್ಣೆ": "coconut oil", "ಎಂಎಲ್": "ml", "ಮಿಲಿ": "ml", "ಗ್ರಾಂ": "g",
    "নারকেল তেল": "coconut oil", "মিলি": "ml", "গ্রাম": "g", "ଓଟ୍ସ": "oats", "ସେଟୱେଟ": "set wet",
})
_NATIVE_RE = re.compile("|".join(sorted(map(re.escape, _NATIVE), key=len, reverse=True)))


def normalise(text: str) -> str:
    """Lower-case, with local-script spellings of catalogue words replaced by their English form."""
    return _NATIVE_RE.sub(lambda m: f" {_NATIVE[m.group(0)]} ", (text or "").lower())


def named_products(said: str, products: Dict[str, Product]) -> set:
    """Every product the retailer named, even several in one breath ("Parachute 500 ml 10 aur Saffola Gold 5"):
    the sentence is cut at each brand name and each piece is matched on its own."""
    t = normalise(said)
    starts = sorted({m.start() for k in _BRANDS for m in re.finditer(re.escape(k), t)})
    pieces = [t[a:b] for a, b in zip(starts, starts[1:] + [len(t)])] or [t]
    return {sku for piece in pieces + [t] for sku in matching_skus(piece, products)}


def matching_skus(said: str, products: Dict[str, Product]) -> List[str]:
    """SKUs consistent with the retailer's words. Empty if no brand was named (can't judge)."""
    t = normalise(said)
    brands = {b for k, b in _BRANDS.items() if k in t}
    if not brands:
        return []
    cands = [p for p in products.values() if p.brand in brands]
    packs = _pack_tokens(t)
    if packs:
        cands = [p for p in cands if p.pack_size.lower() in packs] or cands
    # variant words that distinguish products of the same brand (gold, active, jasmine, aloe, oats, serum ...)
    variant_words = {w for p in cands for w in re.findall(r"[a-z]+", p.name.lower())
                     if w not in _STOP and w not in p.brand.lower()}
    said_variants = {w for w in variant_words if w in t}
    if said_variants:
        score = {p.sku_id: len(said_variants & set(re.findall(r"[a-z]+", p.name.lower()))) for p in cands}
        best = max(score.values())
        cands = [p for p in cands if best and score[p.sku_id] == best] or cands
    elif "coconut" in t or "नारियल" in t:
        cands = [p for p in cands if "Coconut" in p.name] or cands
    return [p.sku_id for p in cands]


def ambiguous_for(said: str, sku_id: str, products: Dict[str, Product]) -> List[str]:
    """If the retailer's words for this SKU match several SKUs, return them (else [])."""
    segments = re.split(r",|\baur\b|\band\b|और|\bphir\b|;|మరియు|ఇంకా|மற்றும்|அப்புறம்|ಮತ್ತು|പിന്നെ|आणि|"
                        r"અને|এবং|আৰু|ଏବଂ|ଆଉ", said or "", flags=re.I)
    hits = [m for m in (matching_skus(seg, products) for seg in segments) if sku_id in m]
    if not hits or any(len(m) == 1 for m in hits):
        return []
    return min(hits, key=len)


# Wording that means the retailer is complaining about a PAST order, not placing a new one.
_COMPLAINT = ["galat", "wrong", "complaint", "shikayat", "ki jagah", "instead of", "sirf", "only got", "kam aaye",
              "kam aaya", "kam bheje", "nahi aaya", "nahi aaye", "nahi pahuncha", "toota", "tuta", "damaged", "broken",
              "kharab", "expired", "short", "missing", "गलत", "शिकायत", "की जगह", "सिर्फ", "कम आए", "नहीं आया", "टूटा",
              "खराब", "తప్పు", "ఫిర్యాదు", "தவறு", "புகார்"]
_PAST = ["pichhli baar", "pichli baar", "last time", "last order", "pichhla order", "पिछली बार", "पिछले ऑर्डर",
         "గతసారి", "போன முறை", "bheje the", "bheja tha", "aaye the", "aaya tha", "sent", "delivered", "भेजे थे", "आए थे"]


def sounds_like_complaint(text: str) -> bool:
    """A complaint about a previous delivery: complaint wording AND a reference to the past."""
    return _has(text, _COMPLAINT) and _has(text, _PAST)


_BUSY = ["busy", "बिज़ी", "बिजी", "vyast", "व्यस्त"]
_LATER = ["baad me", "baad mein", "बाद में", "later", "call back", "callback", "shaam", "शाम",
          "subah", "सुबह", "dopahar", "दोपहर", "raat", "रात", "kal", "कल", "tomorrow", "evening", "morning", "baje",
          "बजे", "o'clock", "ghante", "घंटे", "minute baad", "मिनट बाद"]
_CALL = ["call", "कॉल", "फोन", "फ़ोन", "phone", "baat karna", "बात करना"]
_NEVER = ["mat karna", "mat karo", "मत करना", "मत करो", "don't call", "dont call", "never", "kabhi nahi", "कभी नहीं"]

# The same helpers for the other languages (they back up the model; the Hindi words above are unchanged).
_BUSY += ["బిజీ", "பிஸி", "ಬ್ಯುಸಿ", "ബിസി", "बिझी", "બિઝી", "ব্যস্ত", "বিজি", "ବ୍ୟସ୍ତ", "ବିଜି"]
_LATER += ["తర్వాత", "తరువాత", "సాయంత్రం", "రేపు", "గంటలకు", "அப்புறம்", "பிறகு", "சாயங்காலம்", "மாலை", "நாளை",
           "மணிக்கு", "ಆಮೇಲೆ", "ನಂತರ", "ಸಂಜೆ", "ನಾಳೆ", "ಗಂಟೆಗೆ", "പിന്നെ", "പിന്നീട്", "വൈകുന്നേരം", "നാളെ",
           "മണിക്ക്", "नंतर", "संध्याकाळी", "उद्या", "वाजता", "પછી", "સાંજે", "કાલે", "વાગ્યે", "পরে", "সন্ধ্যা",
           "বিকেল", "কাল", "টায়", "পিছত", "কাইলৈ", "ପରେ", "ସନ୍ଧ୍ୟା", "କାଲି", "ଟାରେ"]
_CALL += ["కాల్", "ఫోన్", "கால்", "போன்", "ಕಾಲ್", "ಫೋನ್", "കോൾ", "ഫോൺ", "કૉલ", "કોલ", "ફોન", "কল", "ফোন",
          "କଲ", "ଫୋନ"]
_NEVER += ["చేయకండి", "చేయొద్దు", "பண்ணாதீங்க", "பண்ணாதீர்கள்", "ಮಾಡಬೇಡಿ", "ചെയ്യരുത്", "വിളിക്കരുത്", "करू नका",
           "કરશો નહીં", "કરતા નહીં", "করবেন না", "নকৰিব", "କରନ୍ତୁ ନାହିଁ"]
_COMPLAINT += ["పాడైన", "విరిగిన", "తక్కువ వచ్చాయి", "சேதம்", "உடைந்த", "குறைவாக", "ತಪ್ಪು", "ದೂರು", "ಹಾಳಾದ",
               "തെറ്റ്", "പരാതി", "കേടായ", "चुकीचे", "तक्रार", "ખોટું", "ફરિયાદ", "ভুল", "অভিযোগ", "ভাঙা", "ଭୁଲ",
               "ଅଭିଯୋଗ"]
_PAST += ["పోయినసారి", "క్రితం సారి", "పంపారు", "வந்தது", "அனுப்பின", "ಹಿಂದಿನ ಸಲ", "ಕಳೆದ ಸಲ", "കഴിഞ്ഞ തവണ",
          "മുമ്പ്", "मागच्या वेळी", "છેલ્લી વખતે", "ગયા વખતે", "আগের বার", "গতবার", "আগৰ বাৰ", "ଗତ ଥର"]

def asks_callback(text: str) -> bool:
    """'Abhi busy hoon, shaam 6 baje call karna': a call-back request (not 'don't call me again')."""
    if not text or _has(text, _NEVER):
        return False
    # "busy hoon, jaldi bolo" is not a call-back request: it needs a "later"/time word too.
    return _has(text, _LATER) and (_has(text, _CALL) or _has(text, _BUSY))


def callback_time(text: str, now) -> str:
    """The time asked for, as 'YYYY-MM-DD HH:MM', or '' if none was said. Conservative: unclear means ''."""
    import datetime as dt
    t = (text or "").translate(str.maketrans("०१२३४५६७८९", "0123456789")).lower()
    m = re.search(r"(\d{1,3})\s*(?:minute|minutes|min|मिनट)", t)
    if m:
        return (now + dt.timedelta(minutes=int(m.group(1)))).strftime("%Y-%m-%d %H:%M")
    m = re.search(r"(\d{1,2}|ek|एक)\s*(?:ghante|ghanta|घंटे|घंटा|hour|hours)", t)
    if m:
        h = 1 if m.group(1) in ("ek", "एक") else int(m.group(1))
        return (now + dt.timedelta(hours=h)).strftime("%Y-%m-%d %H:%M")
    m = re.search(r"(\d{1,2})(?:[:.](\d{2}))?\s*(?:baje|बजे|o'?clock|pm|am)", t)
    if not m:
        return ""
    h, mins = int(m.group(1)), int(m.group(2) or 0)
    if h > 23 or mins > 59:
        return ""
    if h < 12 and (_has(t, ["shaam", "शाम", "evening", "raat", "रात", "pm"]) or
                   (h < 7 and _has(t, ["dopahar", "दोपहर", "afternoon"]))):
        h += 12
    day = now + dt.timedelta(days=1) if _has(t, ["kal", "कल", "tomorrow"]) else now
    return day.replace(hour=h, minute=mins).strftime("%Y-%m-%d %H:%M")

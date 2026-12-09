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
        "ho", "हो", "हो जाओ", "હા", "બરાબર", "hyan", "হ্যাঁ", "ঠিক", "হয়", "বাৰু", "ହଁ", "ହଉ", "ଠିକ୍"]
_NO = ["nahi", "nahin", "nai", "na ", "mat ", "no", "not", "don't", "dont", "wait", "ruko", "ruk ", "galat", "wrong",
       "change", "badal", "नहीं", "नही", "मत", "रुको", "गलत", "बदल", "illa", "இல்லை", "ledu", "లేదు", "illa", "ಇಲ್ಲ",
       "venda", "വേണ്ട", "nako", "नको", "ના", "না", "নহয়", "নালাগে", "ନା", "ନାହିଁ", "ଦରକାର ନାହିଁ"]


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
    if not text or not _has(text, _YES):
        return False
    if not _has(text, _NO):
        return True
    t = text.lower().strip()
    if any(t.startswith(w) for w in ("haan", "han", "yes", "ok", "theek", "ji haan", "हाँ", "हां", "confirm")):
        # "Haan, aur kuch nahi" is a yes ("nothing else"); "haan, par abhi mat karo" is not ("but don't, yet")
        later = " ".join(re.split(r"[,.;!?।|]+", t)[1:])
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
              "এটা", "দুটা", "তিনিটা", "চাৰিটা", "পাঁচটা", "দহটা", "বাৰটা", "কুৰিটা", "পঞ্চাছটা",
              "ଗୋଟେ", "ଦୁଇଟା", "ତିନିଟା", "ଚାରିଟା", "ପାଞ୍ଚଟା", "ଦଶଟା", "କୋଡ଼ିଏ", "ପଚାଶ"]
_SAME = ["same", "pichhli baar jitna", "pichli baar jitna", "last time jitna", "wahi", "vahi", "utna hi", "utne hi",
         "jitna pichhli", "पिछली बार जितना", "उतना ही", "वही", "as last time", "same as"]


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


def mentions_quantity(text: str) -> bool:
    """Retailer stated an explicit number (digits or number words) or 'same as last time'.
    Pack sizes ('500 ml') are not quantities."""
    text = normalise(text)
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
    segments = re.split(r",|\baur\b|\band\b|और|\bphir\b|;", said or "", flags=re.I)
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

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
        "ho", "हो", "हो जाओ", "હા", "બરાબર", "hyan", "হ্যাঁ", "ঠিক"]
_NO = ["nahi", "nahin", "nai", "na ", "mat ", "no", "not", "don't", "dont", "wait", "ruko", "ruk ", "galat", "wrong",
       "change", "badal", "नहीं", "नही", "मत", "रुको", "गलत", "बदल", "illa", "இல்லை", "ledu", "లేదు", "illa", "ಇಲ್ಲ",
       "venda", "വേണ്ട", "nako", "नको", "ના", "না"]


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
    return any(t.startswith(w) for w in ("haan", "han", "yes", "ok", "theek", "ji haan", "हाँ", "हां", "confirm"))


_NUM_WORDS = ["ek", "do", "teen", "char", "chaar", "paanch", "panch", "chhe", "chhah", "che", "saat", "aath", "nau",
              "das", "gyarah", "barah", "terah", "chaudah", "pandrah", "solah", "satrah", "atharah", "unnis", "bees",
              "pachees", "tees", "chalis", "pachas", "darjan", "dozen", "one", "two", "three", "four", "five", "six",
              "seven", "eight", "nine", "ten", "eleven", "twelve", "fifteen", "twenty", "thirty", "fifty", "hundred",
              "sau", "एक", "दो", "तीन", "चार", "पांच", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "बारह", "पंद्रह", "बीस",
              "दर्जन", "पच्चीस", "तीस", "पचास"]
_SAME = ["same", "pichhli baar jitna", "pichli baar jitna", "last time jitna", "wahi", "vahi", "utna hi", "utne hi",
         "jitna pichhli", "पिछली बार जितना", "उतना ही", "वही", "as last time", "same as"]


_CATALOGUE_PACKS = {"500 ml", "200 ml", "1 litre", "5 litre", "500 g", "1 kg", "40 g", "100 ml", "50 ml",
                    "250 g", "150 ml", "100 g", "340 g"}
_PACK_RE = r"\d+(?:\.\d+)?\s*(?:ml|g|gm|gram|kg|l|ltr|litre|liter|लीटर)\b"


def mentions_quantity(text: str) -> bool:
    """Retailer stated an explicit number (digits or number words) or 'same as last time'.
    Pack sizes ('500 ml') are not quantities."""
    text = (text or "").lower()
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


def matching_skus(said: str, products: Dict[str, Product]) -> List[str]:
    """SKUs consistent with the retailer's words. Empty if no brand was named (can't judge)."""
    t = (said or "").lower()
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
        cands = [p for p in cands if said_variants & set(re.findall(r"[a-z]+", p.name.lower()))] or cands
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

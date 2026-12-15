import hashlib
import re
import unicodedata
from typing import Optional, Tuple
from app.models.claim import ClaimLanguage

# Common Nigerian Pidgin markers & electoral vernacular
PIDGIN_KEYWORDS = {
    "dem", "dey", "wetin", "abi", "shebi", "sef", "wahala", "sha",
    "bvas don", "inec don", "result don", "na lie", "na so", "una",
    "make una", "no be", "comot", "pikin", "kuku", "scatter",
    "vote don", "ballot don", "thug don", "collect money", "go house",
}

HAUSA_KEYWORDS = {
    "zabe", "zaben", "hukumar", "kuri'a", "kuria", "kuri'u", "shugaban",
    "jami'an", "jamian", "akwati", "akwatin", "mutane", "rufe", "karfe",
    "layi", "sakamakon", "nasara", "rumfa", "rumfar", "dan takara",
    "dan takarar", "kidaya", "kidayar", "tsaro", "sayan kuri'a", "sace",
    "kwace", "jinkirta", "intanet", "rajista", "kede", "bayyana",
    "na'ura", "na'urar", "samun", "ofishin", "unguwa", "wannan", "amma",
}

YORUBA_KEYWORDS = {
    "idibo", "egbe", "awon", "oludije", "abo", "ilu", "apoti",
    "kede", "olubori", "kika", "ibo", "gege", "pari",
    "ibudo", "baje", "fasele", "intaneti", "aafo", "eto",
    "oloselu", "alatako", "ibo fun owo", "omo ogun", "olodibo",
    "daru", "ji apoti", "dibo", "agbegbe", "gbogbo", "sise",
    "daradara", "ero", "ohun", "kaadi",
}

IGBO_KEYWORDS = {
    "ntuli", "ntuli aka", "vootu", "igbe", "nchikota", "ihe nsonaazu",
    "ochichi", "ndi", "ulo", "akwukwo", "kwusiri", "meriri", "eboro",
    "napuru", "obodo", "kwuputa", "agucha", "chere", "intaneti",
    "adighikwa", "aru oru", "mmadu", "ndi agha", "egwu",
    "omempako", "mpaghara", "nwere", "iweta", "agaghi", "ofis",
    "usoro", "azu",
}

# Standard electoral expansions for Nigerian context
ABBREVIATIONS = {
    r"\bPU\b": "Polling Unit",
    r"\bBVAS\b": "Bimodal Voter Accreditation System",
    r"\bIREV\b": "INEC Result Viewing Portal",
    r"\bIReV\b": "INEC Result Viewing Portal",
    r"\bLGA\b": "Local Government Area",
    r"\bREC\b": "Resident Electoral Commissioner",
    r"\bPVC\b": "Permanent Voter Card",
}

# Dotted/dashed acronym evasion patterns (e.g. "B.V.A.S", "I-Re-V", "P.V.C")
OBFUSCATED_ACRONYMS = {
    r"\bb[\W_]*v[\W_]*a[\W_]*s\b": "BVAS",
    r"\bi[\W_]*r[\W_]*e[\W_]*v\b": "IReV",
    r"\bp[\W_]*v[\W_]*c\b": "PVC",
    r"\bi[\W_]*n[\W_]*e[\W_]*c\b": "INEC",
}

_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\u00ad]")

# Cyrillic & Greek confusable homoglyphs mapped to ASCII Latin equivalents
_CONFUSABLE_MAP = str.maketrans({
    "\u0430": "a", "\u0410": "A",  # Cyrillic а / А
    "\u0432": "b", "\u0412": "B",  # Cyrillic в / В
    "\u0435": "e", "\u0415": "E",  # Cyrillic е / Е
    "\u0451": "e", "\u0401": "E",  # Cyrillic ё / Ё
    "\u0456": "i", "\u0406": "I",  # Cyrillic і / І
    "\u0457": "i", "\u0407": "I",  # Cyrillic ї / Ї
    "\u0458": "j", "\u0408": "J",  # Cyrillic ј / Ј
    "\u043a": "k", "\u041a": "K",  # Cyrillic к / К
    "\u043c": "m", "\u041c": "M",  # Cyrillic м / М
    "\u043d": "h", "\u041d": "H",  # Cyrillic н / Н
    "\u043e": "o", "\u041e": "O",  # Cyrillic о / О
    "\u0440": "p", "\u0420": "P",  # Cyrillic р / Р
    "\u0441": "c", "\u0421": "C",  # Cyrillic с / С
    "\u0442": "t", "\u0422": "T",  # Cyrillic т / Т
    "\u0443": "y", "\u0423": "Y",  # Cyrillic у / У
    "\u0445": "x", "\u0425": "X",  # Cyrillic х / Х
    "\u0455": "s", "\u0405": "S",  # Cyrillic ѕ / Ѕ
    "\u03b1": "a", "\u0391": "A",  # Greek α / Α
    "\u03b5": "e", "\u0395": "E",  # Greek ε / Ε
    "\u03bf": "o", "\u039f": "O",  # Greek ο / Ο
    "\u03c1": "p", "\u03a1": "P",  # Greek ρ / Ρ
    "\u03b9": "i", "\u0399": "I",  # Greek ι / Ι
    "\u03ba": "k", "\u039a": "K",  # Greek κ / Κ
    "\u03c7": "x", "\u03a7": "X",  # Greek χ / Χ
    "\u03c4": "t", "\u03a4": "T",  # Greek τ / Τ
})

_URL_RE = re.compile(r"https?://\S+|www\.\S+", flags=re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_HANDLE_RE = re.compile(r"@[A-Za-z0-9_]+")
_NG_PHONE_RE = re.compile(r"(?<!\w)(?:\+?234(?:[\s-]*0)?|0)[\s-]?[789][01]\d(?:[\s-]?\d){7}\b")
_INTL_PHONE_RE = re.compile(r"(?<!\w)\+\d{1,3}[\s-]?(?:\(?\d{1,4}\)?[\s-]?){2,4}\d{2,5}\b")
_NIN_ID_RE = re.compile(r"\b\d{11}\b")


def _strip_diacritics(text: str) -> str:
    """Strips Unicode combining marks and normalizes homoglyph/NFKC forms cleanly."""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _deobfuscate_text(text: str) -> str:
    """Removes zero-width characters, normalizes NFKC + Cyrillic/Greek homoglyphs, and unwraps punctuated acronyms."""
    cleaned = _ZERO_WIDTH_RE.sub("", text)
    cleaned = unicodedata.normalize("NFKC", cleaned)
    cleaned = cleaned.translate(_CONFUSABLE_MAP)
    for pat, canonical in OBFUSCATED_ACRONYMS.items():
        cleaned = re.sub(pat, canonical, cleaned, flags=re.IGNORECASE)
    return cleaned


def pseudonymize_author(author_id: Optional[str]) -> Optional[str]:
    """
    NDPA 2023 compliance: if a user or feed supplies an email, phone, handle, or
    numeric ID as author_anonymized_id, hash it into a non-reversible pseudonymous tag.
    """
    if not author_id:
        return None
    cleaned = _ZERO_WIDTH_RE.sub("", author_id).strip()
    if not cleaned:
        return None
    digits_only = re.sub(r"[^\d]", "", cleaned)
    if "@" in cleaned or cleaned.startswith("@") or len(digits_only) >= 7:
        digest = hashlib.blake2b(cleaned.encode("utf-8"), digest_size=6).hexdigest()
        return f"anon_{digest}"
    return cleaned[:64]


def scrub_pii(text: str) -> str:
    """
    NDPA 2023 pre-storage scrubber: strips zero-width evasion characters first,
    then redacts URLs, emails, @handles, Nigerian/international phone numbers,
    and 11-digit NINs/IDs before database persistence.
    """
    if not text:
        return ""

    cleaned = _ZERO_WIDTH_RE.sub("", text)
    cleaned = _URL_RE.sub("[URL_REDACTED]", cleaned)
    cleaned = _EMAIL_RE.sub("[EMAIL_REDACTED]", cleaned)
    cleaned = _HANDLE_RE.sub("@user_anonymized", cleaned)
    cleaned = _NG_PHONE_RE.sub("[PHONE_REDACTED]", cleaned)
    cleaned = _INTL_PHONE_RE.sub(
        lambda m: "[PHONE_REDACTED]" if sum(ch.isdigit() for ch in m.group(0)) >= 8 else m.group(0),
        cleaned,
    )
    cleaned = _NIN_ID_RE.sub("[ID_REDACTED]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "[REDACTED]"


def clean_and_normalize_text(text: str) -> str:
    """Sanitizes text, redacts PII (NDPA 2023), de-obfuscates and standardizes electoral acronyms."""
    if not text:
        return ""

    cleaned = scrub_pii(text)

    # Normalize obfuscated tokens before acronym expansion
    cleaned = _deobfuscate_text(cleaned)

    # Normalize acronyms
    for pattern, replacement in ABBREVIATIONS.items():
        cleaned = re.sub(pattern, replacement, cleaned, flags=re.IGNORECASE)

    # Normalize whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _count_lexicon_hits(text_lower: str, words: set, lexicon: set) -> int:
    hits = 0
    for term in lexicon:
        if " " in term:
            # Use word-boundary match so e.g. Hausa "ina so" doesn't match Pidgin "na so"
            if re.search(rf"\b{re.escape(term)}\b", text_lower):
                hits += 2
        elif term in words:
            hits += 1
    return hits


def detect_language(text: str) -> ClaimLanguage:
    """Diacritic-aware language detector specialized for Nigerian regional context."""
    text_lower = _strip_diacritics(_deobfuscate_text(text).lower())
    words = set(re.findall(r"\b[\w']+\b", text_lower))

    pidgin_hits = _count_lexicon_hits(text_lower, words, PIDGIN_KEYWORDS)
    if pidgin_hits >= 2 or ("don" in words and ("dem" in words or "una" in words)):
        return ClaimLanguage.PIDGIN

    scores = {
        ClaimLanguage.HAUSA: _count_lexicon_hits(text_lower, words, HAUSA_KEYWORDS),
        ClaimLanguage.YORUBA: _count_lexicon_hits(text_lower, words, YORUBA_KEYWORDS),
        ClaimLanguage.IGBO: _count_lexicon_hits(text_lower, words, IGBO_KEYWORDS),
    }
    best_lang, best_score = max(scores.items(), key=lambda kv: kv[1])
    if best_score >= 2:
        return best_lang

    return ClaimLanguage.ENGLISH


def process_claim_text(raw_text: str) -> Tuple[str, ClaimLanguage]:
    """Processes incoming raw text and returns normalized text + detected language."""
    cleaned = clean_and_normalize_text(raw_text)
    lang = detect_language(raw_text)
    return cleaned, lang


def compute_claim_risk_score(raw_text: str, cleaned_text: str) -> float:
    """
    Computes an electoral misinformation risk score (0.0 to 1.0) across
    English, Nigerian Pidgin, Hausa, Yoruba, and Igbo electoral threat patterns.
    """
    combined = _strip_diacritics(_deobfuscate_text(f"{raw_text} {cleaned_text}").lower())

    critical_patterns = [
        # English & Pidgin
        r"\bbvas\b.{0,25}\b(spoil|fail|bypass|hack|not working|rig|baje|adighikwa|lalace)\b",
        r"\b(cancel|cancelled|canceled|postpone|postponed|moved to next week|suspend|suspended|shifted)\b.{0,35}\b(election|voting|poll|polls|collation|app|ballot|voter register)\b",
        r"\b(election|voting|poll|polls|collation|ballot|voting app|voter register)\b.{0,35}\b(moved to next week|postponed?|cancelled?|canceled|suspended?|shifted)\b",
        r"\b(fake|doctored|leaked)\b.{0,20}\b(result|ec8a|irev)\b",
        r"\b(declare|declared|won)\b.{0,25}\b(winner|presiden|governor)\b",
        r"\b(thug|snatch|scatter|violence|shoot)\b.{0,25}\b(ballot|polling|box|pu)\b",
        r"\b(whole process|entire election|election|voting|poll|bvas|irev)\b.{0,25}\b(rigged|compromised|manipulated)\b",
        r"\b(cash reward)\b.{0,25}\b(ballot|photo)\b",
        r"\bgo home\b|\bgo house\b|\bstay at home\b|\bno voting\b|\bila n'ulo\b|\blo si ile\b",
        # Hausa: premature winner, closing PU on queue, snatching, postponement, vote buying, BVAS failure
        r"\b(kede|sanar|bayyana)\b.{0,25}\b(nasara|shugaba|lashe)\b",
        r"\b(rufe|hana)\b.{0,25}\b(akwati|zabe|rumfa)\b",
        r"\b(sace|kwace)\b.{0,25}\b(akwati|kuri'?a)\b",
        r"\bjinkirta\b.{0,25}\b(zabe|zaben)\b",
        r"\bsayan kuri'?a\b",
        r"\bdan takarar?\b.{0,25}\b(kede|nasara)\b",
        r"\b(na'ura|na'urar)\b.{0,25}\b(lalace|bata aiki|tsaya)\b",
        # Yoruba: premature winner, snatching, disruption, postponement, vote buying
        r"\b(kede|so)\b.{0,25}\b(olubori|bori|wole)\b",
        r"\b(ji|gba)\b.{0,25}\b(apoti|idibo)\b",
        r"\bfasele\b.{0,25}\b(idibo)\b",
        r"\bibo fun owo\b",
        r"\b(baje)\b.{0,25}\b(ero|ibudo)\b",
        r"\boludije\b.{0,25}\b(kede)\b",
        # Igbo: premature winner, snatching, BVAS failure, postponement, intimidation
        r"\b(kwuputa|meriri)\b.{0,25}\b(ntuli|onye mmeri|ochichi)\b",
        r"\b(zuru|napu|napuru|kwusiri)\b.{0,25}\b(igbe|vootu|ntuli)\b",
        r"\b(chere)\b.{0,25}\b(ntuli)\b",
        r"\badighikwa\b.{0,25}\b(aru oru)\b",
        r"\bndi agha\b.{0,55}\b(egwu|atu)\b",
    ]
    medium_patterns = [
        r"\b(irev|portal|server|voting app)\b.{0,20}\b(down|crash|delay|hack|wrong|problem)\b",
        r"\b(pvc|voter card|voter register|kaadi olodibo)\b.{0,30}\b(buy|sell|proxy|online|print|problem|intanet|intaneti)\b",
        r"\b(inec|officer|rec)\b.{0,20}\b(bribe|compromise|bias|late)\b",
        r"\b2:30\b|\bclosing time\b|\block out\b|\bkarfe 2:30\b",
        r"\b(bvas|igbe|apoti|akwati)\b.{0,25}\b(adighi|ko|baje|lalace)\b",
        # Yoruba medium signals
        r"\b(omo ogun|oloselu)\b.{0,25}\b(deru|ibudo|idibo)\b",
        # Igbo medium signals
        r"\b(ndi mmadu)\b.{0,20}\b(azu|zupu|vootu)\b",
    ]

    score = 0.2
    for pat in critical_patterns:
        if re.search(pat, combined):
            score = max(score, 0.85)
    for pat in medium_patterns:
        if re.search(pat, combined):
            score = max(score, 0.6)

    return round(min(score, 1.0), 2)


def compute_triage_priority(
    risk_score: float,
    spread_score: int = 0,
    synthetic_media_attached: bool = False,
) -> float:
    """
    Track 1A Claim Triage: ranks incoming claims by likely harm, viral spread,
    and presence of synthetic/manipulated media so limited fact-checkers see riskiest first.
    """
    spread_norm = max(0.0, min(1.0, spread_score / 100.0))
    media_boost = 0.12 if synthetic_media_attached else 0.0
    priority = (risk_score * 0.60) + (spread_norm * 0.28) + media_boost
    return round(min(1.0, priority), 3)

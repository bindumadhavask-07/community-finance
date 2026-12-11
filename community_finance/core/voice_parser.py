"""Offline multilingual voice transcript parser & confirmation matcher.

Handles English, Kannada, Hindi, Hinglish, and Kanglish number words,
Devanagari (०-९) and Kannada (೦-೯) digits, entry parsing, wage parsing,
and spoken readback generation without any cloud API.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Literal, Optional, Tuple

from .calculations import js_round
from .models import Language


@dataclass
class ParsedVoiceEntry:
    type: Optional[Literal["earned", "spent"]]
    amount: Optional[int]  # rupees
    category: Optional[str]
    pot: Optional[Literal["cash", "upi"]]
    essential: Optional[bool]
    note: Optional[str]
    confidence: float  # 0..1
    source: Literal["local", "ollama"] = "local"


@dataclass
class ParsedVoiceWage:
    employer_name: Optional[str]
    days_worked: Optional[int]
    amount_promised: Optional[int]  # rupees
    rate_per_day: Optional[int]  # rupees
    advance_taken: Optional[int]  # rupees
    confidence: float
    source: Literal["local", "ollama"] = "local"


_SPECIAL_PHRASES: List[Tuple[re.Pattern[str], int]] = [
    (re.compile(r"(?:\b(?:dedh\s*sau|one\s*fifty)\b|डेढ़\s*सौ|ದೀಡ್\s*ನೂರು|ಒಂದೂವರೆ\s*ನೂರು)", re.I), 150),
    (re.compile(r"(?:\b(?:dhai\s*sau|two\s*fifty)\b|ढाई\s*सौ|ಎರಡೂವರೆ\s*ನೂರು)", re.I), 250),
    (re.compile(r"(?:\b(?:saade\s*teen\s*sau|three\s*fifty)\b|साढ़े\s*तीन\s*सौ)", re.I), 350),
    (re.compile(r"(?:\b(?:saade\s*chaar\s*sau|four\s*fifty)\b|साढ़े\s*चार\s*सौ)", re.I), 450),
    (re.compile(r"(?:\b(?:dedh\s*hazaar|dedh\s*hazar)\b|डेढ़\s*हज़ार|डेढ़\s*हजार|ಒಂದೂವರೆ\s*ಸಾವಿರ)", re.I), 1500),
    (re.compile(r"(?:\b(?:dhai\s*hazaar|dhai\s*hazar)\b|ढाई\s*हज़ार|ढाई\s*हजार|ಎರಡೂವರೆ\s*ಸಾವಿರ)", re.I), 2500),
    (re.compile(r"(?:\b(?:paanch\s*sau|panch\s*sau|ainooru|five\s*hundred)\b|पाँच\s*सौ|पांच\s*सौ|ಐನೂರು)", re.I), 500),
    (re.compile(r"(?:\b(?:chaar\s*sau|char\s*sau|nalku\s*nooru|four\s*hundred)\b|चार\s*सौ|ನಾಲ್ಕು\s*ನೂರು)", re.I), 400),
    (re.compile(r"(?:\b(?:teen\s*sau|mooru\s*nooru|three\s*hundred)\b|तीन\s*सौ|ಮೂರು\s*ನೂರು)", re.I), 300),
    (re.compile(r"(?:\b(?:do\s*sau|innooru|eradu\s*nooru|two\s*hundred)\b|दो\s*सौ|ಇನ್ನೂರು|ಎರಡು\s*ನೂರು)", re.I), 200),
    (re.compile(r"(?:\b(?:chhe\s*sau|che\s*sau|aaru\s*nooru|six\s*hundred)\b|छह\s*सौ|ಆರು\s*ನೂರು)", re.I), 600),
    (re.compile(r"(?:\b(?:saat\s*sau|elu\s*nooru|seven\s*hundred)\b|सात\s*सौ|ಏಳು\s*ನೂರು)", re.I), 700),
    (re.compile(r"(?:\b(?:aath\s*sau|entu\s*nooru|eight\s*hundred)\b|आठ\s*सौ|ಎಂಟು\s*ನೂರು)", re.I), 800),
    (re.compile(r"(?:\b(?:nau\s*sau|nine\s*hundred)\b|नौ\s*सौ|ಒಂಬತ್ತು\s*ನೂರು)", re.I), 900),
    (re.compile(r"(?:\b(?:ek\s*sau|nooru|one\s*hundred|hundred)\b|एक\s*सौ|ನೂರು)", re.I), 100),
    (re.compile(r"(?:\b(?:do\s*hazaar|do\s*hazar|eradu\s*saavira|two\s*thousand)\b|दो\s*हज़ार|दो\s*हजार|ಎರಡು\s*ಸಾವಿರ)", re.I), 2000),
    (re.compile(r"(?:\b(?:teen\s*hazaar|teen\s*hazar|three\s*thousand)\b|तीन\s*हज़ार|तीन\s*हजार|ಮೂರು\s*ಸಾವಿರ)", re.I), 3000),
    (re.compile(r"(?:\b(?:paanch\s*hazaar|panch\s*hazaar|five\s*thousand)\b|पाँच\s*हज़ार|पांच\s*हजार|ಐದು\s*ಸಾವಿರ)", re.I), 5000),
    (re.compile(r"(?:\b(?:ek\s*hazaar|ek\s*hazar|saavira|one\s*thousand|thousand)\b|एक\s*हज़ार|एक\s*हजार|ಒಂದು\s*ಸಾವಿರ|ಸಾವಿರ)", re.I), 1000),
    (re.compile(r"(?:\b(?:pachas|pachaas|aivattu|fifty)\b|पचास|ಐವತ್ತು)", re.I), 50),
    (re.compile(r"(?:\b(?:bees|ippattu|twenty)\b|बीस|ಇಪ್ಪತ್ತು)", re.I), 20),
    (re.compile(r"(?:\b(?:tees|moovattu|thirty)\b|तीस|ಮೂವತ್ತು)", re.I), 30),
    (re.compile(r"(?:\b(?:chalis|nalavattu|forty)\b|चालीस|ನಲವತ್ತು)", re.I), 40),
    (re.compile(r"(?:\b(?:saath|aravattu|sixty)\b|साठ|ಅರವತ್ತು)", re.I), 60),
    (re.compile(r"(?:\b(?:sattar|eppattu|seventy)\b|सत्तर|ಎಪ್ಪತ್ತು)", re.I), 70),
    (re.compile(r"(?:\b(?:assi|embattu|eighty)\b|अस्सी|ಎಂಬತ್ತು)", re.I), 80),
    (re.compile(r"(?:\b(?:nabbe|tombattu|ninety)\b|नब्बे|ತೊಂಬತ್ತು)", re.I), 90),
    (re.compile(r"(?:\b(?:das|hattu|ten)\b|दस|ಹತ್ತು)", re.I), 10),
]

_DIGIT_MAP = {
    "०": "0", "१": "1", "२": "2", "३": "3", "४": "4",
    "५": "5", "६": "6", "७": "7", "८": "8", "९": "9",
    "೦": "0", "೧": "1", "೨": "2", "೩": "3", "೪": "4",
    "೫": "5", "೬": "6", "೭": "7", "೮": "8", "೯": "9",
}

_DEFAULT_ESSENTIAL_CATS = {
    "food",
    "travel",
    "room",
    "phone",
    "health",
    "groceries",
    "utilities",
    "school",
    "medical",
    "transport",
    "books",
    "fees",
}


def normalize_indian_digits(text: str) -> str:
    """Convert Devanagari and Kannada numerals to ASCII digits."""
    return "".join(_DIGIT_MAP.get(ch, ch) for ch in text)


def extract_amount_from_speech(raw: str) -> Optional[int]:
    """Extract numeric rupee amount from digits or EN/HI/KN/Hinglish/Kanglish phrases."""
    normalized = normalize_indian_digits(raw).replace(",", "")
    num_matches = re.findall(r"\d+(?:\.\d+)?", normalized)
    if num_matches:
        try:
            val = float(num_matches[0])
            if val > 0:
                return js_round(val)
        except ValueError:
            pass

    for pattern, value in _SPECIAL_PHRASES:
        if pattern.search(normalized):
            return value
    return None


def detect_voice_yes_no(raw: str) -> Optional[Literal["yes", "no"]]:
    """Match spoken yes/no confirmations in English, Kannada, Hindi, and transliterations."""
    s = raw.strip().lower()
    if not s:
        return None
    if re.search(
        r"\b(yes|yeah|yep|correct|right|ok|okay|save|haudu|howdu|haan|haa|ha|sahi|theek)\b",
        s,
    ) or re.search(r"(ಹೌದು|ಸರಿ|हाँ|हां|सही|ठीक)", s):
        return "yes"
    if re.search(
        r"\b(no|nope|wrong|cancel|again|illa|nahin|nahi|na|galat)\b",
        s,
    ) or re.search(r"(ಇಲ್ಲ|ತಪ್ಪು|नहीं|नही|गलत)", s):
        return "no"
    return None


def parse_entry_locally(transcript: str) -> ParsedVoiceEntry:
    """Parse a spoken transaction transcript offline into structured fields."""
    clean = normalize_indian_digits(transcript).strip()
    lower = clean.lower()

    amount = extract_amount_from_speech(clean)

    entry_type: Optional[Literal["earned", "spent"]] = None
    if re.search(
        r"\b(earned|earn|received|got|income|wage|wages|salary|paid me|kamaaya|kamaya|mila|mile|sampadiside|bandide|banditu|kooli)\b",
        lower,
    ) or re.search(r"(ಸಂಪಾದಿಸ|ಬಂತು|ಕೂಲಿ|ಸಂಬಳ|कमाया|कमाई|मिला|मिले|तनख्वाह|दिहाड़ी)", clean):
        entry_type = "earned"
    elif re.search(
        r"\b(spent|spend|paid|bought|expense|kharch|kharcha|diya|kotte|kharchu|bill|auto|bus|tea|lunch|dinner|food|ration|medicine)\b",
        lower,
    ) or re.search(r"(ಖರ್ಚು|ಕೊಟ್ಟೆ|ತಿಂಡಿ|ಊಟ|ಬಸ್|ಆಟೋ|खर्च|दिया|खाना|चाय|बस|ऑटो|राशन|दवा)", clean):
        entry_type = "spent"

    pot: Optional[Literal["cash", "upi"]] = None
    if re.search(
        r"\b(upi|gpay|google pay|phonepe|paytm|online|bank|account|transfer)\b",
        lower,
    ) or re.search(r"(ಯುಪಿಐ|ಆನ್‌ಲೈನ್|ऑनलाइन|यूपीआई|फोनपे|गूगल पे)", clean):
        pot = "upi"
    elif re.search(r"\b(cash|hand|pocket|nagadu|nakad|rokda)\b", lower) or re.search(
        r"(ನಗದು|नकद|कैश)", clean
    ):
        pot = "cash"

    category: Optional[str] = None
    if re.search(
        r"\b(food|meal|meals|lunch|dinner|breakfast|tea|coffee|tiffin|hotel|ration|rice|milk|vegetable|khana|chai|oota|thindi|tindi)\b",
        lower,
    ) or re.search(r"(ಊಟ|ತಿಂಡಿ|ಚಹಾ|ಕಾಫಿ|ದಿನಸಿ|खाना|चाय|नाश्ता|राशन|दूध|सब्ज़ी)", clean):
        category = "food"
    elif re.search(
        r"\b(travel|bus|auto|rickshaw|petrol|diesel|train|metro|ticket|safar|prayana)\b",
        lower,
    ) or re.search(r"(ಪ್ರಯಾಣ|ಬಸ್|ಆಟೋ|ಪೆಟ್ರೋಲ್|सफ़र|सफर|बस|ऑटो|पेट्रोल|किराया)", clean):
        category = "travel"
    elif re.search(
        r"\b(room|rent|house|electricity|water|light|badige|kiraya|kamra)\b",
        lower,
    ) or re.search(r"(ರೂಮ್|ಬಾಡಿಗೆ|ವಿದ್ಯುತ್|कमरा|मकान|बिजली)", clean):
        category = "room"
    elif re.search(r"\b(phone|mobile|recharge|sim|data|net)\b", lower) or re.search(
        r"(ಫೋನ್|ರಿಚಾರ್ಜ್|फ़ोन|फोन|रिचार्ज)", clean
    ):
        category = "phone"
    elif re.search(
        r"\b(health|doctor|clinic|hospital|medicine|tablet|dawa|dawai|aushadhi|aspatre)\b",
        lower,
    ) or re.search(r"(ಆರೋಗ್ಯ|ಔಷಧಿ|ಆಸ್ಪತ್ರೆ|ಡಾಕ್ಟರ್|दवा|डॉक्टर|अस्पताल|इलाज)", clean):
        category = "health"
    elif re.search(
        r"\b(family|home|wife|mother|father|kids|school|children|kutumba|parivar|ghar)\b",
        lower,
    ) or re.search(r"(ಕುಟುಂಬ|ಮನೆ|ಶಾಲೆ|परिवार|घर|बच्चे|स्कूल)", clean):
        category = "family"
    elif entry_type == "spent":
        category = "other"

    essential = (
        (category in _DEFAULT_ESSENTIAL_CATS if category else True)
        if entry_type == "spent"
        else False
    )

    has_both = amount is not None and entry_type is not None
    confidence = 0.65 if has_both else (0.45 if (amount is not None or entry_type is not None) else 0.2)

    return ParsedVoiceEntry(
        type=entry_type,
        amount=amount,
        category=category,
        pot=pot or "cash",
        essential=essential,
        note=clean[:60] or None,
        confidence=confidence,
        source="local",
    )


def parse_wage_locally(transcript: str) -> ParsedVoiceWage:
    """Extract employer name, days worked, daily rate, and advance from spoken wage text."""
    clean = normalize_indian_digits(transcript).strip()
    nums = [int(n) for n in re.findall(r"\d+", clean) if int(n) > 0]

    days_worked: Optional[int] = None
    advance_taken: Optional[int] = None
    rate_per_day: Optional[int] = None
    amount_promised: Optional[int] = None

    day_match = re.search(r"(\d+)\s*(days?|din|dina|ದಿನ|दिन)", clean, re.I)
    if day_match:
        days_worked = int(day_match.group(1))

    adv_after = re.search(r"(?:advance|mungada|ಮುಂಗಡ|एडवांस)\D{0,10}(\d+)", clean, re.I)
    adv_before = re.search(
        r"(\d+)\s*(?:rupees?|rs\.?|₹|ರೂಪಾಯಿ|रुपये)?\s*(?:advance|mungada|ಮುಂಗಡ|एडवांस)",
        clean,
        re.I,
    )
    if adv_after:
        advance_taken = int(adv_after.group(1))
    elif adv_before:
        advance_taken = int(adv_before.group(1))

    for n in nums:
        if n == days_worked or n == advance_taken:
            continue
        if 100 <= n <= 2000 and rate_per_day is None:
            rate_per_day = n
        elif n > 2000 and amount_promised is None:
            amount_promised = n

    if not amount_promised and rate_per_day and days_worked:
        amount_promised = rate_per_day * days_worked
    elif not rate_per_day and amount_promised and days_worked and days_worked > 0:
        rate_per_day = js_round(amount_promised / days_worked)

    employer_name: Optional[str] = None
    name_match = re.match(r"^([A-Za-z\u0C80-\u0CFF\u0900-\u097F]{2,20})", clean)
    if name_match and not re.match(
        r"^(i|my|worked|days|rupees|advance)$", name_match.group(1), re.I
    ):
        employer_name = name_match.group(1)

    found_fields = sum(1 for v in (employer_name, days_worked, rate_per_day or amount_promised) if v)
    confidence = 0.65 if found_fields >= 2 else (0.45 if found_fields == 1 else 0.25)

    return ParsedVoiceWage(
        employer_name=employer_name,
        days_worked=days_worked,
        amount_promised=amount_promised,
        rate_per_day=rate_per_day,
        advance_taken=advance_taken,
        confidence=confidence,
        source="local",
    )


def build_spoken_readback(
    lang: Language,
    entry: ParsedVoiceEntry,
    category_label: str,
    pot_label: str,
) -> str:
    """Build localized confirmation sentence for TTS readback."""
    amt = js_round(entry.amount) if entry.amount else 0
    if lang == "kn":
        if entry.type == "earned":
            return f"ನೀವು {amt} ರೂಪಾಯಿ ಸಂಪಾದಿಸಿದ್ದೀರಿ, {pot_label} ನಲ್ಲಿ. ಇದು ಸರಿಯೇ?"
        return f"ನೀವು {category_label} ಗಾಗಿ {amt} ರೂಪಾಯಿ ಖರ್ಚು ಮಾಡಿದ್ದೀರಿ, {pot_label} ನಲ್ಲಿ. ಇದು ಸರಿಯೇ?"
    if lang == "hi":
        if entry.type == "earned":
            return f"आपने {amt} रुपये कमाए, {pot_label} में। क्या यह सही है?"
        return f"आपने {category_label} पर {amt} रुपये खर्च किए, {pot_label} में। क्या यह सही है?"
    if entry.type == "earned":
        return f"You earned {amt} rupees, in {pot_label}. Is this correct?"
    return f"You spent {amt} rupees on {category_label}, in {pot_label}. Is this correct?"

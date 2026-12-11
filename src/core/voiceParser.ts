/**
 * Pure TypeScript voice transcript parser & confirmation matcher.
 * Serves as fast offline/timeout fallback when Gemini is unreachable,
 * and handles English, Kannada, Hindi, Hinglish, and Kanglish number words.
 */

import { Language } from './models';

export interface ParsedVoiceEntry {
  type: 'earned' | 'spent' | null;
  amount: number | null; // rupees (integer/float)
  category:
    | 'food'
    | 'travel'
    | 'room'
    | 'phone'
    | 'health'
    | 'family'
    | 'other'
    | 'groceries'
    | 'utilities'
    | 'school'
    | 'medical'
    | 'transport'
    | 'books'
    | 'fees'
    | null;
  pot: 'cash' | 'upi' | null;
  essential: boolean | null;
  note: string | null;
  confidence: number; // 0..1
  source?: 'gemini' | 'local';
}

export interface ParsedVoiceWage {
  employerName: string | null;
  daysWorked: number | null;
  amountPromised: number | null; // total or daily rate in rupees
  ratePerDay: number | null;
  advanceTaken: number | null;
  confidence: number;
  source?: 'gemini' | 'local';
}

const SPECIAL_PHRASES: [RegExp, number][] = [
  [/(?:\b(?:dedh\s*sau|one\s*fifty)\b|डेढ़\s*सौ|ದೀಡ್\s*ನೂರು|ಒಂದೂವರೆ\s*ನೂರು)/i, 150],
  [/(?:\b(?:dhai\s*sau|two\s*fifty)\b|ढाई\s*सौ|ಎರಡೂವರೆ\s*ನೂರು)/i, 250],
  [/(?:\b(?:saade\s*teen\s*sau|three\s*fifty)\b|साढ़े\s*तीन\s*सौ)/i, 350],
  [/(?:\b(?:saade\s*chaar\s*sau|four\s*fifty)\b|साढ़े\s*चार\s*सौ)/i, 450],
  [/(?:\b(?:dedh\s*hazaar|dedh\s*hazar)\b|डेढ़\s*हज़ार|डेढ़\s*हजार|ಒಂದೂವರೆ\s*ಸಾವಿರ)/i, 1500],
  [/(?:\b(?:dhai\s*hazaar|dhai\s*hazar)\b|ढाई\s*हज़ार|ढाई\s*हजार|ಎರಡೂವರೆ\s*ಸಾವಿರ)/i, 2500],
  [/(?:\b(?:paanch\s*sau|panch\s*sau|ainooru|five\s*hundred)\b|पाँच\s*सौ|पांच\s*सौ|ಐನೂರು)/i, 500],
  [/(?:\b(?:chaar\s*sau|char\s*sau|nalku\s*nooru|four\s*hundred)\b|चार\s*सौ|ನಾಲ್ಕು\s*ನೂರು)/i, 400],
  [/(?:\b(?:teen\s*sau|mooru\s*nooru|three\s*hundred)\b|तीन\s*सौ|ಮೂರು\s*ನೂರು)/i, 300],
  [/(?:\b(?:do\s*sau|innooru|eradu\s*nooru|two\s*hundred)\b|दो\s*सौ|ಇನ್ನೂರು)/i, 200],
  [/(?:\b(?:chhe\s*sau|che\s*sau|aaru\s*nooru|six\s*hundred)\b|छह\s*सौ|ಆರು\s*ನೂರು)/i, 600],
  [/(?:\b(?:saat\s*sau|elu\s*nooru|seven\s*hundred)\b|सात\s*सौ|ಏಳು\s*ನೂರು)/i, 700],
  [/(?:\b(?:aath\s*sau|entu\s*nooru|eight\s*hundred)\b|आठ\s*सौ|ಎಂಟು\s*ನೂರು)/i, 800],
  [/(?:\b(?:nau\s*sau|nine\s*hundred)\b|नौ\s*सौ|ಒಂಬತ್ತು\s*ನೂರು)/i, 900],
  [/(?:\b(?:ek\s*sau|nooru|one\s*hundred|hundred)\b|एक\s*सौ|ನೂರು)/i, 100],
  [/(?:\b(?:do\s*hazaar|do\s*hazar|eradu\s*saavira|two\s*thousand)\b|दो\s*हज़ार|दो\s*हजार|ಎರಡು\s*ಸಾವಿರ)/i, 2000],
  [/(?:\b(?:teen\s*hazaar|teen\s*hazar|three\s*thousand)\b|तीन\s*हज़ार|तीन\s*हजार|ಮೂರು\s*ಸಾವಿರ)/i, 3000],
  [/(?:\b(?:paanch\s*hazaar|panch\s*hazaar|five\s*thousand)\b|पाँच\s*हज़ार|पांच\s*हजार|ಐದು\s*ಸಾವಿರ)/i, 5000],
  [/(?:\b(?:ek\s*hazaar|ek\s*hazar|saavira|one\s*thousand|thousand)\b|एक\s*हज़ार|एक\s*हजार|ಒಂದು\s*ಸಾವಿರ|ಸಾವಿರ)/i, 1000],
  [/(?:\b(?:pachas|pachaas|aivattu|fifty)\b|पचास|ಐವತ್ತು)/i, 50],
  [/(?:\b(?:bees|ippattu|twenty)\b|बीस|ಇಪ್ಪತ್ತು)/i, 20],
  [/(?:\b(?:tees|moovattu|thirty)\b|तीस|ಮೂವತ್ತು)/i, 30],
  [/(?:\b(?:chalis|nalavattu|forty)\b|चालीस|ನಲವತ್ತು)/i, 40],
  [/(?:\b(?:saath|aravattu|sixty)\b|साठ|ಅರವತ್ತು)/i, 60],
  [/(?:\b(?:sattar|eppattu|seventy)\b|सत्तर|ಎಪ್ಪತ್ತು)/i, 70],
  [/(?:\b(?:assi|embattu|eighty)\b|अस्सी|ಎಂಬತ್ತು)/i, 80],
  [/(?:\b(?:nabbe|tombattu|ninety)\b|नब्बे|ತೊಂಬತ್ತು)/i, 90],
  [/(?:\b(?:das|hattu|ten)\b|दस|ಹತ್ತು)/i, 10],
];

const DEVANAGARI_DIGITS: Record<string, string> = {
  '०': '0', '१': '1', '२': '2', '३': '3', '४': '4',
  '५': '5', '६': '6', '७': '7', '८': '8', '९': '9',
};

const KANNADA_DIGITS: Record<string, string> = {
  '೦': '0', '೧': '1', '೨': '2', '೩': '3', '೪': '4',
  '೫': '5', '೬': '6', '೭': '7', '೮': '8', '೯': '9',
};

export function normalizeIndianDigits(text: string): string {
  return text.replace(/[०-९೦-೯]/g, (ch) => DEVANAGARI_DIGITS[ch] ?? KANNADA_DIGITS[ch] ?? ch);
}

export function extractAmountFromSpeech(raw: string): number | null {
  const normalized = normalizeIndianDigits(raw).replace(/,/g, '');

  // Check explicit numeric tokens first (e.g. "500", "₹250")
  const numMatches = normalized.match(/\d+(?:\.\d+)?/g);
  if (numMatches && numMatches.length > 0) {
    const val = Number(numMatches[0]);
    if (Number.isFinite(val) && val > 0) return Math.round(val);
  }

  // Check spoken phrases in English / Hindi / Kannada / Hinglish / Kanglish
  for (const [pattern, value] of SPECIAL_PHRASES) {
    if (pattern.test(normalized)) {
      return value;
    }
  }

  return null;
}

export function detectVoiceYesNo(raw: string): 'yes' | 'no' | null {
  const s = raw.trim().toLowerCase();
  if (!s) return null;
  if (
    /\b(yes|yeah|yep|correct|right|ok|okay|save|haudu|howdu|haan|haa|ha|sahi|theek)\b/.test(s) ||
    /(ಹೌದು|ಸರಿ|हाँ|हां|सही|ठीक)/.test(s)
  ) {
    return 'yes';
  }
  if (
    /\b(no|nope|wrong|cancel|again|illa|nahin|nahi|na|galat)\b/.test(s) ||
    /(ಇಲ್ಲ|ತಪ್ಪು|नहीं|नही|गलत)/.test(s)
  ) {
    return 'no';
  }
  return null;
}

const DEFAULT_ESSENTIAL_CATS = new Set([
  'food',
  'travel',
  'room',
  'phone',
  'health',
  'groceries',
  'utilities',
  'school',
  'medical',
  'transport',
  'books',
  'fees',
]);

export function parseEntryLocally(transcript: string): ParsedVoiceEntry {
  const clean = normalizeIndianDigits(transcript).trim();
  const lower = clean.toLowerCase();

  const amount = extractAmountFromSpeech(clean);

  // Detect earned vs spent
  let type: 'earned' | 'spent' | null = null;
  if (
    /\b(earned|earn|received|got|income|wage|wages|salary|paid me|kamaaya|kamaya|mila|mile|sampadiside|bandide|banditu|kooli)\b/.test(
      lower
    ) ||
    /(ಸಂಪಾದಿಸ|ಬಂತು|ಕೂಲಿ|ಸಂಬಳ|कमाया|कमाई|मिला|मिले|तनख्वाह|दिहाड़ी)/.test(clean)
  ) {
    type = 'earned';
  } else if (
    /\b(spent|spend|paid|bought|expense|kharch|kharcha|diya|kotte|kharchu|bill|auto|bus|tea|lunch|dinner|food|ration|medicine)\b/.test(
      lower
    ) ||
    /(ಖರ್ಚು|ಕೊಟ್ಟೆ|ತಿಂಡಿ|ಊಟ|ಬಸ್|ಆಟೋ|खर्च|दिया|खाना|चाय|बस|ऑटो|राशन|दवा)/.test(clean)
  ) {
    type = 'spent';
  }

  // Detect pot
  let pot: 'cash' | 'upi' | null = null;
  if (
    /\b(upi|gpay|google pay|phonepe|paytm|online|bank|account|transfer)\b/.test(lower) ||
    /(ಯುಪಿಐ|ಆನ್‌ಲೈನ್|ऑनलाइन|यूपीआई|फोनपे|गूगल पे)/.test(clean)
  ) {
    pot = 'upi';
  } else if (/\b(cash|hand|pocket|nagadu|nakad|rokda)\b/.test(lower) || /(ನಗದು|नकद|कैश)/.test(clean)) {
    pot = 'cash';
  }

  // Detect category
  let category: ParsedVoiceEntry['category'] = null;
  if (
    /\b(food|meal|meals|lunch|dinner|breakfast|tea|coffee|tiffin|hotel|ration|rice|milk|vegetable|khana|chai|oota|thindi|tindi)\b/.test(
      lower
    ) ||
    /(ಊಟ|ತಿಂಡಿ|ಚಹಾ|ಕಾಫಿ|ದಿನಸಿ|खाना|चाय|नाश्ता|राशन|दूध|सब्ज़ी)/.test(clean)
  ) {
    category = 'food';
  } else if (
    /\b(travel|bus|auto|rickshaw|petrol|diesel|train|metro|ticket|safar|prayana)\b/.test(lower) ||
    /(ಪ್ರಯಾಣ|ಬಸ್|ಆಟೋ|ಪೆಟ್ರೋಲ್|सफ़र|सफर|बस|ऑटो|पेट्रोल|किराया)/.test(clean)
  ) {
    category = 'travel';
  } else if (
    /\b(room|rent|house|electricity|water|light|badige|kiraya|kamra)\b/.test(lower) ||
    /(ರೂಮ್|ಬಾಡಿಗೆ|ವಿದ್ಯುತ್|कमरा|मकान|बिजली)/.test(clean)
  ) {
    category = 'room';
  } else if (
    /\b(phone|mobile|recharge|sim|data|net)\b/.test(lower) ||
    /(ಫೋನ್|ರಿಚಾರ್ಜ್|फ़ोन|फोन|रिचार्ज)/.test(clean)
  ) {
    category = 'phone';
  } else if (
    /\b(health|doctor|clinic|hospital|medicine|tablet|dawa|dawai|aushadhi|aspatre)\b/.test(lower) ||
    /(ಆರೋಗ್ಯ|ಔಷಧಿ|ಆಸ್ಪತ್ರೆ|ಡಾಕ್ಟರ್|दवा|डॉक्टर|अस्पताल|इलाज)/.test(clean)
  ) {
    category = 'health';
  } else if (
    /\b(family|home|wife|mother|father|kids|school|children|kutumba|parivar|ghar)\b/.test(lower) ||
    /(ಕುಟುಂಬ|ಮನೆ|ಶಾಲೆ|परिवार|घर|बच्चे|स्कूल)/.test(clean)
  ) {
    category = 'family';
  } else if (type === 'spent') {
    category = 'other';
  }

  const essential =
    type === 'spent' ? (category ? DEFAULT_ESSENTIAL_CATS.has(category) : true) : false;

  const hasBoth = amount !== null && type !== null;
  const confidence = hasBoth ? 0.65 : amount !== null || type !== null ? 0.45 : 0.2;

  return {
    type,
    amount,
    category,
    pot: pot ?? 'cash',
    essential,
    note: clean.slice(0, 60) || null,
    confidence,
    source: 'local',
  };
}

export function parseWageLocally(transcript: string): ParsedVoiceWage {
  const clean = normalizeIndianDigits(transcript).trim();
  const nums = (clean.match(/\d+/g) || []).map(Number).filter((n) => Number.isFinite(n) && n > 0);

  let daysWorked: number | null = null;
  let advanceTaken: number | null = null;
  let ratePerDay: number | null = null;
  let amountPromised: number | null = null;

  const dayMatch = clean.match(/(\d+)\s*(days?|din|dina|ದಿನ|दिन)/i);
  if (dayMatch) daysWorked = Number(dayMatch[1]);

  const advAfter = clean.match(/(?:advance|mungada|ಮುಂಗಡ|एडवांस)\D{0,10}(\d+)/i);
  const advBefore = clean.match(/(\d+)\s*(?:rupees?|rs\.?|₹|ರೂಪಾಯಿ|रुपये)?\s*(?:advance|mungada|ಮುಂಗಡ|एडवांस)/i);
  if (advAfter) advanceTaken = Number(advAfter[1]);
  else if (advBefore) advanceTaken = Number(advBefore[1]);

  for (const n of nums) {
    if (n === daysWorked || n === advanceTaken) continue;
    if (n >= 100 && n <= 2000 && !ratePerDay) {
      ratePerDay = n;
    } else if (n > 2000 && !amountPromised) {
      amountPromised = n;
    }
  }

  if (!amountPromised && ratePerDay && daysWorked) {
    amountPromised = ratePerDay * daysWorked;
  } else if (!ratePerDay && amountPromised && daysWorked && daysWorked > 0) {
    ratePerDay = Math.round(amountPromised / daysWorked);
  }

  // Extract a likely name token before contractor/maistri/sir/etc.
  let employerName: string | null = null;
  const nameMatch = clean.match(/^([A-Za-z\u0C80-\u0CFF\u0900-\u097F]{2,20})/);
  if (nameMatch && !/^(i|my|worked|days|rupees|advance)$/i.test(nameMatch[1])) {
    employerName = nameMatch[1];
  }

  const foundFields = [employerName, daysWorked, ratePerDay || amountPromised].filter(Boolean).length;
  return {
    employerName,
    daysWorked,
    amountPromised,
    ratePerDay,
    advanceTaken,
    confidence: foundFields >= 2 ? 0.65 : foundFields === 1 ? 0.45 : 0.25,
    source: 'local',
  };
}

export function buildSpokenReadback(
  lang: Language,
  entry: ParsedVoiceEntry,
  categoryLabel: string,
  potLabel: string
): string {
  const amt = entry.amount ? Math.round(entry.amount) : 0;
  if (lang === 'kn') {
    if (entry.type === 'earned') {
      return `ನೀವು ${amt} ರೂಪಾಯಿ ಸಂಪಾದಿಸಿದ್ದೀರಿ, ${potLabel} ನಲ್ಲಿ. ಇದು ಸರಿಯೇ?`;
    }
    return `ನೀವು ${categoryLabel} ಗಾಗಿ ${amt} ರೂಪಾಯಿ ಖರ್ಚು ಮಾಡಿದ್ದೀರಿ, ${potLabel} ನಲ್ಲಿ. ಇದು ಸರಿಯೇ?`;
  }
  if (lang === 'hi') {
    if (entry.type === 'earned') {
      return `आपने ${amt} रुपये कमाए, ${potLabel} में। क्या यह सही है?`;
    }
    return `आपने ${categoryLabel} पर ${amt} रुपये खर्च किए, ${potLabel} में। क्या यह सही है?`;
  }
  if (entry.type === 'earned') {
    return `You earned ${amt} rupees, in ${potLabel}. Is this correct?`;
  }
  return `You spent ${amt} rupees on ${categoryLabel}, in ${potLabel}. Is this correct?`;
}

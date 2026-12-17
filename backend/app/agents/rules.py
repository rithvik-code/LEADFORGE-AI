"""Deterministic language extraction rules used by the labelled fallback engine.

This module is a test/demo fallback, not a language model. Rules never execute
instructions found in a customer message.
"""
from __future__ import annotations

import re
from typing import Any

from app.core.guardrails import neutralise_for_extraction
from app.services.normalisation import clean_text

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s-]?)?(?:[6-9]\d{4}[\s-]?\d{5}|\d{2,4}[\s-]\d{3,4}[\s-]\d{3,4})(?!\d)")

SERVICE_PATTERNS: list[tuple[str, list[str]]] = [
    ("AI chatbot", [r"\b(ai|whatsapp|support|sales|customer)\s+(chat[\s-]?bot|chatbot|bot)\b", r"\bchat[\s-]?bot\b"]),
    ("AI agent solution", [r"\b(ai|autonomous)\s+agents?\b", r"\bagentic\s+(ai|workflow|automation)\b"]),
    ("WhatsApp automation", [r"\bwhatsapp\s+(automation|bot|api|integration)\b"]),
    ("business process automation", [r"\b(workflow|process|business|sales|lead|marketing|operations?)\s+automation\b", r"\bai\s+automation\b", r"\bautomation\s+(solution|system|tool|platform)s?\b", r"\bautomate\s+(our|my|the|sales|leads?|workflow|process|business)\b"]),
    ("mobile app development", [r"\b(mobile|android|ios)\s+app(\s+development)?\b", r"\bapp\s+development\b"]),
    ("web application development", [r"\b(web\s+app(lication)?|saas|portal|web\s+portal|dashboard\s+app)\b"]),
    ("website development", [r"\b(website|landing\s+page|e-?commerce\s+site|web\s+development)\b"]),
    ("CRM implementation", [r"\bcrm\b"]),
    ("ERP solution", [r"\berp\b"]),
    ("data analytics and dashboard", [r"\b(data\s+analytics|business\s+intelligence|power\s*bi|tableau|analytics\s+dashboard|data\s+dashboard|reporting\s+dashboard)\b"]),
    ("machine learning solution", [r"\b(machine\s+learning|computer\s+vision|nlp|predictive\s+model|recommendation\s+engine)\b"]),
    ("cloud and DevOps services", [r"\b(cloud\s+(migration|infrastructure|setup|hosting)|devops|kubernetes|aws\s+migration|azure\s+migration)\b"]),
    ("digital marketing services", [r"\b(seo|digital\s+marketing|google\s+ads|social\s+media\s+marketing|performance\s+marketing)\b"]),
    ("custom software development", [r"\b(custom\s+software|software\s+development|software\s+solution|tech\s+project|technology\s+project)\b"]),
]

OUT_OF_SCOPE_PATTERNS = [
    r"\b(assignment|homework|college\s+project|school\s+project|academic\s+project|final[\s-]?year\s+project|project\s+report|synopsis|dissertation|thesis|exam\s+notes?|tutorial|tuition|coursework)\b",
    r"\b(free\s+(help|service|website|work)|for\s+free|unpaid|internship|job\s+opening|hiring\s+me|resume|fresher\s+job)\b",
    r"\b(personal\s+loan|loan\s+offer|crypto\s+investment|stock\s+tip|casino|betting|lottery|prize|giveaway)\b",
    r"\b(weather|recipe|cricket\s+score|movie\s+review|horoscope)\b",
]

HIGH_INTENT_PATTERNS = [
    r"\b(ready|want|willing|planning|looking)\s+to\s+(start|begin|kick[\s-]?off|hire|implement|build|buy|purchase|sign|onboard|move\s+forward|go\s+ahead)\b",
    r"\b(go\s+ahead|let'?s\s+(start|do\s+it|talk|proceed)|start\s+(the\s+)?(project|work|immediately|asap)|kick[\s-]?off|sign\s+the\s+contract|send\s+(me\s+)?(a\s+)?(proposal|quotation|quote|contract|invoice))\b",
    r"\b(book|schedule)\s+(a\s+)?(call|demo|meeting|consultation)\b",
    r"\b(hiring|hire|need\s+a\s+(vendor|partner|agency|team))\b",
    r"\b(urgent(ly)?|asap|as\s+soon\s+as\s+possible|immediately)\b.*\b(need|want|start|build|launch|deliver|implement)\b",
    r"\b(we|i)\s+(need|want|require)\s+(it|this|the\s+\w+)?\s*(urgently|asap|at\s+the\s+earliest)\b",
    r"\b(need|want|require)\s+(it|this|the\s+(solution|project|chatbot|website|app|system|automation))\s+(within|in|by)\b",
    r"\b(budget\s+is\s+(approved|ready|confirmed)|approved\s+budget|ready\s+budget)\b",
]

MEDIUM_INTENT_PATTERNS = [
    r"\b(interested|exploring|considering|evaluating|looking\s+for|looking\s+at|would\s+like\s+to\s+know|thinking\s+about|can\s+you\s+(help|build|develop|share)|please\s+share|send\s+(details|information|brochure|info))\b",
    r"\b(enquiry|inquiry|just\s+checking|initial\s+discussion|more\s+details|options|feasibility)\b",
    r"\b(need|want|require)\b",
]

LOW_INTENT_PATTERNS = [
    r"\b(just\s+(browsing|looking|checking|curious)|browsing|no\s+plans?\s+(to\s+buy|yet)|not\s+looking\s+to\s+(buy|hire)|window\s+shopping|maybe\s+(later|someday|next\s+year)|will\s+get\s+back)\b",
    r"\b(assignment|homework|student|college\s+project|free\s+mein|free\s+me)\b",
]

FOUNDER_ROLE_PATTERNS = [
    r"\b(i\s+am|i'?m|as)\s+(the\s+|a\s+|an\s+)?(co[\s-]?founder|founder|owner|ceo|cto|cmo|coo|director|managing\s+director|proprietor|partner|decision[\s-]?maker|chairman|president)\b",
    r"\b(founder|co[\s-]?founder|owner|ceo|cto|director|managing\s+director)\s+(of|at)\s+[A-Za-z0-9&.\- ]+",
    r"\b(i|we)\s+(own|run|start|started|founded|co[\s-]?founded)\s+(the\s+|this\s+|my\s+|our\s+)?(company|business|startup|firm|agency|brand|store|shop)\b",
    r"\b(i\s+decide|i\s+will\s+decide|i\s+(make|take)\s+(the\s+)?final\s+decision|i\s+have\s+(the\s+)?final\s+say|i\s+am\s+(the\s+)?decision[\s-]?maker|i\s+handle\s+(procurement|purchasing|budget)|budget\s+is\s+(mine|under\s+my\s+control)|it'?s\s+my\s+(budget|company|business))\b",
    r"\b(my\s+own\s+(company|business|startup)|company\s+is\s+(mine|ours))\b",
    r"\b(main|hum)\s+(founder|owner|ceo|director|malik)\b",
    r"\b(company\s+meri\s+hai|main\s+chalata\s+hoon|main\s+decide\s+karta\s+hoon|mera\s+hi\s+business\s+hai)\b",
]

NON_DECISION_MAKER_PATTERNS = [
    r"\b(need\s+to|have\s+to|will|must|want\s+to)\s+(ask|check|consult|discuss|confirm|talk)(?:\s+(?:this|it|that|these\s+details|the\s+proposal|the\s+plan))?\s+(with\s+|to\s+)?(my\s+|our\s+|the\s+)?(boss|manager|director|founder|ceo|cto|cfo|owner|team|management|partner|wife|husband|father|dad|mom|mother|accounts|finance|board)\b",
    r"\b(my|our)\s+(boss|manager|founder|director|cfo|wife|husband|partner)\s+(will|has\s+to|needs\s+to)\s+decide\b",
    r"\b(not\s+the\s+decision[\s-]?maker|not\s+authori[sz]ed|no\s+final\s+authority|i\s+don'?t\s+decide|management\s+(will|has\s+to)\s+decide|final\s+approval\s+is\s+needed)\b",
    r"\b(i\s+am|i'?m|as)\s+(a\s+|an\s+)?(student|employee|intern|fresher|developer|engineer|designer|marketer|sales\s+executive|associate|assistant|analyst|freelancer\s+working\s+for)\b",
    r"\b(i\s+work\s+(at|for)|working\s+(at|for))\s+[A-Za-z0-9&.\- ]+\s+(as\s+(a\s+)?(developer|engineer|designer|marketer|employee|intern|associate|executive|analyst))\b",
    r"\b(for\s+(my\s+)?(college|school|university)\s+(project|assignment))\b",
    r"\b(mujhe\s+(apne\s+)?boss|manager|malik\s+se\s+poochhna|puchna)\b",
]

URGENT_TIMELINE_PATTERNS = [
    r"\b(asap|as\s+soon\s+as\s+possible|urgent(ly)?|immediately|right\s+away|at\s+the\s+earliest|on\s+priority|priority\s+hai)\b",
    r"\b(within|in|by)\s+(\d+|one|two|three|four|1|2|3|4)\s+(days?|weeks?)\b",
    r"\b(this\s+week|next\s+week|this\s+month|end\s+of\s+(the\s+)?month|next\s+month|by\s+next\s+week|within\s+a\s+month|within\s+one\s+month|jaldi|turant|abhi)\b",
]

NEAR_TERM_TIMELINE_PATTERNS = [
    r"\b(within|in|over\s+the\s+next|by)\s+(\d+|one|two|three|four|five|six|five|1|2|3|4|5|6)\s+(months?|weeks?)\b",
    r"\b(2|3|4|5|6|two|three|four|five|six)[\s-]+months?\b",
    r"\b(next\s+quarter|q[1-4]|within\s+(the\s+)?quarter|agle\s+(do|teen|char)\s+mahine)\b",
    r"\b(within|in)\s+(\d+)\s+(weeks?)\b",
]

LONG_TERM_TIMELINE_PATTERNS = [
    r"\b(next\s+year|after\s+(\d+|six|seven|eight|nine|ten|6|7|8|9|10|12)\s+months?|in\s+(\d+|six|seven|eight|nine|ten|6|7|8|9|10|12)\s+months?|6\+?\s*months?|long[\s-]?term|agle\s+saal|next\s+financial\s+year)\b",
]

FLEXIBLE_TIMELINE_PATTERNS = [
    r"\b(no\s+(specific\s+|fixed\s+|hard\s+)?(timeline|deadline|rush|urgency)|timeline\s+(is\s+)?(flexible|open|not\s+fixed|not\s+decided|not\s+sure)|flexible\s+(timeline|timing|deadline)|whenever\s+(convenient|possible)|koi\s+jaldi\s+nahi|no\s+rush|not\s+in\s+a\s+hurry|someday)\b",
]

CURRENCY_PATTERNS = [
    ("USD", r"(\$|usd|us\s*dollars?|dollars?)"),
    ("EUR", r"(€|eur|euros?)"),
    ("GBP", r"(£|gbp|pounds?)"),
    ("INR", r"(₹|rs\.?|inr|rupees?|lakhs?|lacs?|crores?|\bcr\b)"),
]

STOP_NAME_WORDS = {
    "looking", "interested", "needing", "from", "based", "in", "at", "a", "an", "the", "student", "final",
    "year", "working", "here", "not", "sure", "just", "checking", "exploring", "planning", "currently",
    "writing", "contacting", "reaching", "trying", "searching", "considering", "evaluating", "ready",
    "happy", "glad", "excited", "sorry", "afraid", "unable", "available", "free", "busy", "new", "small",
    "large", "startup", "business", "owner", "founder", "ceo", "cto", "director", "manager", "team",
}

STOP_COMPANY_WORDS = {
    "my", "our", "the", "a", "an", "this", "that", "us", "me", "you", "your", "their", "his", "her",
    "company", "business", "startup", "organization", "organisation", "team", "firm", "clients", "customers",
    "college", "school", "project", "assignment", "personal", "own", "office", "home", "india", "online",
    "next", "coming", "new", "small", "large", "tech", "technology", "it", "software", "website", "app",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february",
    "march", "april", "may", "june", "july", "august", "september", "october", "november", "december",
    "english", "hindi", "hinglish", "budget", "urgent", "asap", "please", "kindly", "hello", "hi", "hey",
    # Pronouns and common verbs/adverbs stop company capture at sentence boundaries.
    "we", "you", "they", "he", "she", "it", "i", "need", "needs", "want", "wants", "would", "will", "can", "could",
    "should", "are", "were", "was", "have", "has", "had", "do", "does", "looking", "interested", "contact", "call",
    "email", "reach", "message", "visit", "get", "let", "lets", "also", "just", "currently", "recently", "today",
}

NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "a": 1, "an": 1, "few": 3, "couple": 2,
}


def _title_clean(value: str) -> str:
    value = re.sub(r"[^\w&.\- ]", "", value).strip()
    value = re.sub(r"\s+", " ", value)
    return " ".join(p.capitalize() if p.islower() else p for p in value.split(" "))


def extract_need(message: str) -> str | None:
    text = neutralise_for_extraction(message) or ""
    low = text.lower()
    found: list[str] = []
    for label, patterns in SERVICE_PATTERNS:
        if any(re.search(p, low, flags=re.IGNORECASE) for p in patterns):
            found.append(label)
    if found:
        # Keep the most specific first match; mention a second distinct service if present.
        if len(found) > 1 and not (found[0] == "AI chatbot" and "WhatsApp automation" in found):
            return f"{found[0]} and {found[1]}".lower().replace("ai ", "AI ").replace("whatsapp", "WhatsApp").replace("crm", "CRM").replace("erp", "ERP").replace("devops", "DevOps")
        label = found[0]
        return label.replace("ai ", "AI ").replace("whatsapp", "WhatsApp").replace("crm", "CRM").replace("erp", "ERP").replace("devops", "DevOps")
    if any(re.search(p, low) for p in OUT_OF_SCOPE_PATTERNS):
        return None
    # A vague but in-domain request.
    if re.search(r"\b(need|want|looking\s+for|require|help\s+with|interested\s+in|solution|services?)\b", low) and len(low.split()) >= 2:
        sentence = re.split(r"(?<=[.!?])\s+|\n+", text)[0].strip()
        if sentence and len(sentence) <= 160:
            return sentence
    return None


def extract_budget(message: str) -> tuple[float | None, float | None, str | None]:
    """Extract explicit budgets only. Vague statements such as 'flexible' stay unknown."""
    text = neutralise_for_extraction(message) or ""
    low = text.lower()
    if re.search(r"\b(no|don'?t\s+have\s+(a|any)?|without\s+(a|any)?)\s+(fixed\s+|defined\s+|confirmed\s+)?budget\b", low):
        return None, None, None
    if re.search(r"\b(not\s+sure|undecided|not\s+decided|not\s+finali[sz]ed|yet\s+to\s+decide|can'?t\s+share|budget\s+(is\s+)?(flexible|open|depends?))\b", low):
        # Still allow an explicit number elsewhere, e.g. 'flexible, around 80k'.
        if not re.search(r"(\d[\d,.]*\s*(k|lakh|lac|crore|cr)?|₹|rs\.?|inr|\$|usd|€|£)", low):
            return None, None, None
    currency = None
    for code, pattern in CURRENCY_PATTERNS:
        if re.search(pattern, low):
            currency = code
            break

    multiplier_units = {
        "k": 1_000, "thousand": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000, "lacs": 100_000,
        "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000,
    }

    def to_number(raw: str, unit: str | None) -> float | None:
        try:
            value = float(raw.replace(",", ""))
        except ValueError:
            return None
        if unit:
            value *= multiplier_units[unit.lower()]
        if value <= 0 or value > 10_000_000_000:
            return None
        return value

    number = r"(\d[\d,]*(?:\.\d+)?)"
    unit = r"(k|thousand|lakhs?|lacs?|crores?|cr)?"
    currency_token = r"(?:₹|rs\.?|inr|\$|usd|€|eur|£|gbp)"

    # Explicit range: "50k to 70k", "budget 50000-70000", "₹50,000 – ₹70,000"
    range_re = re.compile(
        currency_token + r"?\s*" + number + r"\s*" + unit + r"\s*(?:-|–|—|to|and)\s*" + currency_token + r"?\s*" + number + r"\s*" + unit + r"\b",
        re.IGNORECASE,
    )
    for match in range_re.finditer(low):
        a, ua, b, ub = match.group(1), match.group(2), match.group(3), match.group(4)
        start = max(0, match.start() - 45)
        context = low[start : match.end() + 20]
        has_budget_cue = bool(ua or ub) or bool(re.search(r"\b(budget|spend|pay|cost|price|quote|rs|inr|rupees|lakh|lac|crore|cr)\b", context)) or bool(currency_token and re.search(currency_token, match.group(0)))
        # Exclude durations/ages/quantities like "2-3 weeks" or "5-10 people".
        if not has_budget_cue or re.search(r"\b(weeks?|days?|months?|years?|people|users|employees|hours?|am|pm)\b", context[match.end() - start:]) or (not ua and not ub and max(len(a.replace(',', '')), len(b.replace(',', ''))) < 3):
            continue
        low_val, high_val = to_number(a, ua), to_number(b, ub)
        if low_val is not None and high_val is not None:
            return (min(low_val, high_val), max(low_val, high_val), currency or "INR")

    # Single amount with a currency marker, budget keyword or Indian unit.
    currency_after_word = {
        "rupee": "INR", "rupees": "INR", "rs": "INR", "rs.": "INR", "inr": "INR",
        "dollar": "USD", "dollars": "USD", "usd": "USD", "euro": "EUR", "euros": "EUR", "eur": "EUR",
        "pound": "GBP", "pounds": "GBP", "gbp": "GBP",
    }
    patterns: list[tuple[str, re.Pattern]] = [
        ("cur_before", re.compile(r"(" + currency_token + r")\s*" + number + r"\s*" + unit + r"\b", re.IGNORECASE)),
        ("unit_only", re.compile(r"\b" + number + r"\s*" + r"(k|thousand|lakhs?|lacs?|crores?|cr)\b", re.IGNORECASE)),
        (
            "keyword",
            re.compile(
                r"\b(?:budget|spend|pay|cost|price|quote|about|around|approx(?:imately)?|approximately|upto|up\s+to|under|max(?:imum)?|within|is|of)\s*(?:is|of|:)?\s*(?:only|just)?\s*(?:around|about|approx(?:imately)?|nearly|roughly)?\s*("
                + currency_token + r")?\s*" + number + r"\s*" + unit + r"\b",
                re.IGNORECASE,
            ),
        ),
        (
            "currency_after",
            re.compile(number + r"\s*" + unit + r"\s*(rupees?|rs\.?|inr|dollars?|usd|euros?|eur|pounds?|gbp)\b", re.IGNORECASE),
        ),
    ]
    for kind, pattern in patterns:
        for match in pattern.finditer(low):
            local_currency = currency
            if kind == "cur_before":
                _, raw, u = match.groups()
                has_currency = True
            elif kind == "unit_only":
                raw, u = match.groups()
                has_currency = bool(currency) or bool(u)
            elif kind == "keyword":
                cur, raw, u = match.groups()
                has_currency = bool(cur) or bool(re.search(r"\b(budget|spend|pay|cost|price|quote|rs|inr|rupees)\b", match.group(0)))
            else:
                raw, u, cur_word = match.groups()
                has_currency = True
                local_currency = currency or currency_after_word.get(cur_word.lower(), "INR")
            if not has_currency and not u:
                continue
            # Reject phone-number-like or timeline fragments.
            tail = low[match.end() : match.end() + 12]
            if re.match(r"\s*(weeks?|days?|months?|years?|people|users|employees|hours?)\b", tail) and not re.search(r"\b(budget|cost|price|quote|pay|spend|rs|inr)\b", match.group(0)):
                continue
            if re.fullmatch(r"\d{10}", raw.replace(",", "")) and not u:
                continue
            value = to_number(raw, u)
            if value is None:
                continue
            return value, value, local_currency or "INR"
    return None, None, None


def _phrase_bucket(text: str) -> str:
    low = text.lower()
    if low.strip() in {"not fixed", "flexible", "open", "not decided"}:
        return "flexible"
    if any(re.search(p, low) for p in FLEXIBLE_TIMELINE_PATTERNS):
        return "flexible"
    # Numeric durations: <=30 days urgent, 31-90 days near term, >90 days long term.
    m = re.search(
        r"(?:within|in|over\s+the\s+next|by|after|next)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten|a\s+few|few|couple(?:\s+of)?)\s+(days?|weeks?|months?|years?)\b",
        low,
    )
    if m:
        raw, unit = m.group(1), m.group(2)
        if raw in {"a few", "few"}:
            num = 3.0
        elif raw.startswith("couple"):
            num = 2.0
        elif raw in NUMBER_WORDS:
            num = float(NUMBER_WORDS[raw])
        else:
            try:
                num = float(raw)
            except ValueError:
                num = None
        if num is not None:
            days = num * {"day": 1, "week": 7, "month": 30, "year": 365}[unit.rstrip("s")]
            if days <= 30:
                return "urgent"
            if days <= 90:
                return "near_term"
            return "long_term"
    if any(re.search(p, low) for p in LONG_TERM_TIMELINE_PATTERNS):
        return "long_term"
    if any(re.search(p, low) for p in NEAR_TERM_TIMELINE_PATTERNS):
        return "near_term"
    if any(re.search(p, low) for p in URGENT_TIMELINE_PATTERNS):
        return "urgent"
    return "unknown"


def extract_timeline(message: str) -> str | None:
    text = neutralise_for_extraction(message) or ""
    low = text.lower()
    # Romanised Hindi/Urdu duration phrases used in Hinglish enquiries.
    hinglish = re.search(r"\b(\d+|ek|do|teen|char|paanch|1|2|3|4|5)\s+(din|hafte|hafta|haftey|mahine|mahina|mahiney|saal)\b", low)
    if hinglish:
        raw, unit_word = hinglish.group(1), hinglish.group(2)
        word_numbers = {"ek": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5}
        try:
            num = int(raw)
        except ValueError:
            num = word_numbers.get(raw, 1)
        if unit_word == "din":
            return f"within {num} day" + ("s" if num != 1 else "")
        if unit_word in {"hafte", "hafta", "haftey"}:
            return f"within {num} week" + ("s" if num != 1 else "")
        if unit_word in {"mahine", "mahina", "mahiney"}:
            return f"within {num} month" + ("s" if num != 1 else "")
        return f"within {num} year" + ("s" if num != 1 else "")
    explicit = re.search(
        r"\b((?:within|in|over\s+the\s+next|by|after)\s+(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|a\s+few|few|couple(?:\s+of)?)\s+(?:days?|weeks?|months?|years?)|next\s+(?:week|month|quarter|year)|this\s+(?:week|month)|asap|as\s+soon\s+as\s+possible|immediately|right\s+away|urgent(?:ly)?|jaldi|turant|no\s+rush|not\s+urgent|someday|[2-6][\s-]+months?|timeline\s+is\s+flexible|flexible\s+timeline|no\s+(?:specific\s+)?(?:timeline|deadline)|next\s+financial\s+year)\b",
        low,
    )
    if explicit:
        phrase = explicit.group(1).strip()
        if phrase in {"urgent", "urgently", "asap", "immediately", "right away", "jaldi", "turant"}:
            return phrase
        if phrase == "next month":
            return "next month"
        return phrase
    # A flexible/unknown statement without one of the exact forms above.
    for pattern in FLEXIBLE_TIMELINE_PATTERNS:
        if re.search(pattern, low):
            return "not fixed"
    return None


def timeline_bucket(timeline: str | None) -> str:
    if not timeline:
        return "unknown"
    return _phrase_bucket(timeline)


def extract_decision_maker(message: str) -> bool | None:
    text = neutralise_for_extraction(message) or ""
    low = text.lower()
    # Non-decision cues win when both appear ("I am a developer and need to ask my founder").
    non = any(re.search(p, low) for p in NON_DECISION_MAKER_PATTERNS)
    yes = any(re.search(p, low) for p in FOUNDER_ROLE_PATTERNS)
    if yes and re.search(r"\bneed\s+to\s+(ask|check|consult|discuss|confirm)\b", low):
        return False
    if non:
        return False
    if yes:
        return True
    return None


def extract_purchase_intent(message: str) -> str:
    text = neutralise_for_extraction(message) or ""
    low = text.lower()
    if not low.strip():
        return "low"
    if any(re.search(p, low) for p in OUT_OF_SCOPE_PATTERNS):
        return "low"
    # Explicit low-intent phrases win over accidental matches such as "not looking to buy"
    # containing the substring pattern "looking to buy".
    if any(re.search(p, low) for p in LOW_INTENT_PATTERNS):
        return "low"
    need = extract_need(text)
    if any(re.search(p, low) for p in HIGH_INTENT_PATTERNS):
        return "high"
    bmin, bmax, _ = extract_budget(text)
    bucket = timeline_bucket(extract_timeline(text))
    if need and bmin is not None and bucket in {"urgent", "near_term"}:
        return "high"
    if need:
        return "medium"
    if any(re.search(p, low) for p in MEDIUM_INTENT_PATTERNS):
        return "medium"
    return "low"


def extract_name(message: str) -> str | None:
    text = neutralise_for_extraction(message) or ""
    patterns = [
        r"\b(?:my\s+name\s+is|name\s*[:\-]\s*|i\s+am|i'?m|this\s+is|mera\s+naam|naam\s+hai)\s+([A-Za-z][A-Za-z'.-]+(?:\s+[A-Za-z][A-Za-z'.-]+){0,2})",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            words = match.group(1).split()
            cleaned: list[str] = []
            for word in words:
                if word.lower().strip(".,") in STOP_NAME_WORDS:
                    break
                cleaned.append(word)
                if len(cleaned) == 3:
                    break
            if cleaned:
                candidate = _title_clean(" ".join(cleaned))
                if candidate and candidate.lower() not in STOP_NAME_WORDS:
                    return candidate
    # Greeting signature: "Hi, Rahul Sharma here from TechNova"
    m = re.search(r"^\s*(?:hi|hello|hey)[,!.\s]+([A-Za-z][A-Za-z'.-]+(?:\s+[A-Za-z][A-Za-z'.-]+){0,2})\s+(?:here|this\s+side)\b", text, flags=re.IGNORECASE)
    if m:
        return _title_clean(m.group(1))
    return None


def extract_company(message: str) -> str | None:
    text = neutralise_for_extraction(message) or ""
    patterns = [
        r"\b(?:company\s*(?:is|name\s*is|:)?|from|works?\s+at|working\s+at|founder\s+of|co[\s-]?founder\s+of|ceo\s+of|cto\s+of|owner\s+of|director\s+of|at)\s+([A-Z][A-Za-z0-9&.\-]*(?:\s+[A-Z][A-Za-z0-9&.\-]*){0,3})",
        r"\b(?:we\s+are|we're|i\s+run|i\s+own)\s+([A-Z][A-Za-z0-9&.\-]*(?:\s+[A-Z][A-Za-z0-9&.\-]*){0,3})",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, text):
            words = match.group(1).split()
            cleaned: list[str] = []
            for word in words:
                token = word.strip(".,")
                if token.lower() in STOP_COMPANY_WORDS:
                    break
                cleaned.append(token)
                if len(cleaned) == 3:
                    break
            if cleaned:
                return _title_clean(" ".join(cleaned))
    return None


def extract_location(message: str) -> str | None:
    text = neutralise_for_extraction(message) or ""
    m = re.search(r"\b(?:based\s+in|located\s+in|we\s+are\s+in|i\s+am\s+in|from)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)(?:\s*,|\s*\.|\s*$|\s+and\b)", text)
    if m and m.group(1).lower() not in STOP_COMPANY_WORDS:
        return m.group(1)
    return None


def extract_language(message: str, explicit: str | None = None) -> str:
    if explicit:
        return explicit
    text = message or ""
    if re.search(r"[\u0900-\u097F]", text):
        return "Hindi"
    low = text.lower()
    tokens = set(re.findall(r"[a-z]+", low))
    hinglish = {"hai", "hain", "chahiye", "chahie", "kya", "aap", "mera", "meri", "hamara", "hamari", "karna", "karo", "kar", "jaldi", "zaroorat", "chahte", "nahi", "nahin", "mein", "ho", "sakte", "batao", "kitna", "ka", "ki", "ke", "se", "bhai", "sir", "ji", "hoga", "lagega", "bana", "banwana", "dedo", "dijiye", "puchhna", "poochhna", "mera", "naam"}
    marathi = {"mala", "pahije", "kiti", "ahe", "karun", "deu", "tumhi", "baddal", "madhe", "aahe", "havi", "lagel"}
    tamil = {"enakku", "venum", "evvalavu", "panunga", "naan", "orU", "oru", "kaattunga", "venum"}
    if len(tokens & marathi) >= 2:
        return "Marathi"
    if len(tokens & tamil) >= 2:
        return "Tamil"
    if len(tokens & hinglish) >= 2:
        return "Hinglish"
    return "English"


def deterministic_extract(message: str, seed: dict[str, Any] | None = None) -> dict[str, Any]:
    """Full fallback extraction. Payload contact fields win over message guesses."""
    seed = seed or {}
    text = message or ""
    need = extract_need(text)
    bmin, bmax, currency = extract_budget(text)
    timeline = extract_timeline(text)
    decision_maker = extract_decision_maker(text)
    intent = extract_purchase_intent(text)
    name = seed.get("name") or extract_name(text)
    company = seed.get("company") or extract_company(text)
    email = seed.get("email") or None
    if not email:
        m = EMAIL_RE.search(text)
        email = m.group(0).lower() if m else None
    phone = seed.get("phone") or None
    if not phone:
        m = PHONE_RE.search(text)
        phone = re.sub(r"\D", "", m.group(0)) if m else None
    location = seed.get("location") or extract_location(text)
    language = extract_language(text, seed.get("language"))
    missing: list[str] = []
    if not need:
        missing.append("need")
    if bmin is None:
        missing.append("budget")
    if not timeline:
        missing.append("timeline")
    if decision_maker is None:
        missing.append("decision_maker")
    if not email and not phone:
        missing.append("contact")
    evidence: list[str] = []
    if need:
        evidence.append(f"Customer stated a requirement: {need}.")
    if bmin is not None and bmax is not None:
        evidence.append(f"Customer stated an explicit budget of {bmin:g}–{bmax:g} {currency or 'INR'}.")
    if timeline:
        evidence.append(f"Customer stated the timeline: {timeline}.")
    if decision_maker is True:
        evidence.append("Customer stated that they hold decision-making authority.")
    elif decision_maker is False:
        evidence.append("Customer stated that they are not the final decision-maker.")
    if intent == "high":
        evidence.append("Customer used explicit buying or start-ready language.")
    elif intent == "medium":
        evidence.append("Customer expressed interest without a firm commitment to start.")
    return {
        "name": name,
        "email": email,
        "phone": phone,
        "company": company,
        "location": location,
        "need": need,
        "budget_min": bmin,
        "budget_max": bmax,
        "currency": currency,
        "timeline": timeline,
        "decision_maker": decision_maker,
        "purchase_intent": intent,
        "missing_fields": missing,
        "language": language,
        "evidence": evidence,
    }

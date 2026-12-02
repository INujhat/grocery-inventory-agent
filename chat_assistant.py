"""Rule-based grocery chat assistant.

The public API is handle_message(). It returns a ChatReply dictionary with the keys
"reply", "action" and "changed". When a request is unclear, the assistant asks
instead of guessing, and leaves the inventory unchanged.

If it asks which item was meant, the reply also has a "pending" key. Pass that value
back with the next message so that "yes" or an item name completes the request.
"""

import re
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Optional

import inventory

MAX_MESSAGE_LENGTH = 300
MAX_QUANTITY = inventory.MAX_QUANTITY
MAX_NAME_LENGTH = inventory.MAX_NAME_LENGTH
REMINDER_DAYS = 3

HELP_TEXT = (
    "You can say things like:\n"
    "- Do I have milk?\n"
    "- Add 2 cartons of milk\n"
    "- I used 1 carton of milk\n"
    "- Remove milk\n"
    "- Milk expires Dec 5\n"
    "- What's expiring soon?\n"
    "- Set eggs to 6\n"
    "- Undo\n"
    "- List my inventory"
)

ALL = "all"
UNCLEAR = "unclear"
INVALID = "invalid"
FRACTION = "fraction"  # a share of what is in stock, as in "half the milk"

_FRACTIONS = {"half": 0.5, "a quarter": 0.25, "a third": 1 / 3}
_SHARE = "(?P<share>" + "|".join(_FRACTIONS) + ")"


@dataclass
class Intent:
    action: str
    name: str = ""
    quantity: Optional[float] = None
    unit: Optional[str] = None
    amount: Optional[str] = None  # ALL, UNCLEAR, INVALID or FRACTION
    problem: Optional[str] = None  # "negation" or "question" for unknown intents
    expires: Optional[str] = None  # YYYY-MM-DD, or "" to clear the date
    days: int = REMINDER_DAYS  # how far ahead "expiring" looks
    which: Optional[str] = None  # "latest", "oldest" or "all" purchases


_NUMBER_WORDS = {
    word: value
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
}

_TENS = {
    word: value * 10
    for value, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2
    )
}

_UNITS = (
    "cartons?|bottles?|cans?|boxes|box|bags?|packs?|packets?|packages?|jars?|loaf|loaves|"
    "lbs?|pounds?|oz|ounces?|kgs?|kilos?|kilograms?|grams?|g|liters?|litres?|l|ml|"
    "gallons?|cups?|bunch|bunches|heads?|pieces?|containers?|tubs?|sticks?|slices?"
)

# Units that mean "one of the things on the shelf", so they can match an item that was
# saved without a unit (receipts often have none). Weights and slices cannot.
_CONTAINER_UNITS = {
    "carton", "bottle", "can", "box", "bag", "pack", "packet", "package", "jar", "loaf",
    "container", "tub", "bunch", "head",
}
_INVARIANT_UNITS = {"lb", "oz", "kg", "g", "ml"}
# Size of each unit in grams or millilitres, for units that can be converted.
_MEASURES = (
    {"g": 1.0, "kg": 1000.0, "oz": 28.349523, "lb": 453.59237},
    {"ml": 1.0, "liter": 1000.0, "cup": 236.588237, "gallon": 3785.411784},
)
_UNIT_PLURALS = {"box": "boxes", "loaf": "loaves", "bunch": "bunches"}

# Single items whose names would otherwise look like a list of two.
_COMPOUND_NAMES = ("half and half", "mac and cheese", "macaroni and cheese",
                   "salt and vinegar chips", "sweet and sour sauce")

_VAGUE_NAMES = {"", "it", "that", "this", "them", "those", "these", "something",
                "anything", "everything", "stuff", "item", "items", "inventory", "all"}

_GREETING = re.compile(r"^(?:hey|hi|hello|ok|okay|so|also|and)\b[ ,]*(?=\S)")
_POLITE = re.compile(r"^(?:(?:can|could|would|will) you |please |pls )+")
_LOCATION = re.compile(
    r" (?:in|into|to|from|on|off) (?:(?:my|the|our) )?"
    r"(?:inventory|pantry|fridge|refrigerator|freezer|kitchen|list|shopping list|stock)$"
)
_TRAILING = re.compile(
    r" (?:left|today|yesterday|tonight|this morning|too|as well|now|"
    r"for (?:breakfast|lunch|dinner))$"
)

_HELP = re.compile(
    r"^(?:help(?: me)?|hi|hello|hey|commands|what can (?:you|i) (?:do|say|ask)|"
    r"how (?:does this work|do i use (?:this|you)))$"
)
_LIST = (
    re.compile(
        r"^(?:list|show(?: me)?|display)(?: all)?(?: of)?(?: (?:the|my|our))?"
        r"(?: (?:items|inventory|groceries|pantry|fridge|food|stock|everything))?$"
    ),
    re.compile(r"^(?:what|how much|how many) (?:do|did) (?:i|we) (?:still )?have(?: left)?$"),
    re.compile(r"^what(?:'s| is) (?:in (?:(?:my|the|our) )?(?:inventory|pantry|fridge|kitchen)|left)$"),
    re.compile(r"^(?:(?:my|the) )?(?:inventory|groceries)$"),
)
_QUERY = (
    re.compile(
        r"^(?:do (?:i|we) (?:still )?have|have (?:i|we) got|is there|are there)"
        r" (?P<rest>.+)$"
    ),
    re.compile(
        r"^how (?:much|many) (?P<rest>.+?)"
        r"(?: (?:do|does) (?:i|we) (?:still )?have(?: left)?| (?:is|are) there(?: left)?|"
        r" (?:is|are) left| have (?:i|we) got(?: left)?| (?:i|we) have(?: left)?)?$"
    ),
    re.compile(r"^check(?: (?:for|on))? (?P<rest>.+)$"),
)
_SUBJECT = r"^(?:(?:i|we) (?:have )?(?:just )?)?"
_ADD = re.compile(
    _SUBJECT + r"(?:add|added|bought|purchased|picked up|restocked|restock|"
    r"got(?= (?:\d|a |an |some |more |another |half |(?:" + "|".join(_NUMBER_WORDS) + r") |"
    r"(?:" + "|".join(_TENS) + r")\b)))\b(?P<rest>.*)$"
)
_USE = re.compile(
    _SUBJECT + r"(?P<verb>used up|use up|used|use|ate|eat|drank|drink|consumed|consume|"
    r"finished off|finish off|finished|finish|ran out of|cooked)\b(?P<rest>.*)$"
)
_OUT_OF = re.compile(r"^(?:(?:i am|i'm|we are|we're) )?(?:all )?out of (?P<rest>.+)$")
# "half the milk is gone", "the milk is half used" and "half used milk"
_PARTLY_USED = (
    re.compile("^" + _SHARE + r"(?: of)? (?:the|my|our) (?P<item>.+?) (?:is|are|has been|"
               r"have been) (?:used(?: up)?|gone|finished)$"),
    re.compile(r"^(?:(?:the|my|our) )?(?P<item>.+?) (?:is|are) " + _SHARE
               + r" (?:used|gone|finished|empty)$"),
    re.compile("^" + _SHARE + r"[ -]used (?P<item>.+)$"),
)
_REMOVE = re.compile(
    _SUBJECT + r"(?:remove|removed|delete|deleted|discard|discarded|get rid of|got rid of|"
    r"throw out|throw away|threw out|threw away|toss out|tossed out|tossed|toss|"
    r"(?P<split>throw|threw))\b(?P<rest>.*)$"
)
_NEGATION = re.compile(
    r"\b(?:not|never|don't|dont|didn't|didnt|haven't|havent|won't|wont|no longer)\b"
)


_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH = (
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_DAY = r"(?P<day>\d{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(?:,? (?P<year>\d{4}))?"
_CALENDAR_DATES = (
    re.compile("^" + _MONTH + " " + _DAY + _YEAR + "$"),
    re.compile("^" + _DAY + "(?: of)? " + _MONTH + _YEAR + "$"),
    re.compile(r"^(?P<month>\d{1,2})/(?P<day>\d{1,2})(?:/(?P<year>\d{4}))?$"),
    re.compile(r"^(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})$"),
)

_EXPIRING = re.compile(
    r"^(?:what|what's|which|anything|is anything|show|list|do i have)\b.*\bexpir\w*"
    r"(?: soon| today| tomorrow| this week| items?| food)?$"
)
_WHEN_EXPIRES = (
    re.compile(r"^when (?:does|do|will|is|are) (?:(?:my|the) )?(?P<item>.+?) "
               r"(?:expir\w*|go(?:ing)? bad)$"),
    re.compile(r"^(?:what is |what's )?(?:the )?expiry(?: date)? (?:of|for) "
               r"(?:(?:my|the) )?(?P<item>.+)$"),
)
_CLEAR_EXPIRY = re.compile(
    r"^(?:remove|clear|delete) (?:the )?expiry(?: date)? (?:of|for|from|on) "
    r"(?:(?:my|the) )?(?P<item>.+)$"
)
_SET_EXPIRY = (
    # "the second yogurt I bought has expiry date 7 days later"
    re.compile(r"^(?:(?:my|the) )?(?P<item>.+?)(?: (?:that )?(?:i|we) (?:just )?bought)? has "
               r"(?:an? )?(?:expiry|expiration)(?: date)?(?: of)? (?P<date>.+)$"),
    re.compile(r"^(?:the )?expiry(?: date)? (?:of|for) (?:(?:my|the) )?(?P<item>.+?) is "
               r"(?P<date>.+)$"),
    re.compile(r"^(?:(?:my|the) )?(?P<item>.+?)(?:'s)? expiry(?: date)? is (?P<date>.+)$"),
    re.compile(r"^set (?:the )?expiry(?: date)? (?:of|for) (?:(?:my|the) )?(?P<item>.+?) "
               r"(?:to|as) (?P<date>.+)$"),
    re.compile(r"^(?:(?:my|the) )?(?P<item>.+?) (?:expires?|will expire|is expiring|"
               r"expired|goes bad)(?: on)? (?P<date>.+)$"),
)
# "add milk that expires tomorrow"
_ADD_EXPIRY = re.compile(
    r",? (?:(?:that|which) )?(?:expires?|expiring|expiry(?: date)?)(?: on)? (?P<date>.+)$"
)


_UNDO = re.compile(r"^(?:undo|revert)(?: that| it| (?:the )?last(?: change| action| one)?)?$")
_MISTAKE = re.compile(r"^(?:oops\b.*|that was (?:wrong|a mistake))$")
_THANKS = re.compile(r"^(?:thanks|thank you|thx|cheers|great|cool|nice)(?: so much| a lot)?$")
_OUT_LIST = re.compile(
    r"^(?:what (?:do|should) (?:i|we) (?:need to )?buy|what (?:am i|are we) out of|"
    r"what(?:'s| is) out of stock|what (?:have|did) (?:i|we) r[ua]n out of)$"
)
_USE_FIRST = re.compile(
    r"^(?:what (?:should|do) (?:i|we) (?:need to )?(?:use|eat|cook)(?: up)? first|"
    r"what(?:'s| is) going bad(?: soon| first)?)$"
)
_STILL_GOOD = re.compile(
    r"^(?:is|are) (?:(?:my|the) )?(?P<item>.+?) (?:still )?(?:good|fresh|ok|okay|safe)"
    r"(?: to (?:eat|drink|use))?$"
)
_DROP_EXPIRED = re.compile(
    r"^(?:throw (?:away|out)|remove|delete|discard|clear|toss)(?: out)?(?: all)?(?: of)?"
    r"(?: (?:the|my))? expired(?: food| items?| stuff| groceries)?$"
)
_LOOK_UP = (
    re.compile(r"^(?:show(?: me)?|any|find|search for|look for) (?P<rest>.+)$"),
    re.compile(r"^(?:i am|i'm|we are|we're) (?:running )?low on (?P<rest>.+)$"),
)
_SET_TO = re.compile(
    r"^(?:set|change|update|correct)(?: the)?(?: quantity| amount| count)?(?: of)?"
    r"(?: (?:my|the))? (?P<item>.+?)(?: quantity| count)? (?:to|=) (?P<amount>.+)$"
)
_COUNT_IS = re.compile(
    r"^(?:(?:(?:i|we) (?:only |now )?have|there (?:is|are))(?: only)? |only )"
    r"(?P<rest>(?:no|\d[\d./]*|" + "|".join(_NUMBER_WORDS) + r"|a dozen|half an?)\b.+?)"
    r"(?: left| now| remaining)?$"
)
_SEPARATORS = r"\s*(?:,\s*(?:and\s+)?|&|\+|\band\b|\bplus\b|\bor\b)\s*"
_VERBS = r"^(?:add|buy|bought|use|used|remove|delete|set|throw|ate|drank|finished)\b"


def _set_intent(item, amount):
    """Intent to correct an item's quantity to the stated amount."""
    if amount in ("zero", "none", "nothing", "0"):
        return _parse_item("set", "0 " + item)
    counted = _parse_item("set", amount + " " + item)
    if counted.quantity is None:
        counted.amount = INVALID
    return counted


def _today():
    return date.today()


def parse_date(text):
    """Read a date such as "tomorrow", "in 3 days" or "Dec 5". Return None if unclear."""
    text = text.strip(" .")
    today = _today()
    if text in ("today", "tomorrow", "yesterday"):
        return today + timedelta(days={"today": 0, "tomorrow": 1, "yesterday": -1}[text])
    match = re.match(
        r"^(?:(?:in|after) (\w+) (day|week)s?(?: later| from now| from today)?|"
        r"(\w+) (day|week)s? (?:later|from now|from today))$", text)
    if match:
        word = match.group(1) or match.group(3)
        period = match.group(2) or match.group(4)
        count = 1 if word in ("a", "one") else _NUMBER_WORDS.get(word)
        if count is None and word.isdigit() and len(word) <= 4:
            count = int(word)
        if count is None:
            return None
        return today + timedelta(days=count * (7 if period == "week" else 1))
    for pattern in _CALENDAR_DATES:
        match = pattern.match(text)
        if not match:
            continue
        month = match.group("month")
        month = int(month) if month.isdigit() else _MONTHS.index(month[:3]) + 1
        year = match.group("year")
        try:
            result = date(int(year or today.year), month, int(match.group("day")))
            # Without a year, a date long past means next year ("Jan 5" said in December).
            if not year and (today - result).days > 180:
                result = result.replace(year=today.year + 1)
        except ValueError:
            return None
        return result
    return None


def _date_text(day):
    return "{} {}, {}".format(_MONTHS[day.month - 1].title(), day.day, day.year)


def expiry_text(expires_on):
    """Describe a stored expiry date in words, for example "expires in 2 days"."""
    day = date.fromisoformat(expires_on)
    left = (day - _today()).days
    if left < 0:
        return "expired {} day{} ago".format(-left, "" if left == -1 else "s")
    if left == 0:
        return "expires today"
    if left == 1:
        return "expires tomorrow"
    if left <= 7:
        return "expires in {} days".format(left)
    return "expires " + _date_text(day)


def _expiry_intent(item, when):
    """Intent to set (when is text) or clear (when is None) an item's expiry date."""
    intent = _parse_item("expiry", item)
    if when is None:
        intent.expires = ""
        return intent
    day = parse_date(when)
    if day is None:
        intent.amount = INVALID
    else:
        intent.expires = day.isoformat()
    return intent


def _clean(message):
    text = " ".join(message.lower().replace("’", "'").split())
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)
    text = text.replace("i've", "i have").replace("we've", "we have")
    return text.strip(" .!?")


def _strip_suffixes(text):
    while True:
        shorter = _TRAILING.sub("", _LOCATION.sub("", text)).strip(" ,")
        if shorter == text:
            return text
        text = shorter


def _parse_number(text):
    """Split a leading quantity off text. Return (value, remainder); value may be None."""
    match = re.match(
        r"^(?:(\d+) )?(\d+)/(\d+)(?= |$)|^(\d+(?:\.\d+)?|\.\d+)"
        r"(?=$| |x |(?:" + _UNITS + r")\b)",
        text,
    )
    if match:
        whole, top, bottom, plain = match.groups()
        if plain is not None:
            value = float(plain)
        elif float(bottom) == 0:
            return INVALID, text[match.end():].strip()
        else:
            value = float(whole or 0) + float(top) / float(bottom)
        return value, re.sub(r"^x ", "", text[match.end():].strip())
    for pattern, value in (
        (r"(?:another|one more)", 1),
        (r"a half(?= dozen\b)", 0.5),
        (r"(?:a )?couple(?: of)?", 2),
        (r"a pair of", 2),
        (r"half(?: of)?(?: an?)?", 0.5),
        (r"a(?= dozen\b)", 1),
        (r"an?", 1),
    ):
        match = re.match(r"^(?:" + pattern + r")(?= |$)", text)
        if match:
            return float(value), text[match.end():].strip()
    first, _, remainder = text.partition(" ")
    tens, _, unit_digit = first.partition("-")
    if tens in _TENS:
        value = _TENS[tens]
        if not unit_digit:
            second, _, after = remainder.partition(" ")
            if 0 < _NUMBER_WORDS.get(second, 0) < 10:
                return float(value + _NUMBER_WORDS[second]), after
            return float(value), remainder
        if 0 < _NUMBER_WORDS.get(unit_digit, 0) < 10:
            return float(value + _NUMBER_WORDS[unit_digit]), remainder
    if first in _NUMBER_WORDS:
        return float(_NUMBER_WORDS[first]), remainder
    return None, text


def _parse_item(action, phrase):
    """Turn the words after the verb into an Intent with quantity, unit and name."""
    text = _strip_suffixes(phrase.strip(" ,"))
    quantity = amount = unit = None

    # "half the milk" is a share of the stock; "half a carton" is a counted amount.
    share = re.match("^" + _SHARE + r"(?: of)? (?:the|my|our) ", text)
    if share:
        text = text[share.end():]
        part = _FRACTIONS[share.group("share")]
        counted = re.match(r"^(" + _UNITS + r") of (.+)$", text)
        if counted:
            unit = inventory.normalize_unit(counted.group(1))
            return Intent(action, _strip_suffixes(counted.group(2)), part, unit)
        return Intent(action, _strip_suffixes(text), part, None, FRACTION)

    if not text.startswith(_COMPOUND_NAMES):
        if re.match(r"^-\s*\d", text):
            amount, text = INVALID, re.sub(r"^-\s*[\d./]+", "", text).strip()
        elif re.match(r"^(?:all(?! but\b)|everything|(?:the )?last(?: of)?)\b", text):
            amount = ALL
            text = re.sub(r"^(?:all|everything|(?:the )?last(?: of)?)\b", "", text).strip()
        else:
            vague = re.match(
                r"^(?:some more|some|a few|few|a bit|a little|a lot|lots|several|more|"
                r"part|most|the rest|half of the|half the)(?= |$)",
                text,
            )
            if vague:
                amount, text = UNCLEAR, text[vague.end():].strip()
            else:
                quantity, text = _parse_number(text)
                if quantity == INVALID:
                    quantity, amount = None, INVALID

    if quantity is not None:
        extra_half = re.match(r"^and a half\b", text)
        if extra_half:
            quantity, text = quantity + 0.5, text[extra_half.end():].strip()
        dozen = re.match(r"^dozen\b", text)
        if dozen:
            quantity, text = quantity * 12, text[dozen.end():].strip()
    elif amount is None and re.match(r"^dozen\b", text):
        quantity, text = 12.0, text[len("dozen"):].strip()

    filler = r"^(?:(?:of|the|my|our|more|extra|any|some|enough|a|an) )+"
    text = re.sub(filler, "", text + " ").strip()

    # A unit counts only after a quantity or before "of", so "can opener" stays a name.
    match = re.match(r"^(" + _UNITS + r")\b(?P<of> of\b)?(?P<name>.*)$", text)
    if match and (quantity is not None or amount is not None or match.group("of")):
        unit = inventory.normalize_unit(match.group(1))
        text = re.sub(filler, "", match.group("name").strip() + " ").strip()

    name = _strip_suffixes(text)
    if name in ("of", "the", "my", "any"):
        name = ""
    return Intent(action, name, quantity, unit, amount)


def parse_intent(message):
    """Classify a message without touching the inventory."""
    if message.strip() and not message.strip(" ?"):
        return Intent("help")
    text = _clean(message)
    if _HELP.match(text):
        return Intent("help")
    text = _GREETING.sub("", text)
    polite = bool(_POLITE.match(text))
    text = _POLITE.sub("", text)
    text = re.sub(r" (?:please|pls|thanks|thank you)$", "", text).strip(" ,")

    if _HELP.match(text):
        return Intent("help")
    if _UNDO.match(text):
        asked = message.strip().endswith("?") and not polite
        return Intent("mistake" if asked else "undo")
    if _MISTAKE.match(text):
        return Intent("mistake")
    if _THANKS.match(text):
        return Intent("thanks")
    if _OUT_LIST.match(text):
        return Intent("out")
    if _USE_FIRST.match(text):
        return Intent("expiring", days=36500)
    if _DROP_EXPIRED.match(text):
        if message.strip().endswith("?") and not polite:
            return Intent("unknown", problem="question")
        return Intent("expired")
    still = _STILL_GOOD.match(text)
    if still:
        return _parse_item("when", still.group("item"))
    if _EXPIRING.match(text):
        days = 7 if text.endswith("week") else REMINDER_DAYS
        return Intent("expiring", days=days)
    without_left = _strip_suffixes(text)
    if any(p.match(text) or p.match(without_left) for p in _LIST):
        return Intent("list")
    for pattern in _QUERY + _LOOK_UP:
        match = pattern.match(text)
        if match:
            # "enough eggs for 2 people" asks about eggs.
            intent = _parse_item("query", re.sub(r" for .+$", "", match.group("rest")))
            if intent.name in ("anything", "everything", "items"):
                return Intent("list")
            return intent

    for pattern in _WHEN_EXPIRES:
        match = pattern.match(text)
        # "the expiry date of milk is Dec 6" sets a date rather than asking for one.
        if match and not any(p.match(text) for p in _SET_EXPIRY[:2]):
            return _parse_item("when", match.group("item"))

    matched = None
    clear = _CLEAR_EXPIRY.match(text)
    dated = None
    if not (_ADD.match(text) or _USE.match(text) or _REMOVE.match(text)):
        dated = next(filter(None, (p.match(text) for p in _SET_EXPIRY)), None)
    out_of = _OUT_OF.match(text)
    partly = next(filter(None, (p.match(text) for p in _PARTLY_USED)), None)
    set_to = _SET_TO.match(text)
    counted = _COUNT_IS.match(text)
    if not clear and not dated and set_to:
        matched = _set_intent(set_to.group("item"), set_to.group("amount"))
    elif not clear and not dated and counted:
        rest = counted.group("rest")
        matched = (_set_intent(rest[3:], "0") if rest.startswith("no ")
                   else _parse_item("set", rest))
    elif clear:
        matched = _expiry_intent(clear.group("item"), None)
    elif dated:
        matched = _expiry_intent(dated.group("item"), dated.group("date"))
    elif partly:
        matched = Intent(
            "use", partly.group("item"), _FRACTIONS[partly.group("share")], amount=FRACTION
        )
    elif out_of:
        matched = _parse_item("use", out_of.group("rest"))
        matched.amount = ALL
    elif _ADD.match(text):
        rest = _ADD.match(text).group("rest")
        expiry = _ADD_EXPIRY.search(rest)
        matched = _parse_item("add", rest[: expiry.start()] if expiry else rest)
        if expiry:
            day = parse_date(expiry.group("date"))
            if day is None:
                matched.action, matched.amount = "expiry", INVALID
            else:
                matched.expires = day.isoformat()
    elif _USE.match(text):
        match = _USE.match(text)
        matched = _parse_item("use", match.group("rest"))
        uses_all = match.group("verb").endswith(("up", "off", "finish", "finished", "out of"))
        if uses_all and matched.quantity is None and matched.amount is None:
            matched.amount = ALL
    elif _REMOVE.match(text):
        match = _REMOVE.match(text)
        rest = _strip_suffixes(match.group("rest").strip())
        # "throw the milk away" counts; a bare "throw" does not.
        separated = re.search(r" (?:away|out)$", rest)
        if separated or not match.group("split"):
            matched = _parse_item("remove", re.sub(r" (?:away|out)$", "", rest))

    if matched is None:
        return Intent("unknown")
    if _NEGATION.search(text):
        return Intent("unknown", problem="negation")
    if message.strip().endswith("?") and not polite:
        return Intent("unknown", problem="question")
    return matched


def _number_text(value):
    """Show a quantity with at most 2 decimals (1.37, not 1.367914), unless that hides it."""
    text = "{:.2f}".format(value).rstrip("0").rstrip(".")
    if value > 0 and float(text) == 0:
        text = "{:.6f}".format(value).rstrip("0").rstrip(".")
    return text


def _amount_text(quantity, unit):
    text = _number_text(quantity)
    if unit is None or not any(character.isalpha() for character in unit):
        return text
    if quantity > 1 and unit not in _INVARIANT_UNITS:
        unit = _UNIT_PLURALS.get(unit, unit + "s")
    return "{} {}".format(text, unit)


amount_text = _amount_text  # public name, so the My inventory pop-up shows amounts the same way


def expiry_summary(row):
    """Describe the expiry dates of a row, listing purchases that differ."""
    batches = row.get("batches") or []
    if len({batch["expires_on"] for batch in batches}) <= 1:
        return expiry_text(row["expires_on"]) if row.get("expires_on") else ""
    return ", ".join(
        "{} {}".format(
            _number_text(batch["quantity"]),
            expiry_text(batch["expires_on"]) if batch["expires_on"] else "with no date",
        )
        for batch in batches
    )


def _row_text(row):
    if row["quantity"] == 0:
        return "{}: out of stock".format(row["display_name"])
    text = "{}: {}".format(row["display_name"], _amount_text(row["quantity"], row["unit"]))
    summary = expiry_summary(row)
    if summary:
        text += " ({})".format(summary)
    return text


def _rows_text(rows):
    return "; ".join(_row_text(row) for row in rows)


def _reply(text, action, changed=False):
    return {"reply": text, "action": action, "changed": changed}


def _words(name):
    """Split a stored name into singular words, so receipt text can be searched."""
    parts = re.findall(r"[a-z0-9%']*[a-z][a-z0-9%']*", name)
    return " ".join(inventory.normalize_name(part) for part in parts)


def _lookup(name, db_path):
    """Return (rows with exactly this name, rows whose name contains it)."""
    key = inventory.normalize_name(name)
    exact, similar = [], []
    for row in inventory.list_items(db_path):
        if row["name"] == key:
            exact.append(row)
        elif " {} ".format(key) in " {} ".format(_words(row["name"])):
            similar.append(row)
    return exact, similar


def _convert(quantity, source, target):
    """Convert between units of weight or volume. Return None if they are unrelated."""
    for sizes in _MEASURES:
        if source in sizes and target in sizes:
            return round(quantity * sizes[source] / sizes[target], 6)
    return None


def _match_unit(rows, unit):
    """Return the rows a requested unit can refer to."""
    matches = [row for row in rows if (row["unit"] or "") == unit]
    if not matches and unit in _CONTAINER_UNITS and len(rows) == 1 and rows[0]["unit"] is None:
        return rows
    if not matches:
        related = [row for row in rows if _convert(1, unit, row["unit"]) is not None]
        if len(related) == 1:
            return related
    return matches


def _in_row_unit(intent, row):
    """Express the requested quantity in the unit the item is stored in."""
    if intent.unit and row["unit"] and intent.unit != row["unit"] and intent.quantity is not None:
        converted = _convert(intent.quantity, intent.unit, row["unit"])
        if converted is not None:
            intent.quantity, intent.unit = converted, row["unit"]


def _request_text(intent):
    """Describe what will happen once the user confirms the item."""
    if intent.action == "remove":
        return "remove it"
    if intent.action == "expiry":
        if not intent.expires:
            return "clear its expiry date"
        return "set it to expire " + _date_text(date.fromisoformat(intent.expires))
    if intent.amount == ALL:
        return "mark it as used up"
    if intent.amount == FRACTION:
        share = next(k for k, v in _FRACTIONS.items() if v == intent.quantity)
        return "use {} of it".format(share)
    if intent.quantity is None:
        return "update it"
    return "use {}".format(_amount_text(intent.quantity, intent.unit))


def _ask_which(intent, options, prefix=""):
    """Ask the user to pick a similar item, remembering the request."""
    names = [option["label"] for option in options]
    if len(options) == 1:
        question = "Do you mean {}? I'll {}. (yes / no)".format(
            names[0], _request_text(intent)
        )
    else:
        choices = "\n".join("{}. {}".format(i, n) for i, n in enumerate(names, 1))
        question = "Which one do you mean?\n{}\nReply with a number or name, or 'no'.".format(
            choices
        )
    reply = _reply(prefix + question, intent.action)
    reply["pending"] = {
        "action": intent.action,
        "quantity": intent.quantity,
        "unit": intent.unit,
        "amount": intent.amount,
        "expires": intent.expires,
        "which": intent.which,
        "options": options,
    }
    return reply


def _not_found(intent, similar):
    prefix = "I couldn't find exactly '{}'. Nothing has changed yet.\n".format(intent.name)
    if not similar:
        return _reply(
            "I couldn't find '{}' in your inventory. Nothing changed.".format(intent.name),
            intent.action,
        )
    options = {row["name"]: row["display_name"] for row in similar}
    return _ask_which(
        intent, [{"name": n, "label": label} for n, label in options.items()][:5], prefix
    )


def _which_unit(intent, rows):
    text = "You have {} stored in more than one way: {}. ".format(
        intent.name, _rows_text(rows)
    )
    if any(row["unit"] for row in rows):
        example = next(row["unit"] for row in rows if row["unit"])
        phrase = {
            "remove": "remove the {} of {}", "expiry": "the {} of {} expires tomorrow"
        }.get(intent.action, "I used 1 {} of {}")
        text += "Name the unit, for example '{}', or use the inventory screen.".format(
            phrase.format(example, intent.name)
        )
    return _reply(text + " Nothing changed.", intent.action)


def _query(intent, db_path):
    exact, similar = _lookup(intent.name, db_path)
    if intent.unit:
        matches = _match_unit(exact, intent.unit)
        if exact and not matches:
            return _reply(
                "Not in that unit. You have {}.".format(_rows_text(exact)), "query"
            )
        exact = matches
    in_stock = [row for row in exact if row["quantity"] > 0]
    if in_stock:
        return _reply("Yes. {}.".format(_rows_text(in_stock)), "query")
    others = [row for row in similar if row["quantity"] > 0]
    if exact:
        text = "No, you're out of {}.".format(intent.name)
    elif others:
        text = "I don't see exactly '{}'.".format(intent.name)
    else:
        text = "No, {} isn't in your inventory.".format(intent.name)
    if others:
        text += " You do have {}.".format(_rows_text(others))
    return _reply(text, "query")


def _list(db_path):
    rows = inventory.list_items(db_path)
    if not rows:
        return _reply(
            "Your inventory is empty. Try 'Add 2 eggs' or scan a receipt.", "list"
        )
    lines = "\n".join("- " + _row_text(row) for row in rows)
    return _reply("Here's what you have:\n" + lines, "list")


def _add(intent, db_path):
    if intent.amount is not None:
        exact = _lookup(intent.name, db_path)[0]
        if len(exact) == 1 and intent.amount == UNCLEAR:
            return _ask_amount(intent, exact[0])
        return _reply(
            "How many {} should I add? For example, 'Add 2 {}'.".format(
                intent.name, intent.name
            ),
            "add",
        )
    quantity = 1.0 if intent.quantity is None else intent.quantity
    exact, _ = _lookup(intent.name, db_path)
    unit = intent.unit
    if unit:
        matches = _match_unit(exact, unit)
        if matches:
            _in_row_unit(intent, matches[0])
            quantity = 1.0 if intent.quantity is None else intent.quantity
            unit = matches[0]["unit"]
    elif len(exact) == 1:
        unit = exact[0]["unit"]
    elif exact and not any(row["unit"] is None for row in exact):
        return _which_unit(intent, exact)
    row = inventory.add_item(
        intent.name, quantity, unit, source="chat", db_path=db_path, expires_on=intent.expires
    )
    dated = " It {}.".format(expiry_text(row["expires_on"])) if intent.expires else ""
    return _reply(
        "Added {} to {}. You now have {}.".format(
            _amount_text(quantity, row["unit"]),
            row["display_name"],
            _amount_text(row["quantity"], row["unit"]),
        ) + dated,
        "add",
        True,
    )


def _select_row(intent, db_path):
    """Return (row, None), or (None, reply) when no single row can be chosen."""
    exact, similar = _lookup(intent.name, db_path)
    if not exact:
        return None, _not_found(intent, similar)
    if intent.unit:
        matches = _match_unit(exact, intent.unit)
        if not matches:
            text = "I can't match that unit. You have {}. Nothing changed."
            return None, _reply(text.format(_rows_text(exact)), intent.action)
        return matches[0], None
    if len(exact) == 1:
        return exact[0], None
    # "I used 2 eggs" counts items, so prefer the row without a unit. Never guess for
    # removal or "all", which would discard stock.
    if intent.action == "use" and intent.amount is None:
        for row in exact:
            if row["unit"] is None:
                return row, None
    return None, _which_unit(intent, exact)


def _use(intent, db_path):
    unclear = intent.amount == UNCLEAR or (intent.amount is None and intent.quantity is None)
    if unclear:
        row, problem = _select_row(intent, db_path)
        if problem:
            return problem
        if row["quantity"] > 0:
            return _ask_amount(intent, row)
    row, problem = _select_row(intent, db_path)
    if problem:
        return problem
    if row["quantity"] == 0:
        return _reply(
            "You're already out of {}. Nothing changed.".format(row["display_name"]), "use"
        )
    if intent.amount == FRACTION:
        intent.quantity = round(row["quantity"] * intent.quantity, 6)
    else:
        _in_row_unit(intent, row)
    selector = {"unit": row["unit"] or "", "db_path": db_path}
    if intent.amount == ALL:
        inventory.update_quantity(row["name"], set_to=0, **selector)
        return _reply(
            "Done. You're now out of {}.".format(row["display_name"]), "use", True
        )
    try:
        updated = inventory.update_quantity(row["name"], delta=-intent.quantity, **selector)
    except inventory.InsufficientQuantityError as error:
        return _reply(
            "You only have {} of {}, so I didn't change anything.".format(
                _amount_text(error.row["quantity"], error.row["unit"]), row["display_name"]
            ),
            "use",
        )
    left = (
        "You're now out."
        if updated["quantity"] == 0
        else "You have {} left.".format(_amount_text(updated["quantity"], updated["unit"]))
    )
    return _reply(
        "Used {} from {}. {}".format(
            _amount_text(intent.quantity, updated["unit"]), updated["display_name"], left
        ),
        "use",
        True,
    )


def _remove(intent, db_path):
    if intent.amount == UNCLEAR:
        return _reply(
            "How much {name} should I remove? Say 'Remove {name}' to delete it "
            "completely.".format(name=intent.name),
            "remove",
        )
    row, problem = _select_row(intent, db_path)
    if problem:
        return problem
    inventory.remove_item(row["name"], unit=row["unit"] or "", db_path=db_path)
    return _reply(
        "Removed {} from your inventory.".format(row["display_name"]), "remove", True
    )


def _set(intent, db_path):
    row, problem = _select_row(intent, db_path)
    if problem:
        return problem
    _in_row_unit(intent, row)
    updated = inventory.update_quantity(
        row["name"], set_to=intent.quantity, unit=row["unit"] or "", db_path=db_path
    )
    return _reply(
        "Updated {}: you now have {}. Say 'undo' to reverse it.".format(
            updated["display_name"], _amount_text(updated["quantity"], updated["unit"])
        ),
        "set", True,
    )


def _out(db_path):
    names = [r["display_name"] for r in inventory.list_items(db_path) if r["quantity"] == 0]
    if not names:
        return _reply("Nothing in your inventory is out of stock.", "list")
    return _reply("You're out of: {}.".format(", ".join(names)), "list")


def _set_expiry(intent, db_path):
    # "the new yogurt" means the latest purchase, unless that is the item's name.
    if not _lookup(intent.name, db_path)[0]:
        match = re.match(r"^(\w+) (.+)$", intent.name)
        if match and match.group(1) in _WHICH:
            intent.which, intent.name = _WHICH[match.group(1)], match.group(2)
    row, problem = _select_row(intent, db_path)
    if problem:
        return problem
    if row["quantity"] == 0:
        return _reply(
            "You're out of {}, so there's nothing to date.".format(row["display_name"]),
            "expiry",
        )
    if intent.expires and intent.which is None and len(row["batches"]) > 1:
        return _waiting(
            "You have more than one purchase of {}: {}. Which should get that date: "
            "'new', 'old' or 'all'?".format(row["display_name"], expiry_summary(row)
                                            or _amount_text(row["quantity"], row["unit"])),
            "expiry",
            {"kind": "batch", "name": row["name"], "unit": row["unit"] or "",
             "expires": intent.expires},
        )
    inventory.set_expiry(
        row["name"], intent.expires or None, unit=row["unit"] or "", db_path=db_path,
        which=intent.which or "all",
    )
    if not intent.expires:
        text = "Cleared the expiry date for {}.".format(row["display_name"])
    else:
        day = date.fromisoformat(intent.expires)
        part = {"latest": "the newest ", "oldest": "the oldest "}.get(intent.which, "")
        text = "Saved: {}{} expires {}.".format(part, row["display_name"], _date_text(day))
        if day < _today():
            text += " That date has already passed."
    return _reply(text, "expiry", True)


def _when(intent, db_path):
    exact, similar = _lookup(intent.name, db_path)
    rows = [row for row in exact or similar if row["quantity"] > 0]
    if not rows:
        return _reply("You don't have {} in stock.".format(intent.name), "expiry")
    lines = [
        "{}: {}".format(
            row["display_name"],
            expiry_summary(row) or "no expiry date saved",
        )
        for row in rows
    ]
    return _reply("; ".join(lines) + ".", "expiry")


def _expiring(intent, db_path):
    rows = inventory.expiring_items(intent.days, today=_today(), db_path=db_path)
    if rows:
        lines = "\n".join("- " + _row_text(row) for row in rows)
        return _reply("Check these:\n" + lines, "expiry")
    text = "Nothing with a saved date has expired or expires in the next {} days.".format(
        intent.days
    )
    if intent.days > 365:
        text = "Nothing in stock has a saved expiry date."
    if not any(row["expires_on"] for row in inventory.list_items(db_path)):
        text = "No expiry dates are saved yet. Try 'Milk expires Dec 5'."
    return _reply(text, "expiry")


def _check_item(intent):
    """Return a reply explaining why the item request cannot be acted on, or None."""
    name = intent.name
    if intent.action == "expiry" and intent.amount == INVALID:
        text = "I couldn't read that date. Try 'Dec 5', '12/5' or 'in 3 days'."
    elif name in _VAGUE_NAMES:
        if intent.action == "remove" and intent.amount == ALL:
            text = "I won't clear everything at once. Name one item to remove."
        else:
            text = "Which item do you mean? For example, 'Do I have milk?'"
    elif len(name) > MAX_NAME_LENGTH or not any(c.isalpha() for c in name):
        text = "I couldn't read an item name there. Try 'Add 2 eggs'."
    elif name not in _COMPOUND_NAMES and re.search(r",|&|\+| and | plus | or ", name):
        text = "Please ask about one item at a time."
    elif intent.action == "set" and intent.quantity is None:
        text = "What number should it be? For example, 'Set eggs to 6'."
    elif intent.action != "query" and re.search(
        r"\b(?:but|by|mistake|because|instead|except|for|if|when|tomorrow|later)\b", name
    ):
        text = "I'm not sure which item you mean. Try a short request like 'Add 2 eggs'."
    elif re.search(r" \d+(?:\.\d+)?$", name):
        text = "Put the quantity before the item, for example 'Add 2 eggs'."
    elif intent.amount == FRACTION and intent.action == "add":
        text = "How many should I add? For example, 'Add 2 eggs'."
    elif intent.amount == INVALID or (
        intent.action != "query"
        and intent.quantity is not None
        and not (intent.action == "set" and intent.quantity == 0)
        and not 0.000001 <= intent.quantity <= MAX_QUANTITY
    ):
        text = "The quantity must be more than 0 and at most {}.".format(MAX_QUANTITY)
    else:
        return None
    return _reply(text + (" Nothing changed." if intent.action != "query" else ""),
                  intent.action)


_YES = r"(?:yes|yeah|yep|yup|sure|correct|ok|okay|y)(?: please)?"
_NO = re.compile(r"^(?:no|nope|nah|n|cancel|never ?mind|stop)(?: thanks| thank you)?$")
_USED_IT = re.compile(
    r"^(?:i )?(?:have )?(?:just )?used (?:" + _SHARE + r"(?: of)?(?: it)?|it " +
    _SHARE.replace("share", "after") + r"|(?P<all>all of it|it all|it up|all)|"
    r"(?P<number>\d+(?:\.\d+)?)(?: of it)?)$"
)


def _answer(message, pending):
    """Match a message against a waiting question.

    Return "cancel", "repeat", an Intent to carry out, or None if the message is not
    an answer. Every part of the message must be understood before anything changes.
    """
    text = _clean(message)
    if _NO.match(text):
        return "cancel"
    options = pending["options"]
    yes = re.match("^" + _YES + r"\b[ ,.;!]*", text)
    confirmed = bool(yes)
    if yes:
        text = text[yes.end():]
    parts = [p.strip(" .!?") for p in re.split(r"[.;,!]+\s+", text) if p.strip(" .!?")]
    first = parts[0] if parts else ""
    first = re.sub(r"^(?:(?:it is|it's|its|i mean|i meant) )?(?:the )?", "", first)
    chosen = None
    if not first:
        if confirmed and len(options) == 1:
            chosen = options[0]
    elif first.isdigit() and 0 < int(first) <= len(options):
        chosen = options[int(first) - 1]
    else:
        for option in options:
            if inventory.normalize_name(first) == option["name"]:
                chosen = option
    if chosen is None:
        return "repeat" if confirmed and not first else None

    intent = Intent(
        pending["action"], chosen["name"], pending["quantity"], pending["unit"],
        pending["amount"], expires=pending.get("expires"), which=pending.get("which"),
    )
    for part in parts[1:]:
        match = _USED_IT.match(part)
        if not match or intent.action != "use":
            return "repeat"
        share = match.group("share") or match.group("after")
        if share:
            intent.quantity, intent.amount, intent.unit = _FRACTIONS[share], FRACTION, None
        elif match.group("all"):
            intent.quantity, intent.amount, intent.unit = None, ALL, None
        else:
            intent.quantity, intent.amount = float(match.group("number")), None
    return intent


def _waiting(text, action, pending):
    """A reply that asks a question and remembers what it was about."""
    reply = _reply(text, action)
    reply["pending"] = pending
    return reply


def _ask_amount(intent, row):
    verb = "did you use" if intent.action == "use" else "should I add"
    return _waiting(
        "How much {} {}? For example '1'{}, or 'no' to cancel.".format(
            row["display_name"], verb,
            ", 'half' or 'all'" if intent.action == "use" else " or '2'",
        ),
        intent.action,
        {"kind": "amount", "action": intent.action, "name": row["name"],
         "unit": row["unit"] or "", "expires": intent.expires},
    )


def _read_amount(text, pending):
    """Turn the answer to "How much?" into an Intent, or None if it is not one."""
    text = re.sub(r"^(?:i )?(?:have )?(?:just )?(?:used |added |add |use )?", "", text)
    text = re.sub(r"(?: of)? (?:it|them)$", "", text)
    action = pending["action"]
    intent = Intent(action, pending["name"], expires=pending.get("expires"))
    intent.unit = pending["unit"] or None
    if action == "use" and text in ("all", "everything", "all of it"):
        intent.amount = ALL
    elif action == "use" and text in _FRACTIONS:
        intent.quantity, intent.amount = _FRACTIONS[text], FRACTION
    else:
        quantity, rest = _parse_number(text)
        if quantity is None or quantity == INVALID:
            return None
        unit = re.match(r"^(" + _UNITS + r")\b", rest)
        if unit:
            intent.unit = inventory.normalize_unit(unit.group(1))
            rest = rest[unit.end():]
        rest = re.sub(r"^\s*(?:of )?(?:the )?", "", rest).strip()
        if rest and inventory.normalize_name(rest) != pending["name"]:
            return None
        intent.quantity = quantity
    return intent


def _answer_other(message, pending, db_path):
    """Handle answers to "How much?", "Which purchase?" and yes/no confirmations.

    Return a reply, an Intent to carry out, or None if the message is not an answer.
    """
    text = _clean(message)
    if _NO.match(text):
        return _reply("Okay, I didn't change anything.", "unknown")
    kind = pending["kind"]
    if kind == "amount":
        return _read_amount(text, pending)
    if kind == "batch":
        match = re.match(
            r"^(?:the )?(?P<which>new|newer|newest|latest|second|old|older|oldest|first|all|"
            r"both)(?: one| ones| of them)?$", text)
        if not match:
            return None
        return Intent(
            "expiry", pending["name"], unit=pending["unit"] or None,
            expires=pending["expires"], which=_WHICH[match.group("which")],
        )
    if not re.match("^" + _YES + "$", text):
        return None
    if pending["do"] == "undo":
        return Intent("undo")
    if pending["do"] == "expired":
        names = inventory.remove_expired(today=_today(), db_path=db_path)
        if not names:
            return _reply("There was nothing expired to remove.", "remove")
        return _reply(
            "Removed the expired {}. Say 'undo' to bring it back.".format(", ".join(names)),
            "remove", True,
        )
    inventory.apply_changes(pending["changes"], db_path=db_path)
    return _reply("Done: {}. Say 'undo' to reverse it.".format(pending["summary"]),
                  pending["action"], True)


_WHICH = {
    "new": "latest", "newer": "latest", "newest": "latest", "latest": "latest",
    "second": "latest", "old": "oldest", "older": "oldest", "oldest": "oldest",
    "first": "oldest", "all": "all", "both": "all",
}


def _undo(db_path):
    try:
        description = inventory.undo_last(db_path)
    except inventory.UndoError:
        return _reply(
            "I can't undo that safely because the inventory has changed since.", "undo"
        )
    if description is None:
        return _reply("There is nothing to undo.", "undo")
    return _reply("Undone: {}.".format(description), "undo", True)


def _confirm_expired(db_path):
    today = _today().isoformat()
    lines = []
    for row in inventory.list_items(db_path):
        amount = sum(
            b["quantity"] for b in row["batches"]
            if b["expires_on"] and b["expires_on"] < today
        )
        if amount:
            lines.append("{}: {}".format(row["display_name"], _amount_text(amount, row["unit"])))
    if not lines:
        return _reply("Nothing is past its expiry date.", "remove")
    return _waiting(
        "Remove this expired food? {}. (yes / no)".format("; ".join(lines)), "remove",
        {"kind": "confirm", "do": "expired"},
    )


def _split_items(intent, db_path):
    """Return one Intent per item if the request names several, otherwise None."""
    name = intent.name
    if name in _COMPOUND_NAMES or not re.search(_SEPARATORS, name):
        return None
    if _lookup(name, db_path)[0]:
        return None
    pieces = [piece for piece in re.split(_SEPARATORS, name) if piece]
    if len(pieces) < 2 or any(re.match(_VERBS, piece) for piece in pieces):
        return None
    first = Intent(intent.action, pieces[0], intent.quantity, intent.unit, intent.amount,
                   expires=intent.expires)
    others = []
    for piece in pieces[1:]:
        part = _parse_item(intent.action, piece)
        part.expires = intent.expires
        if intent.amount == ALL:
            part.amount = ALL
        others.append(part)
    return [first] + others


def _several(parts, db_path):
    """Answer a question about several items, or ask to confirm several changes."""
    action = parts[0].action
    for part in parts:
        problem = _check_item(part)
        if problem:
            return problem
    if action == "query":
        return _reply(" ".join(_query(part, db_path)["reply"] for part in parts), "query")
    changes, lines, problems = [], [], []
    for part in parts:
        if action == "add":
            if part.amount is not None:
                problems.append("how many {}".format(part.name))
                continue
            quantity = 1.0 if part.quantity is None else part.quantity
            exact = _lookup(part.name, db_path)[0]
            matches = _match_unit(exact, part.unit) if part.unit else exact
            unit = part.unit
            if len(matches) == 1:
                _in_row_unit(part, matches[0])
                quantity = 1.0 if part.quantity is None else part.quantity
                unit = matches[0]["unit"]
            changes.append({"op": "add", "name": part.name, "unit": unit,
                            "quantity": quantity, "expires_on": part.expires})
            lines.append("add {} {}".format(_amount_text(quantity, unit), part.name))
            continue
        row, problem = _select_row(part, db_path)
        if problem:
            problems.append("'{}' needs a clearer name or unit".format(part.name))
            continue
        if action == "use":
            if part.amount == UNCLEAR or (part.amount is None and part.quantity is None):
                problems.append("how much {}".format(part.name))
                continue
            _in_row_unit(part, row)
            quantity = None
            if part.amount == FRACTION:
                quantity = round(row["quantity"] * part.quantity, 6)
            elif part.amount is None:
                quantity = part.quantity
            if row["quantity"] == 0 or (quantity or 0) > row["quantity"]:
                problems.append("not enough {}".format(row["display_name"]))
                continue
            lines.append("use {} {}".format(
                "all the" if quantity is None else _amount_text(quantity, row["unit"]),
                row["display_name"]))
        else:
            if part.quantity is not None:
                problems.append("remove counted amounts one item at a time")
                continue
            quantity = None
            lines.append("remove " + row["display_name"])
        changes.append({"op": action, "name": row["name"], "unit": row["unit"] or "",
                        "quantity": quantity})
    if problems:
        return _reply(
            "Nothing changed. Please check: {}.".format("; ".join(problems)), action
        )
    if len({(c["name"], c.get("unit")) for c in changes}) != len(changes):
        return _reply("Nothing changed. Please name each item only once.", action)
    summary = ", ".join(lines)
    return _waiting(
        "I'll {}. Go ahead? (yes / no)".format(summary), action,
        {"kind": "confirm", "do": "changes", "action": action, "changes": changes,
         "summary": summary},
    )


def handle_message(message, db_path=None, pending=None):
    """Interpret one chat message, apply it to the inventory and return a ChatReply.

    pending is the "pending" value of the previous reply, if it had one.
    """
    if not isinstance(message, str) or not message.strip():
        return _reply("Type a message to get started.\n" + HELP_TEXT, "unknown")
    if len(message) > MAX_MESSAGE_LENGTH:
        return _reply("That message is too long. Try one short request.", "unknown")

    try:
        return _respond(message, db_path, pending)
    except (sqlite3.Error, OSError):
        return _reply("I couldn't reach the inventory. Please try again.", "unknown")
    except (inventory.InventoryError, ValueError, KeyError):
        return _reply(
            "I couldn't do that. Check the item and quantity. Nothing changed.", "unknown"
        )


def _respond(message, db_path, pending):
    answer = None
    if pending and pending.get("kind"):
        answer = _answer_other(message, pending, db_path)
        if isinstance(answer, dict):
            return answer
    elif pending:
        answer = _answer(message, pending)
    if answer == "cancel":
        return _reply("Okay, I didn't change anything.", "unknown")
    if answer == "repeat":
        waiting = Intent(
            pending["action"], "", pending["quantity"], pending["unit"], pending["amount"],
            expires=pending.get("expires"), which=pending.get("which"),
        )
        return _ask_which(waiting, pending["options"], "I didn't change anything yet.\n")

    intent = answer or parse_intent(message)
    if intent.action == "help":
        return _reply(HELP_TEXT, "help")
    if intent.action == "thanks":
        return _reply("You're welcome!", "help")
    if intent.action == "unknown":
        if intent.problem == "negation":
            text = "Okay, I didn't change anything."
        elif intent.problem == "question":
            text = ("That sounds like a question, so I didn't change anything. "
                    "To check an item, ask 'Do I have milk?'")
        else:
            # A short question naming something in stock, such as "yogurt?"
            name = _clean(message)
            if message.strip().endswith("?") and name and len(name.split()) <= 4:
                if any(_lookup(name, db_path)):
                    return _query(Intent("query", name), db_path)
            text = "Sorry, I didn't understand that.\n" + HELP_TEXT
        return _reply(text, "unknown")

    simple = {"list": _list, "undo": _undo, "out": _out, "expired": _confirm_expired}
    if intent.action in simple:
        return simple[intent.action](db_path)
    if intent.action == "mistake":
        return _waiting("Should I undo the last change? (yes / no)", "undo",
                        {"kind": "confirm", "do": "undo"})
    if intent.action == "expiring":
        return _expiring(intent, db_path)
    if not answer and intent.action in ("query", "add", "use", "remove"):
        parts = _split_items(intent, db_path)
        if parts:
            return _several(parts, db_path)
    # A confirmed answer names a stored item, so it needs no further checks on the name.
    problem = None if answer else _check_item(intent)
    if problem:
        return problem
    if intent.action == "when":
        return _when(intent, db_path)
    # Removing a counted amount ("remove 2 eggs") must not delete the whole item.
    if intent.action == "remove" and intent.quantity is not None:
        intent.action = "use"
    handler = {
        "query": _query, "add": _add, "use": _use, "remove": _remove, "set": _set,
        "expiry": _set_expiry,
    }
    return handler[intent.action](intent, db_path)

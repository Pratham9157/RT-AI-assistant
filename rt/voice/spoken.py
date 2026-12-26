"""Writes a reply the way people say it, before a voice reads it.

Why: a voice is good at words and guesses at signs. RT's conversation voices get Gujarati in Hindi letters, so
they take it for Hindi and read "27" as "सत्ताईस" in the middle of a Gujarati sentence. And every voice reads
"7:30 વાગ્યે" as "seven past thirty minutes o'clock", where people say "સાડા સાત વાગ્યે", half past seven.

The window still shows the reply as the AI wrote it.
"""

import re

GUJARATI = """
    શૂન્ય એક બે ત્રણ ચાર પાંચ છ સાત આઠ નવ
    દસ અગિયાર બાર તેર ચૌદ પંદર સોળ સત્તર અઢાર ઓગણીસ
    વીસ એકવીસ બાવીસ ત્રેવીસ ચોવીસ પચ્ચીસ છવ્વીસ સત્તાવીસ અઠ્ઠાવીસ ઓગણત્રીસ
    ત્રીસ એકત્રીસ બત્રીસ તેત્રીસ ચોત્રીસ પાંત્રીસ છત્રીસ સાડત્રીસ આડત્રીસ ઓગણચાલીસ
    ચાલીસ એકતાલીસ બેતાલીસ તેતાલીસ ચુંમાલીસ પિસ્તાલીસ છેતાલીસ સુડતાલીસ અડતાલીસ ઓગણપચાસ
    પચાસ એકાવન બાવન ત્રેપન ચોપન પંચાવન છપ્પન સત્તાવન અઠ્ઠાવન ઓગણસાઠ
    સાઠ એકસઠ બાસઠ ત્રેસઠ ચોસઠ પાંસઠ છાસઠ સડસઠ અડસઠ ઓગણોસિત્તેર
    સિત્તેર એકોતેર બોતેર તોતેર ચુંમોતેર પંચોતેર છોતેર સિત્યોતેર ઇઠ્યોતેર ઓગણાએંસી
    એંસી એક્યાસી બ્યાસી ત્યાસી ચોર્યાસી પંચાસી છ્યાસી સિત્યાસી ઇઠ્યાસી નેવ્યાસી
    નેવું એકાણું બાણું ત્રાણું ચોરાણું પંચાણું છન્નું સત્તાણું અઠ્ઠાણું નવ્વાણું
""".split()
# Hindi needs no list, because every voice reads Hindi numbers well. These are only for the time.
HINDI_HOURS = "बारह एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह".split()

MONTHS = "જાન્યુઆરી ફેબ્રુઆરી માર્ચ એપ્રિલ મે જૂન જુલાઈ ઑગસ્ટ સપ્ટેમ્બર ઑક્ટોબર નવેમ્બર ડિસેમ્બર".split()
# "1લી" is "પહેલી", and not "એક" with an ending. From 5 on, the number itself stays, as in "10મી". The endings
# of 2 and 3 are the same.
FIRST = {"1": "પહેલ", "2": "બીજ", "3": "ત્રીજ", "4": "ચોથ", "6": "છઠ્ઠ"}

_WORD = "\u0900-\u0963\u0971-\u097f\u0a80-\u0aff"  # Hindi and Gujarati letters and vowel signs.
_ORDINAL = re.compile(
    rf"(?<![\w.,:/-])(?:(1)લ|([23])જ|(4)થ|(6)(?:ઠ્)?ઠ)([ીુંોાે]+)(?![{_WORD}])(?! ?\d)( ?)(?:(?=(\S+)))?"
)
# No part of a name, an address or a file, such as MP3, 192.168.1.1 or 2026-12-27.
_ALONE = r"(?<![A-Za-z0-9_./\\:,-])", r"(?![A-Za-z0-9_/\\]|[.:,-]\d)"
_CLOCK = (  # What can follow a time. It has to fit in the end, as in "સાત ને વીસ મિનિટે".
    rf"(?:વાગ્યા|થયા) છે(?![{_WORD}])|વાગ્યા|વાગ્યે|વાગે"
    rf"|(?:बजे|बज रहे|बज गए|बज चुके) (?:हैं|है)(?![{_WORD}])"
    rf"|बजे(?: (?:का|की|के|तक|से|वाला|वाली|वाले)(?![{_WORD}]))?"
)
_TIME = re.compile(rf"{_ALONE[0]}(\d{{1,2}}):(\d\d){_ALONE[1]}( ?(?:{_CLOCK}))?")
_TIMES = re.compile(rf"{_ALONE[0]}(\d{{1,2}}:\d\d) ?[-–] ?(\d{{1,2}}:\d\d){_ALONE[1]}")
_DATE = re.compile(rf"{_ALONE[0]}(\d{{1,2}})([/-])(\d{{1,2}})\2(\d{{4}}){_ALONE[1]}")
# With spaces around a "-" it is a sum, as in "10 - 3 = 7".
_RANGE = re.compile(rf"{_ALONE[0]}(\d{{1,4}})(?:-| ?– ?)(\d{{1,4}}){_ALONE[1]}")
_PHONE = re.compile(r"(?<![\w.,:/-])(?:\+?91[ -]?)?([6-9]\d{4})[ -]?(\d{5})(?![\w/\\]|[.:,-]\d)")
_NUMBER = re.compile(
    rf"{_ALONE[0]}(₹ ?)?(\d+(?:,\d+)*)(?:\.(\d+))?{_ALONE[1]}((?<=\d) (?:હજાર|લાખ|કરોડ|અબજ))?( ?%)?"
)
_OTHER_DIGITS = str.maketrans("૦૧૨૩૪૫૬૭૮૯०१२३४५६७८९", "0123456789" * 2)


def _count(number: int) -> str:
    """Write a whole number in Gujarati words."""
    if number < 100:
        return GUJARATI[number]
    if number < 1000 or 1100 <= number < 2000:  # 1947 is "nineteen hundred", for years and for prices.
        many, rest = divmod(number, 100)
        words = {1: "સો" if rest == 0 else "એકસો", 2: "બસો"}.get(many, f"{GUJARATI[many]}સો")
    else:
        size, name = next((s, n) for s, n in ((10**7, "કરોડ"), (10**5, "લાખ"), (1000, "હજાર")) if number >= s)
        many, rest = divmod(number, size)
        words = f"{_count(many)} {name}"
    if rest == 100:
        return f"{words} એકસો"  # Alone it is "સો".
    return f"{words} {_count(rest)}" if rest else words


def _number(found: re.Match[str]) -> str:
    """Write one number in Gujarati words, with its sign."""
    rupees, whole, part, size, percent = found.groups()
    digits = whole.replace(",", "")
    if len(digits) > 9 or (len(digits) > 1 and digits[0] == "0"):  # A telephone number or a code.
        words = " ".join(GUJARATI[int(digit)] for digit in digits)
    else:
        words = _count(int(digits))
    if part:
        words += " પોઇન્ટ " + " ".join(GUJARATI[int(digit)] for digit in part)
    # "₹5 લાખ" is "પાંચ લાખ રૂપિયા".
    return words + (size or "") + (" રૂપિયા" if rupees else "") + (" ટકા" if percent else "")


def _first(found: re.Match[str]) -> str:
    """Write "1લી" as "પહેલી". "4થી" can also mean "from 4", so there a month or a word like it must follow."""
    *numbers, ending, space, after = found.groups()
    number = next(filter(None, numbers))
    if (
        number == "4"
        and ending == "ી"
        and not (after or "").startswith((*MONTHS, "ઓગસ્ટ", "ઓક્ટોબર", "તારીખ", "વાર"))
    ):
        return found[0]
    return f"{FIRST[number]}{ending}{space}"


def _date(found: re.Match[str]) -> str:
    """Write 27/12/2026 as "27 ડિસેમ્બર 2026". The numbers become words later."""
    day, month = int(found[1]), int(found[3])
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return found[0]
    return f"{day} {MONTHS[month - 1]} {found[4]}"


def _range(found: re.Match[str]) -> str:
    """Write "10-15" as "10 થી 15". In "3-2" the numbers fall, so it is a score."""
    return f"{found[1]} થી {found[2]}" if int(found[1]) < int(found[2]) else f"{found[1]} {found[2]}"


def _time(found: re.Match[str], gujarati: bool) -> str:
    """Write a time like people say it, and fit the word for "o'clock" after it."""
    hour, minute, clock = int(found[1]), int(found[2]), (found[3] or "").strip()
    if hour > 23 or minute > 59:
        return found[0]  # Not a time, for example a score.
    name = GUJARATI if gujarati else HINDI_HOURS
    hour = hour % 12 or 12
    after = hour % 12 + 1
    special = {0: name[hour], 15: ("સવા " if gujarati else "सवा ") + name[hour]}
    special[45] = ("પોણા " if gujarati else "पौने ") + name[after]
    half = {1: "દોઢ" if gujarati else "डेढ़", 2: "અઢી" if gujarati else "ढाई"}
    special[30] = half.get(hour, ("સાડા " if gujarati else "साढ़े ") + name[hour])
    if minute in special:
        return f"{special[minute]} {clock}".strip()
    if gujarati:
        ending = "મિનિટે" if clock in ("વાગ્યે", "વાગે") else "મિનિટ થઈ છે" if clock.endswith("છે") else "મિનિટ"
        return f"{name[hour]} ને {GUJARATI[minute]} {ending}"
    if clock.endswith(("हैं", "है")):  # "It is 7:20."
        ending = {"बज गए": "हो गए हैं", "बज चुके": "हो चुके हैं"}.get(clock.rsplit(" ", 1)[0], "हो रहे हैं")
    else:
        ending = clock.removeprefix("बजे").strip() or ("पर" if clock else "")
    return f"{name[hour]} बजकर {minute} मिनट {ending}".strip()


def spoken(text: str, language: str) -> str:
    """Write numbers and times as words, as far as the voices need it. English stays as it is."""
    if language not in ("hi", "gu"):
        return text
    gujarati = language == "gu"
    text = text.translate(_OTHER_DIGITS)
    text = re.sub(r"\bRT\b", "આર ટી" if gujarati else "आर टी", text)
    text = _PHONE.sub(lambda found: " ".join(found[1] + found[2]), text)
    text = _TIMES.sub(r"\1 થી \2" if gujarati else r"\1 से \2", text)
    text = _TIME.sub(lambda found: _time(found, gujarati), text)
    if gujarati:
        text = _DATE.sub(_date, text)
        text = _RANGE.sub(_range, _ORDINAL.sub(_first, text))
        text = _NUMBER.sub(_number, text)
    return text

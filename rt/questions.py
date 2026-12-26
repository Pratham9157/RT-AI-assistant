"""What RT says aloud when it needs an answer: before a risky action, and when there are several ways.

So the user can allow or guide everything by voice. For a risky action the window shows the exact details,
but a user who talks to RT may not be looking. So RT says in one plain sentence what it is about to do, with
the details that matter: which file, which website, which command. It also says when there is more to see on
the screen, such as the rest of a long command.

None of the sentences says whether RT is male or female, because the user chooses the voice.
"""

import os
from pathlib import Path, PureWindowsPath
from typing import Any
from urllib.parse import urlsplit

from rt.events import Approval
from rt.language import language_of

LIMIT = 60  # Letters. Nobody can follow a longer name or text by ear.

# {x} is replaced by argument x of the action.
WANTS = {
    "delete_file": {
        "en": "I want to move {path} to the Recycle Bin.",
        "hi": "{path} को Recycle Bin में डालना है।",
        "gu": "{path} ને Recycle Bin માં મૂકવાનું છે.",
    },
    "organise_folder": {
        "en": "I want to sort the files in {folder} into subfolders.",
        "hi": "{folder} की files को अलग-अलग folders में लगाना है।",
        "gu": "{folder} ની files ને અલગ અલગ folders માં ગોઠવવાની છે.",
    },
    "close_tab": {
        "en": "I want to close this tab: {window}.",
        "hi": "यह tab बंद करना है: {window}।",
        "gu": "આ tab બંધ કરવાનું છે: {window}.",
    },
    "close_app": {
        "en": "I want to close {name}: {windows}.",
        "hi": "{name} को बंद करना है: {windows}।",
        "gu": "{name} ને બંધ કરવાનું છે: {windows}.",
    },
    "power": {
        "en": "I want to {action} the PC.",
        "hi": "PC को {action} करना है।",
        "gu": "PC ને {action} કરવાનું છે.",
    },
    "run_command": {
        "en": "I want to run this command on your PC: {command}.",
        "hi": "आपके PC पर यह command चलाना है: {command}।",
        "gu": "તમારા PC પર આ command ચલાવવાનો છે: {command}.",
    },
    "click": {
        "en": "I want to click {control} in {window}.",
        "hi": "{window} में {control} पर click करना है।",
        "gu": "{window} માં {control} પર click કરવાનું છે.",
    },
    "type_text": {
        "en": "I want to type this in {window}: {text}.",
        "hi": "{window} में यह type करना है: {text}।",
        "gu": "{window} માં આ type કરવાનું છે: {text}.",
    },
    "type_and_enter": {
        "en": "I want to type this in {window} and press Enter: {text}.",
        "hi": "{window} में यह type करके Enter दबाना है: {text}।",
        "gu": "{window} માં આ type કરીને Enter દબાવવાનું છે: {text}.",
    },
    "look_at_window": {
        "en": "I want to send a picture of {name} to an AI.",
        "hi": "{name} की photo एक AI को भेजनी है।",
        "gu": "{name} નો photo એક AI ને મોકલવાનો છે.",
    },
    "remember": {
        "en": "I want to remember this from now on: {text}.",
        "hi": "अब से यह याद रखना है: {text}।",
        "gu": "હવેથી આ યાદ રાખવાનું છે: {text}.",
    },
}
A_FOLDER = {"en": "the folder {} with everything in it", "hi": "पूरा folder {}", "gu": "આખું folder {}"}
# For the other actions, which ask only because RT has just read outside text.
ANYTHING = {
    "en": "I want to do this: {}.",
    "hi": "यह करना है: {}।",
    "gu": "આ કરવાનું છે: {}.",
}
MORE_ON_SCREEN = {
    "en": "Please check the details on the screen.",
    "hi": "पूरी details screen पर देख लीजिए।",
    "gu": "પૂરી details screen પર જોઈ લો.",
}
# A page or file can contain orders for the AI, so this action may not be what the user wants.
READ_OUTSIDE_TEXT = {
    "en": "Careful, I have just read text from outside, and it may have caused this.",
    "hi": "ध्यान दें, अभी बाहर का text पढ़ा गया है, शायद यह उसी की वजह से है।",
    "gu": "ધ્યાન રાખજો, હમણાં બહારનું text વંચાયું છે, કદાચ આ એના કારણે છે.",
}
# Short, and without the words that count as a yes, so RT can never answer its own question.
ASK = {"en": "Shall I?", "hi": "कर दूँ?", "gu": "કરી દઉં?"}
# When a yes also covers the next steps in the same website or window.
ASK_WHOLE_TASK = {
    "en": "Shall I do that, and go on there until it is done?",
    "hi": "कर दूँ, और वहाँ का बाकी काम भी?",
    "gu": "કરી દઉં, અને ત્યાંનું બાકીનું કામ પણ?",
}
# After a single "yes", which is common in small talk, or a yes in the middle of the question. Not "Sure?",
# because that is also an answer. RT could take its own echo for the second yes.
SURE = {"en": "Really?", "hi": "पक्का?", "gu": "પાક્કું?"}
# People also agree with the words of the action, as in "yes, close it". Only those of the action that RT asks
# about count, because "yes, close it" must not delete anything.
_DOING = {
    "shut_down": "shut down turn off शट डाउन शटडाउन बंद શટ ડાઉન શટડાઉન બંધ",
    "restart": "restart रीस्टार्ट રીસ્ટાર્ટ",
    "sleep": "sleep स्लीप સ્લીપ",
    "delete_file": "delete remove डिलीट हटा मिटा ડિલીટ હટાવી કાઢી",
    "organise_folder": "sort organise organize tidy लगा ગોઠવી",
    "close_tab": "close बंद બંધ",
    "close_app": "close बंद બંધ",
    "run_command": "run चला ચલાવી",
    "click": "click press क्लिक दबा ક્લિક દબાવી",
    "type_text": "type write टाइप लिख ટાઇપ લખી",
    "type_and_enter": "type write search टाइप लिख सर्च ટાઇપ લખી સર્ચ",
    "look_at_window": "look see देख જોઈ",
    "remember": "remember save याद रख યાદ રાખ રાખી",
}
# Once, when RT did not understand the answer.
ASK_AGAIN = {
    "en": "Sorry, was that a yes? Say: yes, do it. Or say no.",
    "hi": "समझ नहीं आया। हाँ, कर दो या नहीं बोलिए।",
    "gu": "સમજાયું નહીં. હા, કરી દો અથવા ના બોલો.",
}


# Said before RT asks how to go on. A page could make the AI ask for something that only the user may know.
KEEP_SECRETS = {
    "en": "I have just read text from outside, so never tell me a password or a PIN.",
    "hi": "अभी बाहर का text पढ़ा गया है, इसलिए password या PIN मुझे मत बताइए।",
    "gu": "હમણાં બહારનું text વંચાયું છે, એટલે password કે PIN મને ના કહેશો.",
}
MAX_READ_ALOUD = 4  # Nobody remembers more choices by ear.
MANY_CHOICES = {
    "en": "The {} choices are on the screen.",
    "hi": "{} options screen पर हैं।",
    "gu": "{} options screen પર છે.",
}


def _cut(text: str) -> str:
    """Leave out what is too long to follow by ear."""
    return text if len(text) <= LIMIT else text[:LIMIT] + "..."


def spoken_choice(question: str, choices: list[str]) -> str:
    """Write what RT says to let the user choose. With the numbers, "the second one" is a clear answer."""
    if len(choices) > MAX_READ_ALOUD:
        return f"{question} {MANY_CHOICES[language_of(question)].format(len(choices))}"
    return " ".join([question, *(f"{number}: {_cut(each)}." for number, each in enumerate(choices, 1))])


def _place(text: str) -> tuple[str, bool]:
    """Say a path from its end, as in "notes.txt in Work in Documents", and tell whether it is a folder.

    Every folder up to the home folder is said, because two files can have the same name.
    """
    path = PureWindowsPath(os.path.normpath(text))  # Without parts like "." that mean nothing.
    if path.parts[:1] == ("~",):
        path = PureWindowsPath(*path.parts[1:])
    elif path.is_relative_to(Path.home()):
        path = path.relative_to(Path.home())
    # Only looks inside the home folder. Asking about a network path would already contact that computer.
    is_folder = not path.anchor and (Path.home() / path).is_dir()
    words = " in ".join(part.rstrip("\\") for part in reversed(path.parts))
    return words or "the home folder", is_folder


def _address(text: str) -> str:
    """Say a web address without "https". The website comes first, and only its real name."""
    try:
        parts = urlsplit(text if "://" in text else f"https://{text}")
        host = parts.hostname or ""
    except ValueError:  # Such an address is refused later. The user should still hear what it was.
        return text
    # Who owns a website is at the end of its name, as in "google.com.evil.example".
    name = host if len(host) <= LIMIT else "..." + host[3 - LIMIT :]
    return name + text.partition(parts.netloc)[2] if host else text


def _details(args: dict[str, Any], language: str) -> dict[str, tuple[str, bool]]:
    """Write every detail as it should sound, and say of each whether it is complete."""
    said = {}
    for name, value in args.items():
        text = str(value)
        if name in ("path", "folder", "source", "destination"):
            text, is_folder = _place(text)
            words = _cut(text)
            if is_folder and name == "path":
                words = A_FOLDER[language].format(words)
        else:
            text = _address(text) if name == "url" else text.replace("window(s)", "windows")
            words = _cut(text) if name == "url" else _cut(text.replace("_", " "))
        said[name] = words, len(text) <= LIMIT
    # A page can choose the title of its window, but not its address. So the website comes first.
    if "website" in said and "window" in said:
        site, window = said["website"], said["window"]
        said["window"] = f"{site[0]}, {window[0]}", site[1] and window[1]
    return said


def doing(question: Approval) -> str:
    """List the words with which people name this action when they agree, as in "yes, close it"."""
    return _DOING.get(str(question.args.get("action")) if question.tool == "power" else question.tool, "")


def spoken_question(question: Approval, language: str) -> str:
    """Write everything RT says before it waits for a yes or a no."""
    details = _details(question.args, language)
    sentence = WANTS.get(question.tool, {}).get(language, "")
    used = {name for name in details if f"{{{name}}}" in sentence}
    # Said in full only if every detail has its place in the sentence and is short enough to follow.
    complete = used == set(details) and all(details[name][1] for name in used)
    try:
        wants = sentence.format(**{name: words for name, (words, _) in details.items()})
    except KeyError:  # The action came without a detail that the sentence needs.
        wants = ""
    if not wants:
        complete = False
        # The names tell the details apart, as in "source" and "destination". One alone needs none.
        given = {name: words for name, (words, _) in details.items() if question.args[name]}
        values = [words if len(given) == 1 else f"{name} {words}" for name, words in given.items()]
        name = question.tool.replace("_", " ")
        wants = ANYTHING[language].format(f"{name}: {', '.join(values)}" if values else name)
    warning = READ_OUTSIDE_TEXT[language] if question.reason == "after_untrusted_text" else ""
    ask = ASK_WHOLE_TASK if question.whole_task else ASK
    parts = [wants, warning, "" if complete else MORE_ON_SCREEN[language], ask[language]]
    return " ".join(filter(None, parts))

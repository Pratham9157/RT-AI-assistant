"""Decides whether an action is dangerous: it loses or sends something, spends money, or runs a program.

Why this exists: with "Only ask before dangerous actions" in Settings, RT does everything else at once. This
file is the line between the two. It looks at the action itself, at the button or box as Windows reports it,
and at what RT has read during the request. The AI has no say in it, because a web page could trick the AI.

If RT cannot tell, the action counts as dangerous.
"""

import re
from pathlib import PureWindowsPath
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from rt.language import plain
from rt.tools.registry import Risk, Tool

if TYPE_CHECKING:
    from rt.safety import Turn

# ---------- Buttons ----------

# A button with one of these words sends, pays, deletes, installs, signs in, lets somebody in, or agrees to
# something. Whole words only: "Post" sends something, and "Postcards" is a page about them.
WORDS = set(map(plain, (
    "send resend post repost share publish submit upload reply comment call dial invite join admit "
    "buy pay payment purchase order checkout reserve donate "
    "donation transfer deposit withdraw sell trade bid bet "
    "invest tip redeem recharge gpay phonepe paytm upi wallet renew upgrade premium trial complete "
    "delete remove trash erase clear discard empty overwrite replace uninstall unfriend block leave wipe "
    "install reinstall update run execute launch shut reset format restart reboot "
    "confirm proceed accept agree allow approve authorise authorize grant access permission trust unsafe "
    "sign signin signup signout log login logout "
    "register subscribe unsubscribe connect pair collaborator token "
    "anyone anyway verify unlock unblock merge kill swap broadcast "
    "password passcode verification protection firewall disable deactivate enable activate keep extension "
    "yes ok okay "
    "पे जमा दान हाँ ठीक ओके પે જમા દાન હા ઠીક ઓકે દૂર"
).split()))  # fmt: skip
# Hindi and Gujarati words have many endings, as in भेजें and भेजिए. So these are only their beginnings.
BEGINNINGS = tuple(map(plain, (
    "भेज सेंड सेन्ड पोस्ट शेयर साझा प्रकाशित सबमिट अपलोड जवाब टिप्पणी कमेंट कॉल आमंत्र शामिल जुड़ "
    "खरीद भुगतान पेमेंट ऑर्डर आर्डर चेकआउट ट्रांसफर ट्रान्सफर रिचार्ज निवेश प्रीमियम ट्रायल अपग्रेड "
    "हटा मिटा डिलीट रिमूव निकाल खाली साफ अनइंस्ट ब्लॉक "
    "छोड़ इंस्टॉल इंस्टाल अपडेट शट रीसेट रीस्टार्ट नष्ट सत्याप फॉर्मेट फॉर्मैट "
    "पुष्टि कन्फर्म स्वीकार सहमत अनुमति ऐक्सेस एक्सेस भरोसा साइन लॉग रजिस्टर सब्सक्राइब सदस्य कनेक्ट पासवर्ड "
    "મોકલ સેન્ડ પોસ્ટ શેર પ્રકાશિત સબમિટ અપલોડ જવાબ ટિપ્પણી કોમેન્ટ કમેન્ટ કૉલ કોલ આમંત્ર જોડા "
    "ખરીદ ચૂકવ ચુકવ પેમેન્ટ ઓર્ડર ચેકઆઉટ ટ્રાન્સફર રિચાર્જ રોકાણ પ્રીમિયમ ટ્રાયલ અપગ્રેડ "
    "કાઢ ડિલીટ રિમૂવ હટાવ ભૂંસ મિટાવ ખાલી સાફ અનઇન્સ્ટ "
    "બ્લોક બ્લૉક છોડ ઇન્સ્ટોલ ઇન્સ્ટૉલ અપડેટ શટ રીસેટ રીસ્ટાર્ટ "
    "ફોર્મેટ ફૉર્મેટ પુષ્ટિ કન્ફર્મ સ્વીકાર સંમત મંજૂરી ઍક્સેસ "
    "એક્સેસ વિશ્વાસ સાઇન લૉગ લોગ રજિસ્ટર સબ્સ્ક્રાઇબ કનેક્ટ પાસવર્ડ"
).split()))  # fmt: skip
# Their single words are harmless.
PHRASES = tuple(map(plain, (
    "add to chrome", "add to edge", "check out", "book now", "book ticket", "top up", "add money",
    "add funds", "cash out", "continue with", "continue as", "go live", "present now", "link a device",
    "link device", "end meeting", "end task", "let in", "exit group", "create filter", "add member",
    "add device", "add cash", "turn off", "make public", "close account", "get started free",
    "को बदल", "पैसे जोड़", "નાણાં ઉમેર", "अभी बुक", "टिकट बुक", "से जारी",
    "ને બદલ", "ફાઇલ બદલ", "હમણાં બુક", "ટિકિટ બુક", "સાથે ચાલુ",
)))  # fmt: skip
ALONE = {
    "get",
    "book",
    "claim",
}  # Only if that is the whole name. "Get" installs an app in Microsoft's store.
# These change something small. They matter only for what one yes to a whole task covers.
SMALL = set(map(plain, (
    "forward schedule check book download continue account create follow unfollow like vote cancel turn "
    "apply save finish place get start बुक રદ બુક બંધ बंद सेव સેવ लाइक લાઇક खाता ખાતું"
).split()))  # fmt: skip
SMALL_BEGINNINGS = tuple(map(plain, (
    "डाउनलोड फॉरवर्ड चेक जारी अकाउंट फॉलो रद्द कैंसल बदल "
    "ડાઉનલોડ ફોરવર્ડ ફૉરવર્ડ ચેક ચાલુ એકાઉન્ટ ફોલો ફૉલો કેન્સલ બદલ"
).split()))  # fmt: skip
# "Don't save" loses what the user wrote, but "Not now" loses nothing.
SAVE = tuple(map(plain, "save saving सेव सहेज સેવ સાચવ".split()))
NOT = set(map(plain, "don't dont not without न ना नहीं मत बिना ન ના નહીં નહિ વગર".split()))
CANCEL = tuple(map(plain, "रद्द कैंसल રદ કેન્સલ".split()))
PRICE = re.compile(r"\W*([₹$€£]|\b(rs|inr|usd)\b\.?)\s*[\d.,]+\W*(month|mo|year|yr)?\W*", re.IGNORECASE)
# A file that Windows runs or installs.
PROGRAM = re.compile(
    r"\.(exe|msix?|msixbundle|appx|appxbundle|appinstaller|bat|cmd|com|ps1|vbs|vbe|jse?|wsf|jar|scr|reg|lnk|url"
    r"|hta|cpl|msc|pyw?|iso|img|vhdx?|xlsm|docm|pptm)\b",
    re.IGNORECASE,
)
NO_NAME = {"button", "link", "image"}  # What stands there if a button has no name.


def readable(name: str) -> bool:
    """Say whether RT can judge a name. It cannot in another alphabet, or if there is none."""
    known = all(c < "\u0250" or "\u0900" <= c <= "\u097f" or "\u0a80" <= c <= "\u0aff" for c in name)
    return bool(known and name and name not in NO_NAME)


def serious_button(facts: dict[str, Any], small_too: bool = False) -> bool:
    """Say whether a click there can do real harm. small_too: also count what is only a small change."""
    control = str(facts.get("control", ""))
    name = plain(control)
    if not readable(name):
        return True
    words = name.split()
    if small_too and any(word in SMALL or word.startswith(SMALL_BEGINNINGS) for word in words):
        return True
    if any(word.startswith(SAVE) for word in words) and not NOT.isdisjoint(words):
        return True
    # "Cancel" alone only closes a window. "Cancel subscription" does more, and Hindi has a verb after it.
    if words[0] == "cancel" and len(words) > 1 or len(words) > 2 and any(w.startswith(CANCEL) for w in words):
        return True
    if _plays_music(facts) and not small_too:
        words = words[:1]  # What follows is the title of a song or video, such as "Play Send My Love".
    elif (words[0] == "resume" and len(words) > 1) or any(f" {phrase}" in f" {name}" for phrase in PHRASES):
        return True
    if not facts.get("website") and PROGRAM.search(control):  # On a website it is a name, as in "Node.js".
        return True
    serious = any(word in WORDS or word.startswith(BEGINNINGS) for word in words)
    return serious or name in ALONE or bool(PRICE.fullmatch(control))


# ---------- Places ----------

# Nobody but the company itself can read what is sent to these.
KNOWN = set(
    "google.com mail.google.com gmail.com maps.google.com drive.google.com docs.google.com "
    "calendar.google.com photos.google.com meet.google.com news.google.com translate.google.com "
    "youtube.com music.youtube.com open.spotify.com spotify.com netflix.com primevideo.com hotstar.com "
    "jiosaavn.com gaana.com amazon.in amazon.com flipkart.com myntra.com meesho.com swiggy.com "
    "zomato.com irctc.co.in makemytrip.com facebook.com instagram.com web.whatsapp.com web.telegram.org "
    "x.com twitter.com linkedin.com reddit.com pinterest.com discord.com github.com stackoverflow.com "
    "wikipedia.org en.wikipedia.org hi.wikipedia.org gu.wikipedia.org chatgpt.com claude.ai "
    "gemini.google.com outlook.live.com office.com microsoft.com cricbuzz.com espncricinfo.com "
    "weather.com accuweather.com bbc.com ndtv.com divyabhaskar.co.in".split()
)
MUSIC = {"youtube.com", "m.youtube.com", "music.youtube.com", "open.spotify.com", "jiosaavn.com", "gaana.com"}
# On pages such as accounts.google.com, "Next" and "Continue" can sign in, or give an app access to all mails.
SIGN_IN = ("accounts.", "login.", "signin.", "auth.", "oauth.", "sso.", "id.", "appleid.")
# In these, a click opens a file, and its name does not always tell that it is a program.
FILE_APPS = {"explorer", "7zfm", "winrar"}
# In these, a click or Enter can start a program. The last ones have a box that knows every command.
LAUNCHERS = {"searchhost", "searchapp", "searchui", "startmenuexperiencehost", "powertoys.powerlauncher",
             "microsoft.cmdpal.ui", "flow.launcher", "wox"}  # fmt: skip
# Their buttons and boxes belong to the browser itself if they are on no website.
BROWSERS = {"chrome", "msedge", "brave", "firefox", "opera", "vivaldi", "iexplore"}
OWN_BUTTONS = {"back", "forward", "reload", "refresh", "new tab", "close", "close tab", "search tabs",
               "minimise", "minimize", "maximise", "maximize", "restore"}  # fmt: skip
# Enter only searches in the search box of these apps. In others, such as VS Code, it can run a command.
SEARCHING = {"spotify", "explorer", "whatsapp", "whatsapp.root", "telegram", "discord", "slack", "teams",
             "ms-teams", "outlook", "olk", "systemsettings", "winstore.app",
             "applicationframehost"}  # fmt: skip
# There, a single letter can already answer a question, such as "Delete all? (Y/N)".
TERMINALS = {"windowsterminal", "cmd", "powershell", "pwsh", "conhost", "openconsole", "mintty",
             "wezterm-gui", "alacritty", "putty"}  # fmt: skip


def _app(facts: dict[str, Any]) -> str:
    """Name the program, as Windows calls it."""
    return str(facts.get("app", "")).lower()


def _site(facts: dict[str, Any]) -> str:
    """Name the website. If a page contains another one, both stand there, as in "a.example > b.example"."""
    return str(facts.get("website", "")).lower().removeprefix("www.")


def _plays_music(facts: dict[str, Any]) -> bool:
    """Say whether most names there are titles."""
    return _site(facts) in MUSIC or _app(facts) == "spotify"


def _signs_in(facts: dict[str, Any]) -> bool:
    """Say whether this is a page for signing in."""
    return any(part.startswith(SIGN_IN) for part in _site(facts).split(" > "))


def in_browser_itself(facts: dict[str, Any]) -> bool:
    """Say whether a button or box belongs to the browser and not to a website, as in "chrome://downloads"."""
    return _app(facts) in BROWSERS and (not _site(facts) or ":" in _site(facts))


def in_terminal(facts: dict[str, Any]) -> bool:
    """Say whether a box takes commands."""
    box = plain(str(facts.get("control", "")))
    return _app(facts) in TERMINALS or ("terminal" in box and not _site(facts))


# ---------- Typing ----------

# In a box whose name begins or ends like this, Enter only searches: "Search YouTube".
SEARCH = {"search", "find"}
SEARCH_BEGINNINGS = ("खोज", "ढूंढ", "सर्च", "શોધ", "સર્ચ")  # Endings differ, as in खोजें and खोजिए.
MESSAGE = tuple(map(plain, "message chat reply comment write मैसेज मेसेज संदेश चैट મેસેજ સંદેશ ચેટ".split()))


def is_search(control: str, anywhere: bool = False) -> bool:
    """Say whether a box is for searching. anywhere: the word may also stand in the middle of its name."""
    words = plain(control).split()
    if not words or any(word.startswith(MESSAGE) for word in words):
        return False
    places = words if anywhere else (words[0], words[-1])
    return any(word in SEARCH or word.startswith(SEARCH_BEGINNINGS) for word in places)


def _only_searches(facts: dict[str, Any]) -> bool:
    """Say whether Enter in this box can do nothing but search."""
    control = str(facts.get("control", ""))
    if in_browser_itself(facts) or not (_site(facts) or _app(facts) in SEARCHING):
        return False
    # Spotify calls its search box "What do you want to play?".
    what_to_play = _app(facts) == "spotify" and "play" in plain(control).split()
    return what_to_play or is_search(control, anywhere=True)


def _tells_secrets(facts: dict[str, Any], turn: "Turn") -> bool:
    """Say whether typing this could give a website something private that RT has read elsewhere.

    A page can see every letter in its boxes, also without Enter. In a Google document, so can its owner.
    """
    site = _site(facts)
    if not site or site in KNOWN - {"docs.google.com"}:
        return False
    from_the_user = plain(str(facts.get("text"))) in plain(turn.said)
    return bool(turn.read_elsewhere(turn.place(facts))) and not from_the_user


# ---------- Web addresses ----------

_ADDRESS = re.compile(r"[^\s\"'<>()\[\]{}|`]+\.[^\s\"'<>()\[\]{}|`]+")


def _short(address: str) -> str:
    """Write an address without the parts that make no difference."""
    host, slash, rest = (address.partition("://")[2] or address).partition("/")
    return host.lower().removeprefix("www.") + (slash + rest).rstrip("/")


def _carries_nothing(address: str, turn: "Turn") -> bool:
    """Say whether opening an address cannot tell a stranger anything that RT knows.

    An order hidden in a page could make the AI write private things into an address of the page's owner, as
    in "evil.example/?note=...". An address that the user said, or that stood in what RT read, was written by
    somebody who does not know those things. It has to be the whole address, or only its website.
    """
    try:
        parts = urlsplit(address if "://" in address else f"https://{address}")
    except ValueError:  # It is no real address, so nobody knows what a browser makes of it.
        return False
    host = (parts.hostname or "").removeprefix("www.")
    if host in KNOWN and not parts.query and not parts.fragment:
        # Google leads on to any website with these.
        return not (host == "google.com" and parts.path.lower().startswith(("/amp", "/url")))
    texts = (turn.said, *turn.seen)
    written = {_short(found.rstrip(".,;:!?")) for text in texts for found in _ADDRESS.findall(text)}
    return bool(host) and _short(address) in written | {each.partition("/")[0] for each in written}


# After these, a text that RT reads could be its own. An address in it proves nothing any more.
WRITES = {
    "create_file", "create_folder", "copy_file", "move_or_rename", "type_text", "type_and_enter",
    "search_web", "search_spotify", "play_youtube", "run_command",
}  # fmt: skip


# ---------- Sound ----------


def can_start_sound(name: str, facts: dict[str, Any]) -> bool:
    """Say whether an action can make the PC say something, such as "yes, do it"."""
    playing = plain(str(facts.get("control", ""))).split()[:1]
    return name in {"open_website", "play_youtube", "open_file"} or (
        name == "click" and bool(playing) and playing[0] in PLAY
    )


PLAY = set(map(plain, "play resume चलाएं चलाएँ प्ले ચલાવો વગાડો પ્લે".split()))


# ---------- The decision ----------

# A browser runs what is written in these.
ACTIVE = {".html", ".htm", ".xhtml", ".shtml", ".xml", ".svg", ".mht", ".mhtml"}


def _ending(path: Any) -> str:
    """Tell the type of a file. Windows ignores dots and spaces at the end of a name."""
    return PureWindowsPath(str(path).rstrip(". ")).suffix.lower()


def is_dangerous(tool: Tool, facts: dict[str, Any], turn: "Turn") -> bool:
    """Say whether RT must always ask before this. facts are what the question shows."""
    match tool.name:
        case "click":
            if _app(facts) in FILE_APPS | LAUNCHERS or _signs_in(facts):
                return True
            if in_browser_itself(facts) and plain(str(facts.get("control", ""))) not in OWN_BUTTONS:
                return True
            return serious_button(facts)
        case "type_text":
            return in_terminal(facts) or _tells_secrets(facts, turn)
        case "type_and_enter":
            return _signs_in(facts) or _tells_secrets(facts, turn) or not _only_searches(facts)
        case "look_at_window":  # The user allowed pictures in Settings, and an AI already gets the text.
            return False
        case "power":
            return facts.get("action") != "sleep"
        case "open_website" | "read_web_page":
            return turn.tainted and not _carries_nothing(str(facts.get("url", "")), turn)
        case "create_file":
            return turn.tainted and _ending(facts.get("path")) in ACTIVE
        case "copy_file" | "move_or_rename":
            # A text file with another ending can become a web page. And a page could scatter whole folders.
            old, new = _ending(facts.get("source")), _ending(facts.get("destination"))
            whole_folder = tool.name == "move_or_rename" and not old
            return turn.tainted and (whole_folder or new not in ("", old))
        case "remember" | "forget" | "set_reminder" | "remove_reminder":
            return turn.tainted  # A note, or a reminder that rang, goes along with later requests.
    return tool.risk is Risk.RISKY

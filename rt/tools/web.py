"""Web actions: search, open a site, play a YouTube video and read a page.

Why this exists: a page address can come from the AI or from another web page, so it may be
hostile. An address could aim RT at the user's router or at programs on this PC. So reading a
page checks every address, including redirects, and connects only to the address it checked.
"""

import asyncio
import ipaddress
import re
import socket
import warnings
from typing import Annotated
from urllib.parse import quote_plus

import httpx
from pydantic import Field

from rt.tools import browser
from rt.tools.registry import Risk, tool

MAX_BYTES = 3_000_000  # The most RT downloads from one page.
MAX_SECONDS = 20.0  # The longest one page may take, including redirects.
MAX_REDIRECTS = 5
READ_LIMIT = 15_000  # Characters taken from one page. The AI gets less: see rt/brain/loop.py.

# These IPv6 addresses carry an IPv4 address inside, which could hide a private one.
_NAT64 = ipaddress.ip_network("64:ff9b::/96")

Url = Annotated[str, Field(min_length=1, max_length=2000, description="e.g. 'https://example.com'")]
Query = Annotated[str, Field(min_length=1, max_length=300)]
NewTab = Annotated[bool, Field(description="Only if the user asks for it")]


# ---------- Address checks ----------


def _web_address(text: str) -> httpx.URL:
    """Turn text into a checked http or https address, or raise."""
    text = text.strip()
    if "://" in text:
        return _checked(httpx.URL(text))
    # People say "example.com", so add the missing start. The dot rule refuses "file:/C:/..." here.
    url = _checked(httpx.URL(f"https://{text}"))
    if "." not in url.host:
        raise ValueError("Use a full address that starts with https:// or http://.")
    return url


def _checked(url: httpx.URL) -> httpx.URL:
    """Return the address if it is a normal http or https one, or raise."""
    if url.scheme not in ("http", "https"):
        raise ValueError("Only http and https addresses are allowed.")
    # "https://google.com@evil.com" opens evil.com, so names before an @ are refused.
    if url.userinfo:
        raise ValueError("Addresses with a user name or password are not allowed.")
    # Browsers read odd characters, such as a backslash, differently from this check.
    if not re.fullmatch(r"[a-z0-9._:-]+", url.raw_host.decode("ascii")):
        raise ValueError("That is not a valid web address.")
    return url


def _is_public(address: str) -> bool:
    """Say whether an IP address is on the public internet, not on this PC or the home network."""
    ip = ipaddress.ip_address(address)
    if ip.version == 6:
        if ip in _NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)  # The last 32 bits are the real address.
        elif ip.ipv4_mapped or ip.sixtofour or ip.is_site_local:
            return False  # Outdated forms that no normal site needs.
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


async def _public_ip(url: httpx.URL) -> str:
    """Look up a site's IP address, and refuse the site if any of its addresses is not public."""
    port = url.port or (443 if url.scheme == "https" else 80)
    try:
        found = await asyncio.get_running_loop().getaddrinfo(url.host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:
        raise ConnectionError(f"The site '{url.host}' was not found.") from error
    addresses = [entry[4][0] for entry in found]
    if not addresses or not all(map(_is_public, addresses)):
        raise PermissionError("RT does not read pages from this PC or the local network.")
    # IPv4 addresses contain dots. They come first because some home connections have broken IPv6.
    return min(addresses, key=lambda address: "." not in address)


def _client() -> httpx.AsyncClient:
    """Create the downloader. trust_env=False stops proxy settings from changing where it connects."""
    return httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=10.0)


async def _fetch(url: httpx.URL) -> tuple[httpx.URL, str, bytes]:
    """Download one page. Returns its final address, its content type and its content."""
    # The time limit covers everything: finding the site, redirects and a deliberately slow answer.
    async with asyncio.timeout(MAX_SECONDS), _client() as client:
        for _ in range(MAX_REDIRECTS + 1):
            # Connect to the checked IP itself. Looking the name up again could give another answer.
            # The Host header and sni_hostname still name the site, so its certificate is checked.
            async with client.stream(
                "GET",
                url.copy_with(host=await _public_ip(url)),
                headers={
                    "Host": url.netloc.decode("ascii"),
                    "User-Agent": "Mozilla/5.0 (compatible; RT-assistant)",
                    "Accept-Encoding": "gzip",
                    "Accept-Language": "en,hi;q=0.8,gu;q=0.8",
                },
                extensions={"sni_hostname": url.raw_host.decode("ascii")},
            ) as response:
                if response.has_redirect_location:
                    # Go round again, so the new address gets every check too.
                    url = _checked(url.join(response.headers["location"]))
                    continue
                if response.is_error:
                    raise ConnectionError(f"The site answered with error {response.status_code}.")
                # Several layers of compression can turn a tiny download into gigabytes.
                if response.headers.get("content-encoding", "identity").lower() not in ("gzip", "identity"):
                    raise ValueError("The page uses a compression RT does not accept.")
                content = bytearray()
                async for chunk in response.aiter_bytes():
                    content += chunk
                    if len(content) > MAX_BYTES:
                        break  # Use the part we have.
                return url, response.headers.get("content-type", ""), bytes(content[:MAX_BYTES])
    raise ConnectionError("The page redirected too many times.")


def _readable(page: bytes) -> str:
    """Pull the main text out of a page, without menus and adverts."""
    # A library used by trafilatura warns about an optional part that RT does not need.
    warnings.filterwarnings("ignore", message="SOCKS support in urllib3")
    # Imported here because it takes half a second, which would slow down RT's start.
    import trafilatura

    return trafilatura.extract(page) or ""


def _videos(page: bytes) -> list[str]:
    """List the videos in YouTube's results, without adverts, Shorts and videos that have not begun."""
    videos = []
    # YouTube puts its results in the page as data. Normal videos are "videoRenderer", adverts are not.
    # shortcut: breaks if YouTube renames this, then the search page opens. Fix the name then.
    for part in page.split(b'"videoRenderer":{"videoId":"')[1:]:
        number = part[:11]
        short = b'"/shorts/' + number in part
        if re.fullmatch(rb"[\w-]{11}", number) and not short and b'"upcomingEventData"' not in part:
            videos.append(number.decode("ascii"))
    return videos


# ---------- Actions ----------


@tool(Risk.SAFE)  # The words go only to Google, where no web page can read them.
def search_web(query: Query, new_tab: NewTab = False) -> str:
    """Show Google search results in the browser. RT does not see the results."""
    where = browser.show(f"https://www.google.com/search?q={quote_plus(query)}", new_tab)
    return f"The search results are open {where}."


@tool(Risk.CHANGES)
def open_website(
    url: Url,
    new_tab: NewTab = False,
    profile: Annotated[
        str, Field(max_length=100, description="Name of a browser profile, only if the user wants that one")
    ] = "",
) -> str:
    """Open a web address in the browser."""
    address = _web_address(url)
    # Letters from another alphabet can imitate a known name, such as a Russian "а" in "apple.com".
    if not address.host.isascii():
        real = address.raw_host.decode("ascii")
        raise ValueError(f"This name has unusual letters and may be a fake. Its real form is {real}.")
    if profile:
        return f"The website is open {browser.show_in_profile(str(address), profile)}."
    return f"The website is open {browser.show(str(address), new_tab)}."


# After RT read a page, it asks. Otherwise the page could choose a video that says "yes, do it" aloud.
@tool(Risk.CHANGES)
async def play_youtube(
    query: Query,
    number: Annotated[int, Field(ge=1, le=20, description="2 plays the second result")] = 1,
    new_tab: NewTab = False,
) -> str:
    """Find a song or video on YouTube and play it."""
    results = f"https://www.youtube.com/results?search_query={quote_plus(query)}"
    try:
        _, _, page = await _fetch(httpx.URL(results))
        address = f"https://www.youtube.com/watch?v={_videos(page)[number - 1]}"
    except (httpx.HTTPError, OSError, ValueError, IndexError):
        # In a thread, because the browser takes a moment and RT must stay responsive.
        where = await asyncio.to_thread(browser.show, results, new_tab)
        return f"Could not pick a video, so the YouTube search results are open instead, {where}."
    where = await asyncio.to_thread(browser.show, address, new_tab)
    # Honest, because a browser that was never used for videos can wait for a click first.
    return f"YouTube result {number} is open {where}. It normally starts playing by itself."


@tool(Risk.CHANGES, untrusted_output=True)
async def read_web_page(url: Url) -> str:
    """Get the main text of a public web page, to answer questions or sum it up."""
    final, content_type, content = await _fetch(_web_address(url))
    if "html" in content_type:
        # In a thread, because a large page takes a moment and RT must stay responsive.
        text = await asyncio.to_thread(_readable, content)
    elif content_type.startswith("text/plain"):
        text = content.decode("utf-8", errors="replace")
    else:
        raise ValueError("That address is not a readable page. It may be a file or a video.")
    if not text.strip():
        raise ValueError("No readable text was found. The page may need a sign-in or a real browser.")
    if len(text) > READ_LIMIT:
        text = text[:READ_LIMIT] + "\n[The page is longer. Only the first part is shown.]"
    return f"Text of {final}:\n{text}"

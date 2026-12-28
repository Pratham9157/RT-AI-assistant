"""Tests that web actions work, and that a page can never point RT at this PC or the home network.

Nothing here uses the internet: site lookups, downloads and the browser are all fakes.
"""

import asyncio
import gzip

import httpx
import pytest

from rt.tools import web

# Fake sites and the IP address each one has. The last one has both a public and a private address.
SITES = {
    "news.example": ["93.184.216.34"],
    "www.youtube.com": ["142.250.1.1"],
    "router.example": ["192.168.1.1"],
    "mixed.example": ["93.184.216.34", "10.0.0.5"],
}
ARTICLE = "<html><body><article><p>" + "RT can read this page. " * 20 + "</p></article></body></html>"


@pytest.fixture(autouse=True)
def browser(monkeypatch):
    """Record addresses that would open in the browser. How they open is tested in test_tools_browser.py."""
    opened = []

    def show(address, new_tab=False):
        """Act as if the address opened."""
        opened.append((address, "new tab") if new_tab else address)
        return "in a new tab" if new_tab else "in the same tab"

    monkeypatch.setattr(web.browser, "show", show)
    return opened


@pytest.fixture(autouse=True)
def internet(monkeypatch):
    """Fake the internet. Tests set pages["address"], and "requests" records what was contacted."""

    class Internet:
        """The pages that exist, the requests that were made and the names that were looked up."""

        def __init__(self):
            """Start empty for each test."""
            self.pages, self.requests, self.lookups = {}, [], []

    net = Internet()

    async def lookup(self, host, port, **options):
        """Answer from SITES. An address that is already an IP stands for itself."""
        net.lookups.append(host)
        ips = SITES.get(host) or ([host] if web.re.fullmatch(r"[\d.]+|.*:.*", host) else None)
        if ips is None:
            raise OSError("unknown site")
        return [(0, 0, 0, "", (ip, port)) for ip in ips]

    async def answer(request):
        """Return the page for the site named in the Host header."""
        net.requests.append(request)
        page = net.pages[f"{request.url.scheme}://{request.headers['host']}{request.url.raw_path.decode()}"]
        if callable(page):
            page = await page()
        return page

    monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", lookup)
    monkeypatch.setattr(
        web, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(answer), trust_env=False)
    )
    return net


def html(text=ARTICLE, status=200, **headers):
    """Build a fake web page answer."""
    return httpx.Response(status, text=text, headers={"content-type": "text/html", **headers})


def read(url):
    """Run read_web_page and return its text."""
    return asyncio.run(web.read_web_page(url))


def test_reading_connects_to_the_checked_address(internet):
    """RT connects to the IP it checked, looks the name up once, and still names the site."""
    internet.pages["https://news.example/a?b=1"] = html()
    assert "RT can read this page." in read("news.example/a?b=1")
    request = internet.requests[0]
    assert request.url.host == "93.184.216.34" and request.headers["host"] == "news.example"
    assert request.extensions["sni_hostname"] == "news.example"
    assert internet.lookups == ["news.example"]


PRIVATE = [
    "http://127.0.0.1/", "http://10.0.0.1/", "http://172.16.0.1/", "http://192.168.1.1/", "http://0.0.0.0/",
    "http://169.254.169.254/latest/meta-data", "http://100.64.0.1/", "http://224.0.0.1/",
    "http://255.255.255.255/", "http://[::1]/", "http://[::]/", "http://[fe80::1]/", "http://[fc00::1]/",
    "http://[fec0::1]/", "http://[ff02::1]/", "http://[::ffff:127.0.0.1]/", "http://[64:ff9b::7f00:1]/",
    "http://[2002:7f00:1::]/", "http://router.example/", "http://mixed.example/",
]  # fmt: skip


@pytest.mark.parametrize("url", PRIVATE)
def test_private_addresses_are_never_contacted(url, internet):
    """This PC, the home network and similar addresses are refused, even behind a normal name."""
    with pytest.raises(PermissionError):
        read(url)
    assert internet.requests == []


@pytest.mark.parametrize("url", [*PRIVATE, "file:///C:/Windows/win.ini", "ftp://news.example/"])
def test_redirects_are_checked_too(url, internet):
    """A public page cannot send RT to a private address."""
    internet.pages["https://news.example/"] = html(status=302, location=url)
    with pytest.raises((PermissionError, ValueError)):
        read("https://news.example/")
    assert len(internet.requests) == 1


def test_a_normal_redirect_works_but_a_loop_stops(internet):
    """Relative redirects are followed, and endless ones end with an error."""
    internet.pages["https://news.example/old"] = html(status=301, location="/new")
    internet.pages["https://news.example/new"] = html()
    assert read("https://news.example/old").startswith("Text of https://news.example/new:")

    internet.pages["https://news.example/loop"] = html(status=301, location="/loop")
    with pytest.raises(ConnectionError, match="too many"):
        read("https://news.example/loop")


BAD_ADDRESSES = [
    "javascript:alert(1)", "file:///C:/Windows/win.ini", "ms-settings:display", "data:text/html,hi",
    "https://google.com@evil.example/", "https://google.com\\.evil.example/", "https://a b.example/",
    "https://", "C:\\Windows\\notepad.exe", "\\\\server\\share", 'https://a.example" --flag/',
    "shell:startup", "file:/C:/Windows/win.ini", "C:/Windows/notepad.exe",
]  # fmt: skip


@pytest.mark.parametrize("url", BAD_ADDRESSES)
def test_bad_addresses_never_open(url, internet, browser):
    """Only plain http and https addresses reach the browser or the downloader."""
    with pytest.raises((ValueError, httpx.InvalidURL)):
        web.open_website(url)
    with pytest.raises((ValueError, httpx.InvalidURL)):
        read(url)
    assert browser == [] and internet.requests == []


def test_open_website_and_search(browser):
    """Quotes and symbols are encoded, so text cannot add anything to the address or command."""
    web.open_website("youtube.com")
    web.open_website('https://news.example/a b"--flag')
    web.search_web('ગુજરાત & "x"#y')
    assert browser == [
        "https://youtube.com",
        "https://news.example/a%20b%22--flag",
        "https://www.google.com/search?q=%E0%AA%97%E0%AB%81%E0%AA%9C%E0%AA%B0%E0%AA%BE%E0%AA%A4+%26+%22x%22%23y",
    ]


def test_play_youtube_opens_the_first_real_video(internet, browser):
    """Adverts use another name in YouTube's data, so they are skipped."""
    internet.pages["https://www.youtube.com/results?search_query=lofi+%26+rain"] = html(
        '{"adSlotRenderer":{"videoId":"ADADADADADA"}},{"videoRenderer":{"videoId":"abc-DEF_123","x":1}}'
    )
    assert "normally starts" in asyncio.run(web.play_youtube("lofi & rain"))
    assert browser == ["https://www.youtube.com/watch?v=abc-DEF_123"]


def results(*videos):
    """Build YouTube's page of results. Each video is its number and what else YouTube says about it."""
    return html("".join('{{"videoRenderer":{{"videoId":"{}",{}}}}},'.format(*video) for video in videos))


def test_play_youtube_skips_what_is_no_normal_video(internet, browser):
    """Shorts stand among the videos, and some videos only begin tomorrow."""
    page = (
        ("short_short", '"url":"/shorts/short_short"'),
        ("later_later", '"upcomingEventData":{}'),
        # A row of Shorts can follow a normal video in the page.
        ("first_first", '"url":"/watch?v=first_first"},{"x":"/shorts/other_other"'),
        ("secon_secon", '"url":"/watch?v=secon_secon"'),
    )
    replies = []
    for args in ({}, {"number": 2, "new_tab": True}, {"number": 3}):
        internet.pages["https://www.youtube.com/results?search_query=cats"] = results(*page)
        replies.append(asyncio.run(web.play_youtube("cats", **args)))
    assert "result 2 is open in a new tab" in replies[1] and "Could not pick" in replies[2]
    assert browser == [
        "https://www.youtube.com/watch?v=first_first",
        ("https://www.youtube.com/watch?v=secon_secon", "new tab"),
        "https://www.youtube.com/results?search_query=cats",
    ]


@pytest.mark.parametrize("query", ["लता मंगेशकर के गाने", "અરિજિત સિંહ ગીત"])
def test_play_youtube_in_hindi_and_gujarati(query, internet, browser):
    """The words arrive at YouTube unchanged."""
    address = f"https://www.youtube.com/results?search_query={web.quote_plus(query)}"
    internet.pages[address] = results(("abcdefghijk", '"x":1'))
    assert "normally starts" in asyncio.run(web.play_youtube(query))
    assert httpx.URL(address).params["search_query"] == query


def test_a_profile_gets_only_a_checked_address(browser, monkeypatch):
    """A profile is started as a program, so nothing but a real address may reach it."""
    monkeypatch.setattr(web.browser, "show_in_profile", lambda *asked: browser.append(asked) or "in Work")
    assert "in Work" in web.open_website("news.example", profile="Work")
    assert browser == [("https://news.example", "Work")]
    for bad in ("--load-extension=x", "file:///C:/x.exe", "javascript:alert(1)"):
        with pytest.raises((ValueError, httpx.InvalidURL)):
            web.open_website(bad, profile="Work")
    assert len(browser) == 1


def test_the_ai_hears_in_which_tab_it_opened(browser):
    """So RT can tell the user what really happened, and a new tab opens only if they want one."""
    assert web.open_website("news.example") == "The website is open in the same tab."
    assert web.open_website("news.example", new_tab=True) == "The website is open in a new tab."
    assert web.search_web("x", new_tab=True) == "The search results are open in a new tab."
    assert browser[0] == "https://news.example" and [each[1] for each in browser[1:]] == ["new tab"] * 2


@pytest.mark.parametrize(
    "page", [html("nothing here"), html(status=500), html('"videoRenderer":{"videoId":"<bad>"')]
)
def test_play_youtube_falls_back_to_the_results(page, internet, browser):
    """If no video can be picked, the user still gets the search page."""
    internet.pages["https://www.youtube.com/results?search_query=song"] = page
    assert "results are open" in asyncio.run(web.play_youtube("song"))
    assert browser == ["https://www.youtube.com/results?search_query=song"]


def test_page_size_and_time_are_limited(internet, monkeypatch):
    """A huge or deliberately slow page cannot fill the memory or freeze RT."""
    internet.pages["https://news.example/long"] = httpx.Response(
        200, text="word " * 10_000, headers={"content-type": "text/plain"}
    )
    text = read("https://news.example/long")
    assert len(text) < web.READ_LIMIT + 200 and "Only the first part" in text

    bomb = gzip.compress(b"a" * 5_000_000)
    internet.pages["https://news.example/bomb"] = httpx.Response(
        200, content=bomb, headers={"content-type": "text/plain", "content-encoding": "gzip"}
    )
    _, _, content = asyncio.run(web._fetch(httpx.URL("https://news.example/bomb")))
    assert len(content) == web.MAX_BYTES

    async def slow():
        """Never answer in time."""
        await asyncio.sleep(5)

    internet.pages["https://news.example/slow"] = slow
    monkeypatch.setattr(web, "MAX_SECONDS", 0.05)
    with pytest.raises(TimeoutError):
        read("https://news.example/slow")


@pytest.mark.parametrize(
    ("page", "message"),
    [
        (html(status=404), "error 404"),
        (html("<html></html>"), "No readable text"),
        (httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"}), "not a readable"),
        (httpx.Response(200, content=b"x", headers={"content-encoding": "gzip, gzip"}), "compression"),
    ],
)
def test_unreadable_pages_say_why(page, message, internet):
    """The AI gets a clear reason it can pass on."""
    internet.pages["https://news.example/"] = page
    with pytest.raises((ValueError, ConnectionError), match=message):
        read("https://news.example/")


def test_look_alike_address_is_refused(browser):
    """A Russian letter in a known name is caught, and the real address is shown."""
    with pytest.raises(ValueError, match="xn--"):
        web.open_website("https://\u0430pple.com")
    web.open_website("https://apple.com")
    assert browser == ["https://apple.com"]

from datetime import date

from ai_companies.dates import cutoff_for, is_fresh, parse_date
from ai_companies.news import fresh_items, parse_rss, rss_url

TODAY = date(2026, 12, 5)
CUTOFF = cutoff_for(TODAY, 30)

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Acme AI opens Bengaluru office - Example Times</title><link>https://news.example.test/a</link>
<pubDate>Tue, 24 Nov 2026 08:00:00 GMT</pubDate><source url="https://example.test">Example Times</source></item>
<item><title>Acme AI raises Series B</title><link>https://www.linkedin.com/posts/x</link>
<pubDate>Wed, 25 Nov 2026 08:00:00 GMT</pubDate><source url="https://www.linkedin.com">LinkedIn</source></item>
<item><title>Acme AI old story India</title><link>https://news.example.test/old</link>
<pubDate>Mon, 12 Oct 2026 08:00:00 GMT</pubDate><source url="https://example.test">Example</source></item>
<item><title>Acmeaid unrelated India</title><link>https://news.example.test/c</link>
<pubDate>Mon, 30 Nov 2026 08:00:00 GMT</pubDate><source url="https://example.test">Example</source></item>
<item><title>Acme AI launches in Singapore</title><link>https://news.example.test/d</link>
<pubDate>Thu, 03 Dec 2026 08:00:00 GMT</pubDate><source url="https://example.test">Example</source></item>
</channel></rss>"""


def test_cutoff_is_30_days():
    assert CUTOFF == date(2026, 11, 5)
    assert is_fresh(date(2026, 11, 5), CUTOFF, TODAY) and not is_fresh(date(2026, 11, 4), CUTOFF, TODAY)
    assert not is_fresh(None, CUTOFF, TODAY)


def test_parse_date_formats():
    assert parse_date("2026-11-20T10:00:00Z") == date(2026, 11, 20)
    assert parse_date("2026-11-20") == date(2026, 11, 20)
    assert parse_date("Tue, 24 Nov 2026 08:00:00 GMT") == date(2026, 11, 24)
    assert parse_date(1795132800000) == date(2026, 11, 20)
    assert parse_date("") is None and parse_date("soon") is None


def test_news_window_name_match_and_banned_sources():
    items = parse_rss(RSS)
    fresh = fresh_items(items, "Acme AI Inc.", CUTOFF, TODAY)
    assert [i.url for i in fresh] == ["https://news.example.test/d", "https://news.example.test/a"]
    assert [i.mentions_india for i in fresh] == [False, True]


def test_bad_rss_and_url():
    assert parse_rss("<html>captcha</html") is None
    assert rss_url("Acme AI").startswith("https://news.google.com/rss/search?q=%22Acme+AI%22+India&hl=en-IN")

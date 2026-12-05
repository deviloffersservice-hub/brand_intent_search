import json
from datetime import date

from ai_companies.ats import api_url, parse_jobs, summarize, token_guesses

TODAY, CUTOFF = date(2026, 12, 5), date(2026, 11, 5)


def test_greenhouse_india_fresh_only():
    body = json.dumps({"jobs": [
        {"title": "ML Engineer", "location": {"name": "Bengaluru, Karnataka"},
         "first_published": "2026-11-20T10:00:00-05:00", "absolute_url": "https://example.test/gh/1"},
        {"title": "Old India role", "location": {"name": "Pune"}, "updated_at": "2026-10-01T00:00:00Z",
         "absolute_url": "https://example.test/gh/2"},
        {"title": "US role", "location": {"name": "Austin, TX"}, "first_published": "2026-11-30T00:00:00Z",
         "absolute_url": "https://example.test/gh/3"}]})
    jobs = parse_jobs("greenhouse", body)
    s = summarize("greenhouse", "acmeai", jobs, CUTOFF, TODAY)
    assert (s.total_jobs, s.india_fresh, s.newest, s.url) == (3, 1, date(2026, 11, 20), "https://example.test/gh/1")


def test_lever_epoch_ms_and_all_locations():
    ms = 1764547200000  # 2025-12-01, stale
    fresh = 1795132800000  # 2026-11-20
    body = json.dumps([
        {"text": "Data Scientist", "categories": {"location": "Remote", "allLocations": ["Hyderabad"]},
         "createdAt": fresh, "hostedUrl": "https://example.test/lv/1"},
        {"text": "AE", "categories": {"location": "Mumbai"}, "createdAt": ms, "hostedUrl": "https://example.test/lv/2"}])
    s = summarize("lever", "acme", parse_jobs("lever", body), CUTOFF, TODAY)
    assert s.india_fresh == 1 and s.newest == date(2026, 11, 20)


def test_ashby_workable_smartrecruiters():
    ashby = json.dumps({"jobs": [{"title": "SWE", "location": "Remote", "publishedAt": "2026-11-25T00:00:00Z",
                                  "jobUrl": "https://example.test/ab/1",
                                  "address": {"postalAddress": {"addressCountry": "India"}}}]})
    workable = json.dumps({"name": "Acme", "jobs": [{"title": "PM", "city": "Gurugram", "country": "India",
                                                     "published_on": "2026-11-10", "url": "https://example.test/wk/1"}]})
    smart = json.dumps({"content": [{"name": "SRE", "id": "99", "releasedDate": "2026-11-28T08:00:00.000Z",
                                     "location": {"city": "Chennai", "country": "in"}}]})
    for provider, body in (("ashby", ashby), ("workable", workable), ("smartrecruiters", smart)):
        s = summarize(provider, "acme", parse_jobs(provider, body, "acme"), CUTOFF, TODAY)
        assert s.india_fresh == 1, provider
    assert parse_jobs("smartrecruiters", smart, "acme")[0].url == "https://jobs.smartrecruiters.com/acme/99"


def test_wrong_token_bodies_are_none():
    assert parse_jobs("greenhouse", "<html>404</html>") is None
    assert parse_jobs("lever", json.dumps({"ok": False, "error": "Document not found"})) is None
    assert parse_jobs("smartrecruiters", json.dumps({"content": [], "totalFound": 0})) == []


def test_undated_jobs_are_not_fresh():
    body = json.dumps({"jobs": [{"title": "x", "location": {"name": "India"}, "absolute_url": "u"}]})
    assert summarize("greenhouse", "t", parse_jobs("greenhouse", body), CUTOFF, TODAY).india_fresh == 0


def test_token_guesses_and_urls():
    assert token_guesses("Acme AI, Inc.", "www.acme.ai", 3) == ["acme", "acmeai", "acme-ai"]
    assert token_guesses("Acme AI", "acme.ai", 2) == ["acme", "acmeai"]
    assert api_url("lever", "acme") == "https://api.lever.co/v0/postings/acme?mode=json"


def test_guessed_board_must_mention_the_company():
    from ai_companies.ats import board_matches
    other = json.dumps({"jobs": [{"title": "Analyst", "content": "Join Acme Technology Services, Inc."}]})
    assert not board_matches(other, "Acme.AI", "acme.ai")
    assert board_matches(json.dumps({"jobs": [{"content": "About Acme.AI: we build agents"}]}), "Acme.AI", "acme.ai")
    assert board_matches('{"jobs": [{"content": "see https://acme.ai"}]}', "Acme Labs", "acme.ai")

import csv
import json
from datetime import date

from ai_companies import feeds, india_ats, output, overrides, run
from ai_companies.dates import parse_date
from ai_companies.jsonld import hiring_org, job_postings
from ai_companies.net import Response
from ai_companies.news import NewsItem
from ai_companies.seeds import Seed

TODAY, CUTOFF = date(2026, 12, 5), date(2026, 11, 5)
SEED = Seed("Acme AI", "acme.test", "seg2", "51-500", "q")


class FakeFetcher:
    def __init__(self, pages, status=None):
        self.pages, self.status, self.seen = pages, status or {}, []

    def get(self, url):
        self.seen.append(url)
        if url in self.status:
            return Response(url, self.status[url], "")
        return Response(url, 200, self.pages[url]) if url in self.pages else Response(url, 404, "")


def test_jsonld_list_graph_escaped_and_remote():
    page = """<script type="application/ld+json">[{"@type": "JobPosting", "title": "ML Engineer",
      "datePosted": "2026-11-20", "url": "https://acme.test/jobs/1",
      "jobLocation": {"@type": "Place", "address": {"addressLocality": "Pune", "addressCountry": "IN"}},
      "hiringOrganization": {"@type": "Organization", "name": "Acme AI"}}]</script>
    <script type="application/ld+json">{"@graph": [{"@type": ["JobPosting"], "title": "Remote SWE",
      "datePosted": "2026-03-02 22:02:20 UTC", "jobLocationType": "TELECOMMUTE",
      "applicantLocationRequirements": {"@type": "Country", "name": "India"}}]}</script>
    <script type="application/ld+json">{&quot;@type&quot;: &quot;JobPosting&quot;, &quot;title&quot;: &quot;PM&quot;}</script>
    <script type="application/ld+json">not json</script>"""
    jobs = job_postings(page, "https://acme.test/careers")
    assert [j.title for j in jobs] == ["ML Engineer", "Remote SWE", "PM"]
    assert jobs[0].in_india and jobs[0].posted == date(2026, 11, 20)
    assert jobs[1].in_india and jobs[1].posted == date(2026, 3, 2) and jobs[1].url == "https://acme.test/careers"
    assert hiring_org(page) == "Acme AI"
    assert parse_date("2026-03-02 22:02:20 UTC") == date(2026, 3, 2)


def test_india_board_links():
    html = ('<a href="https://acme.keka.com/careers/">a</a><a href="https://acme.zohorecruit.in/jobs/Careers">b</a>'
            '<a href="https://acmeai.freshteam.com/jobs">c</a><a href="https://acme.darwinbox.in/ms/candidate/careers">d</a>'
            '<a href="https://www.keka.com/careers">vendor site</a>')
    assert india_ats.india_boards_from_html(html) == [
        ("keka", "acme"), ("zoho", "acme.zohorecruit.in"), ("freshteam", "acmeai"),
        ("darwinbox", "https://acme.darwinbox.in/ms/candidate/careers")]


def test_parse_keka_and_zoho():
    keka = json.dumps([{"id": 7, "title": "Data Scientist", "publishedOn": "2026-11-30T11:21:56.617Z",
                        "jobLocations": [{"city": "Bengaluru", "state": "Karnataka", "countryCode": "IN",
                                          "countryName": "India"}]}])
    jobs = india_ats.parse_keka(keka, "acme")
    assert jobs[0].in_india and jobs[0].url == "https://acme.keka.com/careers/jobdetails/7"
    assert india_ats.parse_keka("<html>", "acme") is None
    zjobs = json.dumps([{"Posting_Title": "SDE", "City": "Kolkata", "Country": "India", "Date_Opened": "2026-11-12",
                         "id": "99", "Publish": True}]).replace('"', "&#34;")
    page = (f'<input type="hidden" value="{zjobs}" id="jobs">'
            '<input value="{&#34;org_info&#34;:{&#34;website&#34;:&#34;https://www.acme.test/&#34;,'
            '&#34;company_name&#34;:&#34;ACME AI PRIVATE LIMITED&#34;}}">')
    parsed, site, name = india_ats.parse_zoho(page, "acme.zohorecruit.in")
    assert parsed[0].posted == date(2026, 11, 12) and parsed[0].in_india
    assert parsed[0].url == "https://acme.zohorecruit.in/jobs/Careers/99"
    assert (site, name) == ("https://www.acme.test/", "ACME AI PRIVATE LIMITED")
    assert india_ats.parse_zoho("<html>nothing</html>", "x")[0] is None


def test_same_company():
    assert india_ats.same_company("ACME AI PRIVATE LIMITED", "", "Acme AI", "acme.test")
    assert india_ats.same_company("Whatever", "https://www.acme.test/", "Acme AI", "acme.test")
    assert not india_ats.same_company("Globex Supply Chain Pvt Ltd", "", "Acme AI", "acme.test")


def test_find_india_jobs_guessed_needs_same_company_linked_is_trusted():
    keka = json.dumps([{"id": 1, "title": "SDE", "publishedOn": "2026-11-28T00:00:00Z",
                        "jobLocations": [{"city": "Pune", "countryCode": "IN"}]}])
    api = "https://acme.keka.com/careers/api/jobs/default/active"
    info = "https://acme.keka.com/careers/api/organization/default/careerportalinfo"
    other = FakeFetcher({api: keka, info: json.dumps({"name": "Globex Logistics"})})
    assert run.find_india_jobs(other, SEED, (), CUTOFF, TODAY, run.Stats()) is None
    same = FakeFetcher({api: keka, info: json.dumps({"name": "Acme AI"})})
    found = run.find_india_jobs(same, SEED, (), CUTOFF, TODAY, run.Stats())
    assert found.provider == "keka" and found.india_fresh == 1
    linked = run.find_india_jobs(other, SEED, (("keka", "acme"),), CUTOFF, TODAY, run.Stats())
    assert linked is not None


def test_freshteam_board_reads_job_pages():
    listing = '<a href="/jobs/AbC123xyz/ml-engineer">ML</a><a href="/jobs/AbC123xyz/ml-engineer">dup</a>'
    detail = ('<script type="application/ld+json">{"@type": "JobPosting", "title": "ML Engineer", '
              '"datePosted": "2026-11-25 10:00:00 UTC", "hiringOrganization": {"name": "Acme AI"}, '
              '"jobLocation": {"address": {"addressRegion": "Chennai", "addressCountry": "India"}}}</script>')
    f = FakeFetcher({"https://acmeai.freshteam.com/jobs": listing,
                     "https://acmeai.freshteam.com/jobs/AbC123xyz/ml-engineer": detail})
    jobs, org, _ = india_ats.fetch_board(f, "freshteam", "acmeai")
    assert len(jobs) == 1 and jobs[0].in_india and org == "Acme AI"


def test_feeds_sitemap_collect_and_matching():
    sitemap = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
      xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
      <url><loc>https://news.example.test/1</loc><news:news><news:publication_date>2026-11-28T10:00:00+05:30
      </news:publication_date><news:title>Acme AI raises Series A</news:title></news:news></url>
      <url><loc>https://news.example.test/old</loc><news:news><news:publication_date>2026-10-01</news:publication_date>
      <news:title>Acme AI old news</news:title></news:news></url></urlset>"""
    rss = ("<rss><channel><item><title>Globex hires</title><link>https://news.example.test/2</link>"
           "<description>&lt;p&gt;Acme AI partners with Globex&lt;/p&gt;</description>"
           "<pubDate>Mon, 30 Nov 2026 08:00:00 GMT</pubDate></item></channel></rss>")
    pages = {url: (sitemap if kind == "sitemap" else rss) for _, kind, url in feeds.FEEDS[:1] + feeds.FEEDS[-2:-1]}
    status = {feeds.FEEDS[1][2]: -1}
    stats = run.Stats()
    pool = feeds.collect(FakeFetcher(pages, status), CUTOFF, TODAY, stats)
    assert [i.url for i in pool] == ["https://news.example.test/2", "https://news.example.test/1"]
    assert all(i.india_outlet and i.mentions_india for i in pool)
    assert stats.counts["feeds: Inc42 robots.txt disallows"] == 1
    assert [i.url for i in feeds.for_company(pool, "Acme AI Pvt Ltd")] == [i.url for i in pool]
    assert feeds.for_company(pool, "acme ai") == ()  # case-sensitive: the name as the company writes it
    assert feeds.for_company(pool, "Acme") == ()  # one short word: too ambiguous


def test_overrides_and_clean_list(tmp_path):
    path = tmp_path / "o.csv"
    path.write_text("domain,verdict,fit,notes\nhttps://www.acme.test,,AI-adjacent,size unverified\n"
                    "globex.test,reject,,manual: not a product\n")
    manual = overrides.load(path)
    row = {"name": "Acme AI", "domain": "acme.test", "segment": "seg1", "size_bucket": "51-500",
           "verdict": "qualifies", "fit": "AI product", "notes": "", "evidence_type": "jobs"}
    a = overrides.apply(row, manual)
    assert (a["verdict"], a["fit"], a["notes"]) == ("qualifies", "AI-adjacent", "size unverified")
    assert row["fit"] == "AI product"  # the original row is untouched
    g = overrides.apply({**row, "name": "Globex", "domain": "globex.test"}, manual)
    assert g["verdict"] == "reject"
    assert overrides.load(None) == {}
    clean = output.clean_rows([a, g, {**row, "name": "Hooli", "domain": "hooli.test",
                                      "verdict": "qualifies (Apollo signal only)", "evidence_type": "apollo_job_filter"}])
    assert [c["company"] for c in clean] == ["Acme AI", "Hooli"]
    assert list(clean[0]) == output.CLEAN_FIELDS

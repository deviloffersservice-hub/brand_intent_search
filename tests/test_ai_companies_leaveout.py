from ai_companies.leaveout import build, normalize_domain, normalize_name
from ai_companies.seeds import Seed, merge, parse_tsv_line

LIST = build([{"name": "Acme AI, Inc.", "domain": ""}, {"name": "", "domain": "https://www.globex.co.in/about"},
              {"name": "Zenithco", "domain": "zenithco.example"}, {"name": "Initech", "domain": "jane@initech.test"}])


def test_normalizers():
    assert normalize_domain("https://App.Acme.ai/path?q=1") == "acme.ai"
    assert normalize_domain("www.globex.co.in") == "globex.co.in"
    assert normalize_domain("person@initech.test") == "initech.test"
    assert normalize_domain("localhost") == ""
    assert normalize_name("The Acme AI Pvt. Ltd.") == "acme ai"


def test_domain_first_then_name():
    assert LIST.match("Totally Different", "globex.co.in") == "domain"
    assert LIST.match("Acme AI", "acme-new.test") == "name"
    assert LIST.match("Someone", "careers.initech.test") == "domain"
    assert LIST.match("Hooli", "hooli.test") == ""


def test_longer_name_with_ai_labs_is_not_the_short_name():
    assert LIST.match("Zenithco AI Labs", "zenithcoailabs.test") == ""


def test_seed_merge_by_domain_and_tsv_parsing():
    a = parse_tsv_line("Acme AI\twww.acme.ai\tseg1\t51-500\tgenerative ai|p1\tid1\n")
    b = parse_tsv_line("Acme AI\tacme.ai\tseg1\t51-500\tai agents|p1\tid1\n")
    c = parse_tsv_line("Acme AI\tacme.ai\tseg3\t51-500\tai agents|p1\tid1\n")
    assert parse_tsv_line("\t\t\n") is None
    assert parse_tsv_line("Smith &amp; Co AI\ts.test\tseg2\t11-50\tq\tid").name == "Smith & Co AI"
    out = merge([a, b, c, b])
    assert len(out) == 2
    assert out[0] == Seed("Acme AI", "acme.ai", "seg1", "51-500", "generative ai|p1; ai agents|p1")

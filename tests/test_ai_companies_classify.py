from ai_companies.classify import (PRODUCT, SERVICES, UNCLEAR, ats_tokens_from_html, careers_link,
                                   classify_text, page_text)

PRODUCT_HTML = """<html><head><title>Acme AI</title>
<meta name="description" content="Acme AI is the generative AI platform for support teams."></head>
<body><script>var x = "staffing consulting";</script><nav>Pricing | Book a demo | Sign up</nav>
<p>Our API lets you ship AI agents in minutes.</p><a href="/careers">Careers</a></body></html>"""

SERVICES_TEXT = ("Globex Infotech is an IT services and consulting company. We offer staff augmentation, "
                 "offshore development and outsourcing. Hire dedicated developers for AI and machine learning.")


def test_product_page_is_ai_product_and_ignores_scripts():
    c = classify_text(page_text(PRODUCT_HTML), "Acme AI")
    assert c.business == PRODUCT and c.is_ai
    assert not c.services_hits  # words inside <script> are not visible text


def test_services_page_is_services_even_with_ai_words():
    c = classify_text(SERVICES_TEXT, "Globex Infotech")
    assert c.business == SERVICES and c.is_ai
    assert any(h.startswith("name:") for h in c.services_hits)


def test_model_training_is_not_a_training_institute():
    c = classify_text("Fine-tune models on your training data. Pricing. Sign up free.", "Initech ML")
    assert c.business == PRODUCT and not c.services_hits


def test_too_little_text_is_unclear():
    assert classify_text("Welcome", "Hooli").business == UNCLEAR


def test_not_ai():
    assert not classify_text("Beautiful handmade furniture. Pricing. Sign up.", "Umbrella Chairs").is_ai


def test_ats_links_found_and_deduplicated():
    html = ('<a href="https://boards.greenhouse.io/acmeai/jobs/1">x</a>'
            '<a href="https://boards.greenhouse.io/acmeai">y</a>'
            '<a href="https://jobs.lever.co/acme-ai">z</a>'
            '<iframe src="https://boards.greenhouse.io/embed/job_board?for=acmeai"></iframe>'
            '<a href="https://jobs.ashbyhq.com/acme">a</a><a href="https://apply.workable.com/acme-ai/">b</a>'
            '<a href="https://careers.smartrecruiters.com/AcmeAI">c</a>')
    assert ats_tokens_from_html(html) == [("greenhouse", "acmeai"), ("lever", "acme-ai"), ("ashby", "acme"),
                                          ("workable", "acme-ai"), ("smartrecruiters", "AcmeAI")]


def test_careers_link_same_site_only():
    html = '<a href="https://other.com/jobs">no</a><a href="/company/careers">yes</a>'
    assert careers_link(html, "https://www.acme.ai/") == "https://www.acme.ai/company/careers"
    assert careers_link('<a href="https://other.com/jobs">no</a>', "https://acme.ai/") is None


def test_education_programmes_count_as_services():
    text = "Upskill with our executive programs in AI. Enroll now. Admissions open. Pricing. Sign up."
    assert classify_text(text, "Acme Academy AI").business == SERVICES


def test_it_services_phrasing_and_services_heavy_pages():
    text = "Digital transformation partner. Our services: AI engineering services, dedicated teams. Platform."
    assert classify_text(text, "Globex").business == SERVICES
    heavy = "services " * 8 + "platform " * 4 + "nearshore delivery"
    c = classify_text(heavy, "Globex")
    assert "services-heavy page" in c.services_hits and c.business == SERVICES
    product = "services " * 3 + "platform pricing api demo sign up " * 4
    assert classify_text(product, "Acme AI").business == PRODUCT


def test_fit_flags_possible_services_firms():
    from ai_companies.run import FIT_CHECK, FIT_DEFAULT, fit_for
    from ai_companies.seeds import Seed
    clean = classify_text("Generative AI platform. Pricing. Sign up.", "Acme AI")
    assert fit_for(Seed("Acme AI", "acme.test", "seg1", "51-500", "q"), clean) == FIT_DEFAULT
    assert fit_for(Seed("Globex Technologies", "globex.test", "seg1", "51-500", "q"), clean) == FIT_CHECK
    hinted = classify_text("Generative AI platform. Pricing. Sign up. Offshore team.", "Acme AI")
    assert fit_for(Seed("Acme AI", "acme.test", "seg1", "51-500", "q"), hinted) == FIT_CHECK

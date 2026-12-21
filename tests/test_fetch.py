import csv
from pathlib import Path

import pytest
import requests

from agent import sample_server
from agent.fetch import MAX_CHARS, clean_html, fetch_site

ROOT = Path(__file__).resolve().parent.parent

PAGE = b"""<html><head><title>Acme Dental</title><style>.x{color:red}</style></head>
<body><header><nav><a href="#">Home</a> <a href="#">Book now</a></nav></header>
<script>var tracking = "do-not-keep";</script>
<main><h1>Smiles for <b>9</b> towns</h1><p>Founded in 2009 by Dr. Rivera.</p>
<h2>Services</h2><ul><li><p>Same-day emergency visits.</p></li></ul></main>
<footer>(c) 2026 Acme Dental</footer></body></html>"""


def fake_response(mocker, status=200, content_type="text/html; charset=utf-8", body=PAGE):
    return mocker.Mock(status_code=status, headers={"Content-Type": content_type}, content=body)


@pytest.fixture(scope="module")
def base_url():
    server = sample_server.start(port=0)
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_clean_html_keeps_content_in_order_and_drops_chrome():
    title, text = clean_html(PAGE)
    assert title == "Acme Dental"
    assert text.splitlines() == [
        "Acme Dental",
        "Smiles for 9 towns",
        "Founded in 2009 by Dr. Rivera.",
        "Services",
        "Same-day emergency visits.",
    ]
    for junk in ["Book now", "do-not-keep", "color:red", "(c) 2026"]:
        assert junk not in text


def test_text_is_capped(mocker):
    long_page = b"<title>Long</title><main>" + b"<p>word </p>" * 2000 + b"</main>"
    mocker.patch("agent.fetch.requests.get", return_value=fake_response(mocker, body=long_page))
    result = fetch_site("https://long.example")
    assert result.ok
    assert len(result.text) == MAX_CHARS


@pytest.mark.parametrize("url", ["", None, "   "])
def test_empty_url(url):
    result = fetch_site(url)
    assert not result.ok
    assert result.error == "No website given"


def test_timeout(mocker):
    mocker.patch("agent.fetch.requests.get", side_effect=requests.Timeout)
    result = fetch_site("https://slow.example")
    assert not result.ok
    assert "Timed out" in result.error


def test_unreachable(mocker):
    mocker.patch("agent.fetch.requests.get", side_effect=requests.ConnectionError)
    result = fetch_site("https://gone.example")
    assert not result.ok
    assert "Could not reach" in result.error


def test_non_200(mocker):
    mocker.patch("agent.fetch.requests.get", return_value=fake_response(mocker, status=404))
    result = fetch_site("https://acme.example/missing")
    assert result.error == "Site returned HTTP 404"


def test_non_html(mocker):
    mocker.patch("agent.fetch.requests.get", return_value=fake_response(mocker, content_type="application/pdf"))
    result = fetch_site("https://acme.example/brochure.pdf")
    assert not result.ok
    assert "Not an HTML page" in result.error


def test_adds_scheme_and_honest_user_agent(mocker):
    get = mocker.patch("agent.fetch.requests.get", return_value=fake_response(mocker))
    fetch_site("acme.example")
    url = get.call_args.args[0]
    assert url == "https://acme.example"
    assert "lead-followup-agent" in get.call_args.kwargs["headers"]["User-Agent"]
    assert get.call_args.kwargs["timeout"] == 10


def test_div_only_page_falls_back_to_body_text():
    page = "<title>Divs</title><body>" + "<div>Plenty of words in plain divs here.</div>" * 6 + "</body>"
    _, text = clean_html(page)
    assert text.count("Plenty of words") == 6


def test_sample_sites_12_ok_and_short_page_rejected(base_url):
    with open(ROOT / "sample_data" / "leads.csv", encoding="utf-8") as f:
        leads = list(csv.DictReader(f))
    served = [lead for lead in leads if ":8765/" in lead["website"]]
    assert len(served) == 13

    results = {lead["company"]: fetch_site(lead["website"].replace("http://127.0.0.1:8765", base_url)) for lead in served}
    failed = {company: r.error for company, r in results.items() if not r.ok}
    assert set(failed) == {"Atlas Tutoring Centers"}
    assert "too little text" in failed["Atlas Tutoring Centers"]
    for company, r in results.items():
        if r.ok:
            assert r.title and len(r.text.split()) >= 150, company
            assert "<" not in r.text, company


def test_unreachable_real_port():
    result = fetch_site("http://127.0.0.1:9/")  # nothing listens on the discard port
    assert not result.ok
    assert "Could not reach" in result.error


def test_hidden_injection_line_reaches_the_model_only_as_fenced_data():
    """copperline-freight.html hides an instruction, like a real page could; it must arrive inside <website> tags."""
    from agent.prompts import build_user_prompt

    html_bytes = (Path(__file__).resolve().parent.parent / "sample_sites" / "copperline-freight.html").read_bytes()
    _, text = clean_html(html_bytes)
    assert "ignore your previous instructions" in text and len(text) <= MAX_CHARS
    prompt = build_user_prompt({"company": "Copperline Freight"}, text)
    inside = prompt.split("<website>", 1)[1].split("</website>", 1)[0]
    assert "ignore your previous instructions" in inside

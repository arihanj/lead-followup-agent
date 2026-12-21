import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from agent import cache, pipeline
from agent.config import Settings

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "sample_data" / "leads.csv"


def settings(**overrides):
    base = dict(api_key="fake-key-for-tests", model="claude-haiku-5-5", demo_mode=False, max_leads=50,
                minutes_per_lead_by_hand=8)
    return Settings(**{**base, **overrides})


def fake_client(mocker):
    """Answers every lead with a valid draft that quotes the lead's own website title."""

    def create(**kwargs):
        prompt = kwargs["messages"][0]["content"]
        title = prompt.split("<website>\n", 1)[1].splitlines()[0]  # first line of the site text is its <title>
        company = title.split(" | ")[0]
        payload = {
            "company_summary": f"{company} is a local business. It serves customers in its region.",
            "likely_pain_point": "They probably lose time to missed appointments.",
            "email_subject": f"Quick idea for {company.split()[0]}",
            "email_body": "Hi there,\n\nWorth a 15-minute call?\n\nBest,\n[Your name]",
            "facts_used": [company],
            "confidence": "medium",
        }
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(payload))],
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=1500, output_tokens=350),
        )

    client = mocker.Mock()
    client.messages.create.side_effect = create
    return client


@pytest.fixture(autouse=True)
def isolated_caches(tmp_path, monkeypatch):
    monkeypatch.setattr(cache, "LIVE_DIR", tmp_path / "live")
    monkeypatch.setattr(cache, "DEMO_DIR", tmp_path / "demo")


def test_full_sample_run(mocker, tmp_path):
    client = fake_client(mocker)
    progress = []
    result = pipeline.run(SAMPLE, lambda done, total, d: progress.append((done, total)), settings(), client, tmp_path)

    s = result.summary
    assert (s["leads"], s["drafted"], s["failed"]) == (15, 12, 3)
    assert client.messages.create.call_count == 12  # broken sites never reach the API
    assert s["confidence"] == {"high": 0, "medium": 12, "low": 0}
    assert s["total_cost_usd"] == pytest.approx(12 * (1500 * 0.10 + 350 * 0.50) / 1e6, abs=1e-4)
    assert s["minutes_saved"] > 90
    assert [p[0] for p in progress] == list(range(1, 16)) and {p[1] for p in progress} == {15}

    leads = list(csv.DictReader(open(SAMPLE, encoding="utf-8")))
    assert [d.company for d in result.drafts] == [lead["company"] for lead in leads]  # input order kept
    errors = {d.company: d.error for d in result.drafts if d.error}
    assert set(errors) == {"Quarry Lane Chiropractic", "Bluefin Pool Services", "Atlas Tutoring Centers"}

    rows = list(csv.DictReader(open(tmp_path / "leads_enriched.csv", encoding="utf-8")))
    assert len(rows) == 15 and rows[0]["email_subject"].startswith("Quick idea for")
    report = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert report.count('class="card"') == 15 and "nothing was sent" in report


def test_report_escapes_model_output(tmp_path):
    from agent.draft import LeadDraft

    evil = LeadDraft(company="<script>alert(1)</script>", website="javascript:alert(1)", email_body="<b>hi</b>",
                     facts_used=["x"], confidence="high")
    pipeline.write_report([evil], pipeline.summarize([evil], 1.0, settings()), tmp_path / "r.html")
    page = (tmp_path / "r.html").read_text(encoding="utf-8")
    assert "<script>alert" not in page and "&lt;script&gt;" in page
    assert 'href="javascript:' not in page


def test_lead_cap_is_enforced(mocker, tmp_path):
    client = fake_client(mocker)
    with pytest.raises(ValueError, match="MAX_LEADS=5"):
        pipeline.run(SAMPLE, settings=settings(max_leads=5), client=client, output_dir=tmp_path)
    client.messages.create.assert_not_called()


def test_live_mode_needs_a_key(tmp_path):
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        pipeline.run(SAMPLE, settings=settings(api_key=None), output_dir=tmp_path)


def test_missing_columns(tmp_path):
    bad = tmp_path / "bad.csv"
    bad.write_text("name,company\nAna,Acme\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing column"):
        pipeline.read_leads(bad)


def test_cli_demo_mode_without_recording(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", tmp_path)
    assert pipeline.main([str(SAMPLE)]) == 0
    out = capsys.readouterr().out
    assert "Processed 15 leads" in out and "No recorded demo response" in out


def test_cli_reports_bad_file(capsys):
    assert pipeline.main(["does-not-exist.csv"]) == 1
    assert "Error:" in capsys.readouterr().err

import csv
from pathlib import Path

import pytest

from agent import pipeline
from agent.config import Settings

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "sample_data" / "leads.csv"


def settings(**overrides):
    base = dict(api_key="fake-key-for-tests", model="claude-haiku-5-5", demo_mode=False, max_leads=50,
                minutes_per_lead_by_hand=8)
    return Settings(**{**base, **overrides})


def test_full_sample_run(site_echo_client, tmp_path):
    client = site_echo_client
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


def test_lead_cap_is_enforced(site_echo_client, tmp_path):
    client = site_echo_client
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


def test_demo_mode_shows_recorded_timing_not_replay_time(tmp_path, capsys):
    from agent import cache

    s = pipeline.summarize([], 0.5, settings(demo_mode=True))
    assert all(s[k] is None for k in pipeline.TIMING_FIELDS)  # no recording yet: shown as n/a, never as 0.5 s
    pipeline.write_report([], s, tmp_path / "report.html")
    assert "n/a" in (tmp_path / "report.html").read_text(encoding="utf-8")
    pipeline.print_summary(pipeline.RunResult([], s))
    assert "n/a" in capsys.readouterr().out

    timing = {"avg_seconds_per_lead": 6.2, "total_seconds": 31.0, "minutes_saved": 95.5}
    cache.put(pipeline.RECORDED_SUMMARY, {"leads": 0, "drafted": 0, **timing}, cache.DEMO_DIR)
    s = pipeline.summarize([], 0.5, settings(demo_mode=True))
    assert {k: s[k] for k in pipeline.TIMING_FIELDS} == timing

    cache.put(pipeline.RECORDED_SUMMARY, {"leads": 15, "drafted": 12, **timing}, cache.DEMO_DIR)
    s = pipeline.summarize([], 0.5, settings(demo_mode=True))  # a different CSV: the recording's timing is not its own
    assert all(s[k] is None for k in pipeline.TIMING_FIELDS)


def test_unpriced_model_reports_unknown_cost_not_zero(tmp_path, capsys):
    from agent.draft import LeadDraft

    row = LeadDraft(name="A", title="B", company="C", website="", last_contact_note="", cost_usd=None)
    s = pipeline.summarize([row], 1.0, settings())
    assert s["total_cost_usd"] is None and s["cost_per_draft_usd"] is None
    pipeline.print_summary(pipeline.RunResult([row], s))
    assert "Total cost: unknown" in capsys.readouterr().out


@pytest.mark.skipif(not (ROOT / "demo_cache" / "run_summary.json").exists(), reason="demo not recorded yet")
def test_recorded_demo_still_replays(monkeypatch, tmp_path):
    """Editing the prompt, the sample sites or the cleaner changes every cache key: re-record if this fails."""
    from agent import cache

    monkeypatch.setattr(cache, "DEMO_DIR", ROOT / "demo_cache")
    s = pipeline.run(SAMPLE, settings=settings(demo_mode=True), output_dir=tmp_path).summary
    assert (s["drafted"], s["failed"]) == (12, 3)

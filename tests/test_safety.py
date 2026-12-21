import re
from pathlib import Path

import pytest

from agent import pipeline
from agent.cost import cost_usd, estimate_run_usd

ROOT = Path(__file__).resolve().parent.parent


def test_no_code_path_can_send_email():
    sources = [p for p in ROOT.rglob("*.py") if not ({".venv", "tests"} & set(p.relative_to(ROOT).parts))]
    banned = re.compile(
        r"smtplib|email\.mime|sendgrid|mailgun|postmark|resend|send_message|send_email|sendmail|gmail", re.IGNORECASE
    )
    offenders = [p.name for p in sources if banned.search(p.read_text(encoding="utf-8"))]
    assert offenders == []


def test_cost_from_pricing_yaml():
    assert cost_usd("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert cost_usd("claude-sonnet-5-5", 1500, 350) == pytest.approx(0.0065)
    assert estimate_run_usd("claude-sonnet-5-5", 15) == pytest.approx(15 * 0.0109)
    assert estimate_run_usd("claude-unknown", 15) is None


@pytest.fixture
def big_csv(tmp_path):
    path = tmp_path / "big.csv"
    rows = ["name,title,company,website,last_contact_note"] + [f"Lead {i},CEO,Co {i},,note" for i in range(21)]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def live_env(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "false")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-key-for-tests")


def test_cli_asks_before_big_live_runs(big_csv, monkeypatch, mocker, capsys):
    live_env(monkeypatch)
    run = mocker.patch("agent.pipeline.run")
    monkeypatch.setattr("builtins.input", lambda q: "n")
    assert pipeline.main([str(big_csv)]) == 1
    run.assert_not_called()
    assert "Cancelled" in capsys.readouterr().out


def test_cli_no_keyboard_means_no(big_csv, monkeypatch, mocker):
    live_env(monkeypatch)
    run = mocker.patch("agent.pipeline.run")

    def no_stdin(q):
        raise EOFError

    monkeypatch.setattr("builtins.input", no_stdin)
    assert pipeline.main([str(big_csv)]) == 1
    run.assert_not_called()


def test_cli_yes_flag_skips_the_question(big_csv, monkeypatch, tmp_path, capsys):
    live_env(monkeypatch)
    monkeypatch.setattr(pipeline, "OUTPUT_DIR", tmp_path)
    monkeypatch.setattr("builtins.input", lambda q: pytest.fail("should not ask"))
    assert pipeline.main([str(big_csv), "--yes"]) == 0  # no websites, so nothing reaches the API
    assert "Drafted 0, failed 21" in capsys.readouterr().out


def test_cli_lead_cap(big_csv, monkeypatch, capsys):
    monkeypatch.setenv("MAX_LEADS", "10")
    assert pipeline.main([str(big_csv)]) == 1
    assert "MAX_LEADS=10" in capsys.readouterr().err


def test_csv_cells_cannot_become_formulas():
    assert pipeline.csv_safe("=HYPERLINK(\"http://x\")") == "'=HYPERLINK(\"http://x\")"
    assert pipeline.csv_safe("Hi Dana,") == "Hi Dana,"
    assert pipeline.csv_safe(3) == 3

"""Run every lead in a CSV through fetch and draft, then write the outputs.

CLI:  python -m agent.pipeline sample_data/leads.csv
"""

import argparse
import csv
import html
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

import anthropic

from agent import cache, sample_server
from agent.config import Settings, get_settings
from agent.cost import CONFIRM_OVER_LEADS, estimate_run_usd
from agent.draft import LeadDraft, draft_for_lead
from agent.fetch import fetch_site

OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output"
WORKERS = 4
REQUIRED_COLUMNS = {"name", "title", "company", "website", "last_contact_note"}


@dataclass
class RunResult:
    drafts: list[LeadDraft]
    summary: dict


def read_leads(csv_path) -> list[dict]:
    """Rows of the CSV as dicts. Raises ValueError if a required column is missing."""
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"The CSV is missing column(s): {', '.join(sorted(missing))}")
        return [row for row in reader if any((v or "").strip() for v in row.values())]


def check_run(leads: list[dict], settings: Settings) -> None:
    """Refuse runs over the lead cap, and live runs without a key, before anything is fetched or spent."""
    if len(leads) > settings.max_leads:
        raise ValueError(f"The file has {len(leads)} leads; the limit per run is MAX_LEADS={settings.max_leads}.")
    if not settings.demo_mode and not settings.api_key:
        raise ValueError("Live mode needs ANTHROPIC_API_KEY in .env (or set DEMO_MODE=true).")


def run(csv_path, progress_cb=None, settings: Settings | None = None, client=None, output_dir=None) -> RunResult:
    """Fetch and draft every lead, 4 at a time. progress_cb(done, total, draft) is called as each lead finishes."""
    settings = settings or get_settings()
    leads = read_leads(csv_path)
    check_run(leads, settings)
    if any(f"127.0.0.1:{sample_server.PORT}/" in (lead.get("website") or "") for lead in leads):
        sample_server.start()  # sample leads point at local fake sites; no-op if already served
    if not settings.demo_mode and client is None:
        client = anthropic.Anthropic(api_key=settings.api_key)

    def one(lead: dict) -> LeadDraft:
        started = time.perf_counter()
        row = draft_for_lead(lead, fetch_site(lead.get("website")), settings, client)
        row.seconds = round(time.perf_counter() - started, 2)
        return row

    started = time.perf_counter()
    drafts: list[LeadDraft] = [None] * len(leads)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(one, lead): i for i, lead in enumerate(leads)}
        for done, future in enumerate(as_completed(futures), start=1):
            drafts[futures[future]] = future.result()
            if progress_cb:
                progress_cb(done, len(leads), drafts[futures[future]])

    summary = summarize(drafts, time.perf_counter() - started, settings)
    output_dir = Path(output_dir or OUTPUT_DIR)
    write_csv(drafts, output_dir / "leads_enriched.csv")
    write_report(drafts, summary, output_dir / "report.html")
    return RunResult(drafts, summary)


RECORDED_SUMMARY = "run_summary"  # demo_cache/run_summary.json, written by scripts/record_demo.py
TIMING_FIELDS = ("avg_seconds_per_lead", "total_seconds", "minutes_saved")


def summarize(drafts: list[LeadDraft], wall_seconds: float, settings: Settings) -> dict:
    drafted = [d for d in drafts if not d.error]
    timed = drafted or drafts  # average over leads that did the full work
    costs = [d.cost_usd for d in drafts]
    priced = None not in costs  # a model missing from pricing.yaml makes the total unknown, not $0
    models = Counter(d.model for d in drafted if d.model)
    confidence = Counter(d.confidence for d in drafted)
    summary = {
        "mode": "demo" if settings.demo_mode else "live",
        "model": models.most_common(1)[0][0] if models else settings.model,
        "leads": len(drafts),
        "drafted": len(drafted),
        "failed": len(drafts) - len(drafted),
        "confidence": {level: confidence[level] for level in ("high", "medium", "low")},
        "avg_seconds_per_lead": round(sum(d.seconds for d in timed) / len(timed), 2) if timed else 0.0,
        "total_seconds": round(wall_seconds, 1),
        "total_cost_usd": round(sum(costs), 4) if priced else None,
        "cost_per_draft_usd": (round(sum(costs) / len(drafted), 4) if drafted else 0.0) if priced else None,
        # Estimate: research-and-write time by hand for each drafted lead, minus the wait for this run.
        # It leaves out the time a person spends reviewing drafts.
        "minutes_saved": max(0.0, round(len(drafted) * settings.minutes_per_lead_by_hand - wall_seconds / 60, 1)),
    }
    if settings.demo_mode:  # replaying takes a second and says nothing about real speed: use the recorded run's
        recorded = cache.get(RECORDED_SUMMARY, cache.DEMO_DIR) or {}
        same_run = (recorded.get("leads"), recorded.get("drafted")) == (len(drafts), len(drafted))
        summary.update({k: recorded.get(k) if same_run else None for k in TIMING_FIELDS})
    return summary


def _num(value, fmt: str) -> str:
    return "n/a" if value is None else format(value, fmt)


def _money(value, fmt: str = ".4f") -> str:
    return "unknown" if value is None else f"${value:{fmt}}"


def write_csv(drafts: list[LeadDraft], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{k: csv_safe(" | ".join(v) if isinstance(v, list) else v) for k, v in d.model_dump().items()} for d in drafts]
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(LeadDraft.model_fields))
        writer.writeheader()
        writer.writerows(rows)


def csv_safe(value):
    """Stop spreadsheet apps from running a cell as a formula (text from websites and the model is untrusted)."""
    return "'" + value if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r") else value


def write_report(drafts: list[LeadDraft], summary: dict, path: Path) -> None:
    """One self-contained HTML page: run summary on top, one card per lead. Everything is escaped."""
    e = html.escape
    conf = summary["confidence"]
    tiles = [
        ("Leads", f"{summary['drafted']} drafted / {summary['leads']}"),
        ("Avg seconds per lead", _num(summary["avg_seconds_per_lead"], ".1f")),
        ("Total cost", _money(summary["total_cost_usd"])),
        ("Minutes saved (est.)", _num(summary["minutes_saved"], ".0f")),
        ("Confidence", f"{conf['high']} high, {conf['medium']} medium, {conf['low']} low"),
    ]
    cards = []
    for d in drafts:
        if d.error:
            body = f'<p class="error">Not drafted: {e(d.error)}</p>'
        else:
            facts = "".join(
                f"<li>{e(f)}{' <span class=flag>not found on site</span>' if f in d.unverified_facts else ''}</li>"
                for f in d.facts_used
            ) + "".join(f"<li class=flag>{e(u)}</li>" for u in d.unverified_facts if u not in d.facts_used)
            body = (
                f"<p><b>Summary.</b> {e(d.company_summary)}</p><p><b>Likely pain point.</b> {e(d.likely_pain_point)}</p>"
                f'<div class="email"><p class="subject">{e(d.email_subject)}</p><pre>{e(d.email_body)}</pre></div>'
                f"<p><b>Facts used</b></p><ul>{facts}</ul>"
            )
        badge = d.confidence if not d.error else "failed"
        is_web = d.website.startswith(("http://", "https://"))  # never link javascript: or other schemes
        site = f'<a href="{e(d.website)}">{e(d.website)}</a>' if is_web else e(d.website or "no website")
        cards.append(
            f'<section class="card"><h2>{e(d.company)} <span class="badge {e(badge)}">{e(badge)}</span></h2>'
            f'<p class="who">{e(d.name)}, {e(d.title)} &middot; {site}</p>'
            f"{body}</section>"
        )
    note = "Demo mode: replayed a recorded live run, no API calls. Cost and timing are from that recording." if summary["mode"] == "demo" else ""
    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Lead follow-up drafts</title>
<style>
body{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;color:#111;background:#fff;max-width:900px;margin:2rem auto;padding:0 1rem;line-height:1.45}}
h1{{margin-bottom:.2rem}} .muted{{color:#666}} .tiles{{display:flex;flex-wrap:wrap;gap:.75rem;margin:1.25rem 0}}
.tile{{border:1px solid #ddd;border-radius:8px;padding:.6rem .9rem;min-width:150px}} .tile b{{display:block;font-size:1.3rem}}
.card{{border:1px solid #ddd;border-radius:8px;padding:1rem 1.25rem;margin:1rem 0}} .card h2{{font-size:1.15rem;margin:0}}
.who{{color:#555;margin:.25rem 0 .75rem}} .email{{border-left:3px solid #C8102E;padding:.25rem .9rem;background:#fafafa}}
.subject{{font-weight:600;margin:.4rem 0}} pre{{white-space:pre-wrap;font-family:inherit;margin:.4rem 0}}
.badge{{font-size:.75rem;border-radius:999px;padding:.1rem .55rem;vertical-align:middle;color:#fff;background:#888}}
.high{{background:#1a7f37}} .medium{{background:#b7791f}} .low,.failed{{background:#888}}
.error{{color:#C8102E}} .flag{{color:#C8102E;font-size:.8rem}}
</style></head><body>
<h1>Lead follow-up drafts</h1>
<p class="muted">Model {e(summary['model'])}, {e(summary['mode'])} mode. Drafts only: nothing was sent. {e(note)}</p>
<div class="tiles">{''.join(f'<div class="tile">{e(k)}<b>{e(v)}</b></div>' for k, v in tiles)}</div>
{''.join(cards)}
</body></html>"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")


def print_summary(result: RunResult) -> None:
    s = result.summary
    print(f"Processed {s['leads']} leads in {_num(s['total_seconds'], '')} s ({s['mode']} mode, {s['model']})")
    print(f"  Drafted {s['drafted']}, failed {s['failed']}")
    print(f"  Confidence: {s['confidence']['high']} high, {s['confidence']['medium']} medium, {s['confidence']['low']} low")
    print(f"  Avg seconds per lead: {_num(s['avg_seconds_per_lead'], '')}")
    cost_note = " (recorded run; nothing spent now)" if s["mode"] == "demo" else ""
    print(f"  Total cost: {_money(s['total_cost_usd'])}, {_money(s['cost_per_draft_usd'])} per draft{cost_note}")
    print(f"  Minutes saved (estimate, excludes review time): {_num(s['minutes_saved'], '')}")
    for d in result.drafts:
        if d.error:
            print(f"  Not drafted - {d.company}: {d.error}")


def _confirm(question: str) -> bool:
    try:
        return input(question).strip().lower() in {"y", "yes"}
    except EOFError:  # no one at the keyboard: treat as no
        return False


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Research leads and draft follow-up emails (drafts only, nothing is sent).")
    parser.add_argument("csv_path", help="CSV with columns: " + ", ".join(sorted(REQUIRED_COLUMNS)))
    parser.add_argument("--yes", action="store_true", help=f"skip the cost check for live runs over {CONFIRM_OVER_LEADS} leads")
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        leads = read_leads(args.csv_path)
        check_run(leads, settings)  # lead cap and key first, so nobody approves a cost for a run that cannot start
        n_leads = len(leads)
        if not settings.demo_mode and n_leads > CONFIRM_OVER_LEADS and not args.yes:
            estimate = estimate_run_usd(settings.model, n_leads)
            shown = f"about ${estimate:.2f}" if estimate is not None else "unknown (model not in pricing.yaml)"
            if not _confirm(f"{n_leads} leads on {settings.model}: estimated cost {shown}. Continue? [y/N] "):
                print("Cancelled. Nothing was fetched or spent.")
                return 1
        result = run(args.csv_path, lambda done, total, d: print(f"[{done}/{total}] {d.company}"), settings)
    except (ValueError, OSError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    print_summary(result)
    print(f"Wrote {OUTPUT_DIR / 'leads_enriched.csv'} and {OUTPUT_DIR / 'report.html'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

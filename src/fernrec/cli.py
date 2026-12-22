"""Command line entry point: `uv run fernrec <command>`. PLUMBING.

Commands
  demo      the whole loop on synthetic data, ending at the review page
  synth     write a synthetic dataset (CSV, OFX, QIF, ledger, truth) to data/synthetic/
  ingest    load a bank file and a ledger CSV into the SQLite store
  match     run the pipeline on what is in the store and save proposals
  review    start the review UI on http://127.0.0.1:8765
  chase     write chase-email drafts for overdue sales invoices (never sends)
  labels    empty sheet for labelling the stored bank lines by hand
  xero      copy invoices from a Xero organisation into the store (read-only)
  report    metrics for the stored run and decisions, against a truth or label file
  eval      run the pipeline on a synthetic seed and print the metrics report
"""

from __future__ import annotations

import argparse
import logging
from datetime import date
from pathlib import Path

from fernrec.config import PROJECT_ROOT, load_settings


def _cmd_synth(a: argparse.Namespace) -> None:
    from fernrec.synth import SynthConfig, generate
    from fernrec.synth.stress import generate_hard
    from fernrec.synth.writers import write_all

    ds = generate_hard(a.seed, a.months) if a.stress else generate(SynthConfig(seed=a.seed, months=a.months))
    paths = write_all(ds, Path(a.out))
    print(f"{len(ds.bank_lines)} bank lines, {len(ds.ledger_items)} ledger items, "
          f"{len(ds.truth.links)} true links")
    for k, p in paths.items():
        print(f"  {k}: {p}")


def _cmd_demo(a: argparse.Namespace) -> None:
    """Synthetic books, matched and ready to review. Always its own database, which is
    replaced each time, so it can never touch the one with real rows."""
    out = PROJECT_ROOT / "data" / "synthetic"
    db = PROJECT_ROOT / "data" / "processed" / "demo.db"
    db.unlink(missing_ok=True)
    main(["synth", "--seed", str(a.seed), "--stress", "--out", str(out)])
    main(["ingest", "--bank", str(out / "bank.csv"), "--ledger", str(out / "ledger.csv"), "--db", str(db)])
    main(["match", "--db", str(db)])
    main(["report", "--truth", str(out / "truth.csv"), "--db", str(db),
          "--title", f"Synthetic stress set, seed {a.seed}"])
    if not a.no_review:
        print(f"Review page: http://127.0.0.1:{a.port}  (Ctrl+C to stop)")
        main(["review", "--db", str(db), "--port", str(a.port)])


def _cmd_ingest(a: argparse.Namespace) -> None:
    from fernrec.ingest.csv_bank import PRESETS, balance_breaks, parse_bank_csv
    from fernrec.ingest.csv_ledger import parse_ledger_csv
    from fernrec.ingest.ofx import parse_ofx
    from fernrec.ingest.qif import parse_qif
    from fernrec.store import Store

    s = load_settings()
    with Store(a.db or s.db_path) as store:
        bank_path = Path(a.bank)
        suffix = bank_path.suffix.lower()
        if suffix in (".ofx", ".qfx"):
            lines = parse_ofx(bank_path, a.account)
        elif suffix == ".qif":
            lines = parse_qif(bank_path, a.account)
        else:
            parsed = parse_bank_csv(bank_path, PRESETS[a.format], a.account)
            breaks = balance_breaks(parsed)
            if breaks:
                print(f"WARNING: running balance breaks at rows {breaks[:10]} - export may be missing lines")
            lines = parsed.lines
        n_b = store.upsert_bank_lines(lines)
        n_l = store.upsert_ledger_items(parse_ledger_csv(Path(a.ledger))) if a.ledger else 0
        print(f"stored {n_b} bank lines, {n_l} ledger items in {store.path}")


def _cmd_match(a: argparse.Namespace) -> None:
    from fernrec.match.pipeline import run
    from fernrec.models import ProposalStatus
    from fernrec.store import Store

    s = load_settings()
    with Store(a.db or s.db_path) as store:
        llm = None
        if a.llm or s.llm_enabled:
            if not s.anthropic_api_key:
                raise SystemExit("ANTHROPIC_API_KEY not set in .env")
            from fernrec.llm.client import LlmMatcher

            llm = LlmMatcher.from_settings(s.anthropic_api_key, s.anthropic_model, s.llm_max_candidates)
        # A new run replaces the old one, but never a person's decision: approved lines and items
        # are taken out, and a rejected pairing is not proposed again.
        store.clear_undecided()
        decided = store.proposals()
        approved = [p for p in decided if p.status == ProposalStatus.APPROVED]
        done_lines = {b for p in approved for b in p.candidate.bank_ids}
        done_items = {x for p in approved for x in p.candidate.ledger_ids}
        rejected = {(p.candidate.bank_ids, p.candidate.ledger_ids)
                    for p in decided if p.status == ProposalStatus.REJECTED}
        result = run([b for b in store.bank_lines() if b.id not in done_lines],
                     [i for i in store.ledger_items() if i.id not in done_items], llm=llm)
        result.proposals = [p for p in result.proposals
                            if (p.candidate.bank_ids, p.candidate.ledger_ids) not in rejected]
        for p in result.proposals:
            store.save_proposal(p, result.run_id)
        print(f"run {result.run_id}: {len(result.proposals)} proposals, "
              f"{len(result.unexplained_bank)} lines unexplained")


def _cmd_review(a: argparse.Namespace) -> None:
    import uvicorn

    from fernrec.review.app import create_app
    from fernrec.store import Store

    s = load_settings()
    with Store(a.db or s.db_path) as store:
        uvicorn.run(create_app(store, s.reviewer_name), host="127.0.0.1", port=a.port)


def _cmd_chase(a: argparse.Namespace) -> None:
    from fernrec.chase.drafts import draft_chases, write_drafts
    from fernrec.store import Store

    s = load_settings()
    with Store(a.db or s.db_path) as store:
        today = date.fromisoformat(a.today) if a.today else date.today()
        drafts = draft_chases(store.ledger_items(), store.proposals(), today)
        for d in drafts:
            store.save_chase_draft(d.ledger_id, d.stage, d.subject, d.body)
        paths = write_drafts(drafts, Path(a.out) if a.out else s.private_dir / "drafts")
        print(f"{len(drafts)} drafts written (NOT sent): {paths[0].parent if paths else '-'}")


def _cmd_report(a: argparse.Namespace) -> None:
    from fernrec.eval.metrics import compute_metrics
    from fernrec.ingest.truth_csv import parse_truth_csv
    from fernrec.report import render_markdown
    from fernrec.store import Store

    s = load_settings()
    with Store(a.db or s.db_path) as store:
        truth = parse_truth_csv(Path(a.truth))
        lines = store.bank_lines()
        unlabelled = {b.id for b in lines} - {b for b, _ in truth.links} - set(truth.expected_unmatched)
        if unlabelled:
            raise SystemExit(f"{len(unlabelled)} bank lines have no label in {a.truth}; "
                             "label them or ingest fewer lines")
        m = compute_metrics(store.proposals(), truth, store.decisions(), len(lines), s.manual_seconds_per_line)
        print(render_markdown(m, a.title))


def _cmd_labels(a: argparse.Namespace) -> None:
    from fernrec.ingest.truth_csv import write_label_sheet
    from fernrec.store import Store

    with Store(a.db or load_settings().db_path) as store:
        n = write_label_sheet(store.bank_lines(), Path(a.out))
    print(f"{n} bank lines to label in {a.out}")


def _cmd_xero(a: argparse.Namespace) -> None:
    import httpx

    from fernrec.store import Store
    from fernrec.xero.pull import get_token, pull_invoices

    s = load_settings()
    with httpx.Client(timeout=30) as http, Store(a.db or s.db_path) as store:
        n = pull_invoices(http, get_token(http, s, input), store, a.organisation)
    print(f"stored {n} invoices and bills from {a.organisation}")


def _cmd_eval(a: argparse.Namespace) -> None:
    from fernrec.eval.metrics import compute_metrics
    from fernrec.match.pipeline import run
    from fernrec.report import render_markdown
    from fernrec.synth import SynthConfig, generate
    from fernrec.synth.stress import generate_hard

    ds = generate_hard(a.seed, a.months) if a.stress else generate(SynthConfig(seed=a.seed, months=a.months))
    result = run(ds.bank_lines, ds.ledger_items)
    m = compute_metrics(result.proposals, ds.truth, [], len(ds.bank_lines),
                        load_settings().manual_seconds_per_line)
    print(render_markdown(m, f"Synthetic seed {a.seed}{' (stress set)' if a.stress else ''}"))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="fernrec", description="Bank reconciliation assistant")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("synth", help="generate synthetic data")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--months", type=int, default=6)
    p.add_argument("--out", default=str(PROJECT_ROOT / "data" / "synthetic"))
    p.add_argument("--stress", action="store_true", help="missing bills, twin bills, typos, weak references")
    p.set_defaults(fn=_cmd_synth)

    p = sub.add_parser("demo", help="synthetic books, matched, then the review page")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-review", action="store_true", help="stop after the report")
    p.set_defaults(fn=_cmd_demo)

    p = sub.add_parser("ingest", help="load bank + ledger files into SQLite")
    p.add_argument("--bank", required=True)
    p.add_argument("--ledger")
    p.add_argument("--account", default="CURRENT")
    p.add_argument("--format", default="synthetic", help="CSV preset name")
    p.add_argument("--db")
    p.set_defaults(fn=_cmd_ingest)

    p = sub.add_parser("match", help="run the matching pipeline")
    p.add_argument("--llm", action="store_true", help="send leftovers to Claude")
    p.add_argument("--db")
    p.set_defaults(fn=_cmd_match)

    p = sub.add_parser("review", help="start the review UI")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--db")
    p.set_defaults(fn=_cmd_review)

    p = sub.add_parser("chase", help="draft chase emails (never sends)")
    p.add_argument("--today", help="YYYY-MM-DD, default today")
    p.add_argument("--out")
    p.add_argument("--db")
    p.set_defaults(fn=_cmd_chase)

    p = sub.add_parser("report", help="metrics for the stored run against a truth or label file")
    p.add_argument("--truth", required=True, help="CSV: bank_id, ledger_id, scenario, unmatched_reason")
    p.add_argument("--title", default="Stored run")
    p.add_argument("--db")
    p.set_defaults(fn=_cmd_report)

    p = sub.add_parser("labels", help="write an empty sheet for labelling bank lines by hand")
    p.add_argument("--out", required=True)
    p.add_argument("--db")
    p.set_defaults(fn=_cmd_labels)

    p = sub.add_parser("xero", help="copy invoices from Xero into the store (read-only)")
    p.add_argument("--organisation", required=True, help="exact name, e.g. \"Demo Company (UK)\"")
    p.add_argument("--db")
    p.set_defaults(fn=_cmd_xero)

    p = sub.add_parser("eval", help="pipeline + metrics on a synthetic seed")
    p.add_argument("--seed", type=int, default=11)
    p.add_argument("--months", type=int, default=6)
    p.add_argument("--stress", action="store_true", help="use the stress set")
    p.set_defaults(fn=_cmd_eval)

    a = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    a.fn(a)


if __name__ == "__main__":
    main()

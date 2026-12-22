"""How the matcher degrades as the books get worse. PLUMBING. Synthetic data only.

  uv run python scripts/robustness.py run --seeds 900 901 ... --out data/synthetic/robustness.csv
  uv run python scripts/robustness.py show data/synthetic/robustness.csv      tables for docs/ROBUSTNESS.md
  uv run python scripts/robustness.py options --seeds 960 961 ...           the open choices in D-023
  uv run python scripts/robustness.py plot data/synthetic/robustness.csv      docs/img/robustness.png

Each condition damages every seed's clean and stress set in one way (fernrec.synth.corrupt) at 5%,
15% and 30%, or in all fifteen ways at once at 1%, 2% and 5% each. Rates, seeds and measures were
fixed in docs/DECISIONS.md D-021 and D-022 before the runs. One row per condition, pooled over seeds.
"""

from __future__ import annotations

import argparse
import csv
import logging
import random
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from fernrec.match.expected import expected_cash_pence
from fernrec.match.pipeline import PipelineResult, run
from fernrec.models import BankLine, LedgerItem, Proposal, ProposalStatus, Stage
from fernrec.synth import SynthConfig, SynthDataset, generate
from fernrec.synth.corrupt import CORRUPTIONS, corrupt
from fernrec.synth.stress import generate_hard

Matcher = Callable[[list[BankLine], list[LedgerItem]], PipelineResult]
IMG = Path(__file__).resolve().parents[1] / "docs" / "img" / "robustness.png"
LABELS = {k: label for k, (label, _) in CORRUPTIONS.items()} | {
    "none": "No added damage", "new_supplier_names": "All suppliers renamed", "all_at_once": "All fifteen at once"}
CONDITIONS: list[tuple[str, float]] = [
    ("none", 0.0), *((k, r) for k in CORRUPTIONS for r in (0.05, 0.15, 0.30)), ("new_supplier_names", 1.0),
    *(("all_at_once", r) for r in (0.01, 0.02, 0.05))]
COUNTS = ["lines", "matchable", "auto_matchable", "auto", "wrong", "links", "ok_links", "in_queue", "queue",
          "wrong_pence"]


def measure(ds: SynthDataset, matcher: Matcher = run) -> Counter[str]:
    """Raw counts for one dataset. A line is wrong unless its set of links is exactly right."""
    result = matcher(ds.bank_lines, ds.ledger_items)
    true, got, offered = defaultdict(set), defaultdict(set), defaultdict(list)
    for b, lid in ds.truth.links:
        true[b].add(lid)
    wrong_pence = 0
    links = ok_links = 0
    for p in result.proposals:
        for b in p.candidate.bank_ids:
            offered[b].append(set(p.candidate.ledger_ids))
        if p.status == ProposalStatus.AUTO_MATCHED:
            for link in p.links:
                got[link.bank_id].add(link.ledger_id)
                links += 1
                if link.ledger_id in true[link.bank_id]:
                    ok_links += 1
                else:
                    wrong_pence += link.amount_pence
    matchable = {b for b, items in true.items() if items}
    return Counter({
        "lines": len(ds.bank_lines), "matchable": len(matchable), "auto_matchable": len(matchable & set(got)),
        "auto": len(got), "wrong": sum(got[b] != true[b] for b in list(got)), "links": links, "ok_links": ok_links,
        "in_queue": sum(b not in got and true[b] in offered[b] for b in matchable),
        "queue": sum(p.status == ProposalStatus.NEEDS_REVIEW for p in result.proposals), "wrong_pence": wrong_pence})


def _interval(per_seed: list[Counter[str]]) -> tuple[float, float]:
    """95% bootstrap interval for wrong / auto-matched lines. Whole seeds are resampled, because
    errors inside one set of books are not independent."""
    rng = random.Random(0)
    rates = []
    for _ in range(2_000):
        pick = rng.choices(per_seed, k=len(per_seed))
        rates.append(sum(c["wrong"] for c in pick) / max(1, sum(c["auto"] for c in pick)))
    rates.sort()
    return rates[50], rates[1949]


def cmd_run(a: argparse.Namespace) -> None:
    logging.disable(logging.WARNING)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(["base", "damage", "rate", "seeds", "months", *COUNTS, "wrong_rate_low", "wrong_rate_high"])
        for base in ("clean", "stress"):
            sets = [generate_hard(s, a.months) if base == "stress" else generate(SynthConfig(seed=s, months=a.months))
                    for s in a.seeds]
            for kind, rate in CONDITIONS:
                kinds = list(CORRUPTIONS) if kind == "all_at_once" else [] if kind == "none" else [kind]
                per_seed = [measure(corrupt(ds, kinds, rate)) for ds in sets]
                total = sum(per_seed, Counter())
                low, high = _interval(per_seed)
                out.writerow([base, kind, rate, f"{min(a.seeds)}-{max(a.seeds)}", a.months,
                              *(total[c] for c in COUNTS), f"{low:.5f}", f"{high:.5f}"])
                f.flush()
                print(f"{base} {kind} {rate}: {total['wrong']} wrong of {total['auto']} auto-matched", flush=True)


def _send_to_review(result: PipelineResult, doubtful: Callable[[Proposal], bool]) -> PipelineResult:
    for p in result.proposals:
        if p.status == ProposalStatus.AUTO_MATCHED and doubtful(p):
            p.status = ProposalStatus.NEEDS_REVIEW
    return result


def _keep(bank: list[BankLine], ledger: list[LedgerItem]) -> PipelineResult:
    return run(bank, ledger)


def _ignore_balances(bank: list[BankLine], ledger: list[LedgerItem]) -> PipelineResult:
    return run(bank, [replace(i, amount_due_pence=None) for i in ledger])


def _hidden_twin(bank: list[BankLine], ledger: list[LedgerItem]) -> PipelineResult:
    """A match without an exact reference needs a person if the same contact has another bill for the
    same cash that only its AmountDue rules out."""
    items = {i.id: i for i in ledger}
    twins = defaultdict(set)
    for i in ledger:
        if i.outstanding_pence < expected_cash_pence(i):
            twins[i.contact_name, i.direction, expected_cash_pence(i)].add(i.id)

    def doubtful(p: Proposal) -> bool:
        c = p.candidate
        chosen = [items[x] for x in c.ledger_ids]
        return c.stage != Stage.DETERMINISTIC and not c.features.get("retention") and any(
            twins[i.contact_name, i.direction, expected_cash_pence(i)] - {i.id} for i in chosen)
    return _send_to_review(run(bank, ledger), doubtful)


def _need_reference(bank: list[BankLine], ledger: list[LedgerItem]) -> PipelineResult:
    """One line to one bill is automatic only with some reference."""
    return _send_to_review(run(bank, ledger), lambda p: p.candidate.stage == Stage.FUZZY
                           and not p.candidate.features.get("ref_sim"))


def cmd_options(a: argparse.Namespace) -> None:
    logging.disable(logging.WARNING)
    options = {"A keep": _keep, "B ignore AmountDue": _ignore_balances, "C hidden twin to review": _hidden_twin,
               "D need a reference": _need_reference}
    print("| Stress set plus | Option | Auto-match rate | Wrong / auto-matched lines | Proposals to review |")
    print("|---|---|---|---|---|")
    sets = [generate_hard(s, a.months) for s in a.seeds]
    for kind in ("none", "wrong_amount_due", "missing_bill", "missing_but_repeated"):
        books = [corrupt(ds, [] if kind == "none" else [kind], 0.15) for ds in sets]
        for name, matcher in options.items():
            n = sum((measure(ds, matcher) for ds in books), Counter())
            print(f"| {LABELS[kind]} | {name} | {100 * n['auto_matchable'] / n['matchable']:.1f}% | "
                  f"{n['wrong']} / {n['auto']:,} | {n['queue']:,} |", flush=True)


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def cmd_show(a: argparse.Namespace) -> None:
    for base in ("clean", "stress"):
        print(f"\n{base} set\n\n| Damage | Rows hit | Auto-match rate | Wrong / auto-matched lines | Accuracy "
              "| Error rate, 95% interval | Not matched, but right answer queued |\n|---|---|---|---|---|---|---|")
        for r in _read(a.csv):
            if r["base"] == base:
                n = {c: int(r[c]) for c in COUNTS}
                print(f"| {LABELS[r['damage']]} | {100 * float(r['rate']):.0f}% | "
                      f"{100 * n['auto_matchable'] / n['matchable']:.1f}% | {n['wrong']:,} / {n['auto']:,} | "
                      f"{100 - 100 * n['wrong'] / n['auto']:.2f}% | {100 * float(r['wrong_rate_low']):.2f}% to "
                      f"{100 * float(r['wrong_rate_high']):.2f}% | "
                      f"{n['in_queue']:,} / {n['matchable'] - n['auto_matchable']:,} |")


def cmd_plot(a: argparse.Namespace) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rows = [r for r in _read(a.csv) if r["base"] == a.base]
    x = {"rate": {}, "wrong": {}}
    for r in rows:
        key = (r["damage"], float(r["rate"]))
        x["rate"][key] = 100 * int(r["auto_matchable"]) / int(r["matchable"])
        x["wrong"][key] = 1000 * int(r["wrong"]) / int(r["auto"])
    order = sorted(CORRUPTIONS, key=lambda k: (x["wrong"][k, 0.30], -x["rate"][k, 0.30]))
    ink, muted, grid = "#191919", "#666666", "#e4e4e4"
    shades = {0.05: "#8fbdf0", 0.15: "#257de0", 0.30: "#0f3f78"}
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 10, "text.color": ink, "axes.labelcolor": muted,
                         "xtick.color": muted, "ytick.color": ink, "axes.edgecolor": grid})
    fig, axes = plt.subplots(1, 2, figsize=(10, 6.4), sharey=True)
    panels = (("wrong", "Wrong per 1,000 auto-matched lines"), ("rate", "Auto-match rate, %"))
    for ax, (measure_name, title) in zip(axes, panels, strict=True):
        values = x[measure_name]
        ax.axvline(values["none", 0.0], color=muted, linewidth=1, linestyle="--", zorder=1)
        for y, kind in enumerate(order):
            points = [values[kind, r] for r in shades]
            ax.plot([min(points), max(points)], [y, y], color=grid, linewidth=2, zorder=1)
            for rate, colour in shades.items():
                ax.scatter(values[kind, rate], y, s=64, color=colour, edgecolor="white", linewidth=1.5, zorder=3,
                           label=f"{rate:.0%} of rows hit" if y == 0 else None, clip_on=False)
        ax.set_title(title, loc="left", fontsize=10.5)
        ax.set_axisbelow(True)
        ax.grid(axis="x", color=grid, linewidth=0.8)
        ax.tick_params(length=0)
        ax.tick_params(axis="y", pad=10)
        ax.spines[["top", "right", "left"]].set_visible(False)
    axes[0].set_xlim(left=0)
    axes[1].set_xlim(right=100)
    axes[0].set_yticks(range(len(order)), [LABELS[k] for k in order])
    axes[0].legend(loc="lower right", frameon=False, fontsize=9)
    seeds, months = rows[0]["seeds"], rows[0]["months"]
    fig.suptitle(f"{a.title}\nSynthetic {a.base} set, seeds {seeds}, {months} months each. "
                 "Dashed line: no added damage.", x=0.01, ha="left", fontsize=11.5)
    fig.tight_layout()
    fig.savefig(a.img, dpi=150)
    print(f"wrote {a.img}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("run")
    p.add_argument("--seeds", type=int, nargs="+", required=True)
    p.add_argument("--months", type=int, default=12)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("options")
    p.add_argument("--seeds", type=int, nargs="+", required=True)
    p.add_argument("--months", type=int, default=12)
    p.set_defaults(fn=cmd_options)
    p = sub.add_parser("show")
    p.add_argument("csv", type=Path)
    p.set_defaults(fn=cmd_show)
    p = sub.add_parser("plot")
    p.add_argument("csv", type=Path)
    p.add_argument("--base", choices=("clean", "stress"), default="stress")
    p.add_argument("--img", type=Path, default=IMG)
    p.add_argument("--title",
                   default="Bad payments mostly cost automation. Bills missing from the ledger cause wrong matches.")
    p.set_defaults(fn=cmd_plot)
    a = parser.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()

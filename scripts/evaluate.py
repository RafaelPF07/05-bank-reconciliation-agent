"""Reproduce every number and figure in the README and LOG. PLUMBING. Synthetic data only.

  uv run python scripts/evaluate.py table --seeds 11 23 [--months 6] [--hard]
  uv run python scripts/evaluate.py scenarios --seeds 11 23 [--hard]   lines per scenario, pooled
  uv run python scripts/evaluate.py sweep                              threshold sweep, seed 7 only
  uv run python scripts/evaluate.py features                           blocking recall, name scorers, seed 7
  uv run python scripts/evaluate.py bench                              subset-sum nodes and pipeline time
  uv run python scripts/evaluate.py plots --seeds 11 23                figures into docs/img/

--hard uses the stress set (fernrec.synth.stress): missing bills, twin bills, typos, weak
references. Tuning uses seed 7 only. "Line" always means a bank line.
"""

from __future__ import annotations

import argparse
import random
import time
from collections import Counter
from itertools import pairwise
from pathlib import Path

from rapidfuzz import fuzz

from fernrec.eval.metrics import Metrics, compute_metrics
from fernrec.match.assignment import SubsetSearchLimits, search_subsets
from fernrec.match.confidence import ThresholdPolicy, choose_auto_threshold
from fernrec.match.fuzzy import FuzzyConfig, candidate_pairs, name_similarity
from fernrec.match.normalise import bank_text, normalise_name
from fernrec.match.pipeline import PipelineConfig, run
from fernrec.models import Candidate, GroundTruth
from fernrec.synth import SynthConfig, SynthDataset, generate
from fernrec.synth.stress import generate_hard

IMG = Path(__file__).resolve().parents[1] / "docs" / "img"
TUNING_SEED = 7
Scored = list[tuple[float, bool, str]]  # confidence, correct, stage


def dataset(seed: int, months: int, hard: bool) -> SynthDataset:
    return generate_hard(seed, months) if hard else generate(SynthConfig(seed=seed, months=months))


def evaluate(ds: SynthDataset) -> Metrics:
    result = run(ds.bank_lines, ds.ledger_items)
    return compute_metrics(result.proposals, ds.truth, [], len(ds.bank_lines))


def is_correct(c: Candidate, truth: GroundTruth) -> bool:
    """Exactly right: every line in the candidate has exactly this set of ledger items."""
    return all({lid for b, lid in truth.links if b == bid} == set(c.ledger_ids) for bid in c.bank_ids)


def all_candidates(ds: SynthDataset) -> Scored:
    """Every candidate the pipeline produces, with the review threshold turned off."""
    result = run(ds.bank_lines, ds.ledger_items, PipelineConfig(policy=ThresholdPolicy(review_threshold=0.0)))
    return [(p.confidence, is_correct(p.candidate, ds.truth), p.candidate.stage.value) for p in result.proposals]


def cmd_table(a: argparse.Namespace) -> None:
    print("| Seed | Lines | Matchable | Auto-matched | Rate | Link precision | Line accuracy | Review queue |"
          " Matchable, no proposal |")
    print("|---|---|---|---|---|---|---|---|---|")
    totals: Counter[str] = Counter()
    for seed in a.seeds:
        ds = dataset(seed, a.months, a.hard)
        result = run(ds.bank_lines, ds.ledger_items)
        m = compute_metrics(result.proposals, ds.truth, [], len(ds.bank_lines))
        auto = {(x.bank_id, x.ledger_id) for p in result.proposals if p.status == "auto_matched" for x in p.links}
        proposed = {b for p in result.proposals for b in p.candidate.bank_ids}
        lines = {b for b, _ in auto}
        matchable = {b for b, _ in ds.truth.links}
        n = {"lines": len(ds.bank_lines), "matchable": len(matchable), "auto": len(lines & matchable),
             "links": len(auto), "ok_links": len(auto & ds.truth.links), "auto_all": len(lines),
             "ok_lines": round(m.line_accuracy * len(lines)), "queue": m.review_queue_size,
             "missed": len(matchable - proposed)}
        totals.update(n)
        print(_row(str(seed), n))
    if len(a.seeds) > 1:
        print(_row("all", dict(totals)))


def _row(name: str, n: dict[str, int]) -> str:
    def pct(x: int, y: int) -> str:
        return f"{100 * x / y:.1f}%" if y else "n/a"
    return (f"| {name} | {n['lines']} | {n['matchable']} | {n['auto']} | {pct(n['auto'], n['matchable'])} | "
            f"{pct(n['ok_links'], n['links'])} ({n['ok_links']}/{n['links']}) | "
            f"{pct(n['ok_lines'], n['auto_all'])} ({n['ok_lines']}/{n['auto_all']}) | {n['queue']} | {n['missed']} |")


def cmd_scenarios(a: argparse.Namespace) -> None:
    totals: dict[str, Counter[str]] = {}
    for seed in a.seeds:
        for tag, row in evaluate(dataset(seed, a.months, a.hard)).per_scenario.items():
            totals.setdefault(tag, Counter()).update(
                {k: int(row[k]) for k in ("lines", "auto_lines", "wrong_auto_lines", "review_lines")})
    print("| Scenario | Lines | Auto-matched | of which wrong | To review | No proposal |\n|---|---|---|---|---|---|")
    for tag, c in sorted(totals.items()):
        rest = c["lines"] - c["auto_lines"] - c["review_lines"]
        print(f"| {tag} | {c['lines']} | {c['auto_lines']} | {c['wrong_auto_lines']} | {c['review_lines']} | {rest} |")


def cmd_sweep(a: argparse.Namespace) -> None:
    pool = [c for hard in (False, True) for c in all_candidates(dataset(TUNING_SEED, 24, hard))]
    conf, ok = [c for c, _, _ in pool], [k for _, k, _ in pool]
    print(f"Seed {TUNING_SEED}, 24 months, clean + stress sets: {len(pool)} candidates, {len(pool) - sum(ok)} wrong")
    print("| Threshold | At or above | Wrong | Precision |\n|---|---|---|---|")
    for t in (0.40, 0.50, 0.55, 0.70, 0.90, 0.95, 0.97, 0.98, 0.99, 0.995):
        kept = [k for c, k in zip(conf, ok, strict=True) if c >= t]
        print(f"| {t} | {len(kept)} | {len(kept) - sum(kept)} | {sum(kept) / len(kept):.4f} |")
    print(f"choose_auto_threshold at 99%: {choose_auto_threshold(conf, ok, 0.99):.4f}; "
          f"at 100%: {choose_auto_threshold(conf, ok, 1.0):.4f}; policy uses {ThresholdPolicy().auto_threshold}")


def _auc(true: list[float], false: list[float]) -> float:
    """P(a true pair scores above a false one), ties counting half."""
    return sum((t > f) + 0.5 * (t == f) for t in true for f in false) / (len(true) * len(false))


def cmd_features(a: argparse.Namespace) -> None:
    for hard in (False, True):
        ds = dataset(TUNING_SEED, 24, hard)
        per_line = Counter(b for b, _ in ds.truth.links)
        per_item = Counter(lid for b, lid in ds.truth.links if ds.truth.scenario[b] != "retention_release")
        pairs = {(b, lid) for b, lid in ds.truth.links if per_line[b] == 1 and per_item[lid] == 1}
        kept = {(c.bank_ids[0], c.ledger_ids[0])
                for c in candidate_pairs(ds.bank_lines, ds.ledger_items, FuzzyConfig())}
        lost = Counter(ds.truth.scenario[b] for b, _ in pairs - kept)
        print(f"blocking recall ({'stress' if hard else 'clean'}, one-to-one pairs, default config): "
              f"{len(pairs & kept)}/{len(pairs)} = {len(pairs & kept) / len(pairs):.4f}; lost {dict(lost)}; "
              f"{len(kept)} pairs kept of {len(ds.bank_lines) * len(ds.ledger_items)}")
    ds = dataset(TUNING_SEED, 24, True)
    contact = {i.id: i.contact_name for i in ds.ledger_items}
    names = sorted(set(contact.values()))
    truth = {(b, contact[lid]) for b, lid in ds.truth.links}
    scorers = {
        "name_similarity (used)": name_similarity,
        "fuzz.ratio": lambda b, c: fuzz.ratio(normalise_name(b), normalise_name(c)) / 100,
        "fuzz.partial_ratio": lambda b, c: fuzz.partial_ratio(normalise_name(b), normalise_name(c)) / 100,
        "fuzz.token_set_ratio": lambda b, c: fuzz.token_set_ratio(normalise_name(b), normalise_name(c)) / 100,
        "fuzz.WRatio": lambda b, c: fuzz.WRatio(normalise_name(b), normalise_name(c)) / 100,
    }
    linked = {b for b, _ in ds.truth.links}
    print("| Name scorer | AUC | Lowest true | Highest false | Mean false |\n|---|---|---|---|---|")
    for label, scorer in scorers.items():
        true, false = [], []
        for line in ds.bank_lines:
            if line.id in linked:
                for name in names:
                    (true if (line.id, name) in truth else false).append(scorer(bank_text(line), name))
        print(f"| {label} | {_auc(true, false):.4f} | {min(true):.2f} | {max(false):.2f} | "
              f"{sum(false) / len(false):.2f} |")


def cmd_bench(a: argparse.Namespace) -> None:
    print("40 open bills, target = sum of k random ones, 20 trials per row (random.Random(1)), max_nodes 200,000")
    print("| Amounts | k | Median nodes | Max nodes | Budget hit | True subset found | Unique | Max ms |")
    print("|---|---|---|---|---|---|---|---|")
    rng = random.Random(1)
    for label, step in (("to the penny", 1), ("whole pounds", 100)):
        for k in (2, 4, 6):
            nodes, times, hit, found, unique = [], [], 0, 0, 0
            for _ in range(20):
                amounts = [rng.randint(5_000, 450_000) // step * step for _ in range(40)]
                chosen = tuple(sorted(rng.sample(range(40), k)))
                t0 = time.perf_counter()
                r = search_subsets(sum(amounts[i] for i in chosen), amounts, SubsetSearchLimits())
                times.append(time.perf_counter() - t0)
                nodes.append(r.nodes)
                hit += r.budget_hit
                found += chosen in r.solutions
                unique += r.solutions == [chosen] and not r.budget_hit
            print(f"| {label} | {k} | {sorted(nodes)[10]:,} | {max(nodes):,} | {hit}/20 | {found}/20 | "
                  f"{unique}/20 | {1000 * max(times):.0f} |")
    amounts = [2 * rng.randint(2_500, 225_000) for _ in range(40)]
    for target in (500_001, 1_000_001, 1_500_001):  # all bills even, target odd: no solution
        t0 = time.perf_counter()
        r = search_subsets(target, amounts, SubsetSearchLimits())
        print(f"no possible answer, target {target}: {r.nodes:,} nodes, budget hit {r.budget_hit}, "
              f"{1000 * (time.perf_counter() - t0):.0f} ms")
    for months in (12, 24):
        for hard in (False, True):
            ds = dataset(TUNING_SEED, months, hard)
            best = min(_timed(ds) for _ in range(3))
            print(f"pipeline, {months} months{' stress' if hard else ''}: {len(ds.bank_lines)} lines, "
                  f"{len(ds.ledger_items)} items, best of 3: {best:.2f} s")


def _timed(ds: SynthDataset) -> float:
    t0 = time.perf_counter()
    run(ds.bank_lines, ds.ledger_items)
    return time.perf_counter() - t0


def cmd_plots(a: argparse.Namespace) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    blue, orange, ink, muted, grid = "#257de0", "#f47230", "#191919", "#666666", "#e4e4e4"
    plt.rcParams.update({"font.family": "sans-serif", "font.size": 10, "axes.edgecolor": grid, "axes.labelcolor": muted,
                         "xtick.color": muted, "ytick.color": muted, "text.color": ink, "axes.spines.top": False,
                         "axes.spines.right": False, "figure.facecolor": "#ffffff", "axes.facecolor": "#ffffff",
                         "axes.axisbelow": True})
    IMG.mkdir(parents=True, exist_ok=True)

    # 1. Score histograms, tuning seed: every same-direction pair whose amount fits at all.
    ds = dataset(TUNING_SEED, 24, True)
    pairs = candidate_pairs(ds.bank_lines, ds.ledger_items, FuzzyConfig(min_score=0.0, top_k=10_000))
    split: dict[bool, list[float]] = {True: [], False: []}
    for c in pairs:
        split[(c.bank_ids[0], c.ledger_ids[0]) in ds.truth.links].append(c.score)
    fig, axes = plt.subplots(2, 1, figsize=(7, 4.6), sharex=True)
    panels = ((True, blue, "True pairs"), (False, orange, "False pairs"))
    for ax, (truth, colour, label) in zip(axes, panels, strict=True):
        ax.hist(split[truth], bins=[k / 40 for k in range(41)], color=colour, rwidth=0.9)
        ax.set_title(f"{label} (n = {len(split[truth])})", loc="left", fontsize=10)
        ax.axvline(FuzzyConfig().min_score, color=muted, linewidth=1, linestyle="--")
        ax.set_ylabel("pairs")
        ax.grid(axis="y", color=grid)
    axes[0].text(FuzzyConfig().min_score + 0.01, axes[0].get_ylim()[1] * 0.85, "min_score", color=muted, fontsize=9)
    axes[1].set_xlabel("stage 2 score")
    fig.suptitle("Stage 2 scores separate true from false pairs, but not completely\n"
                 f"Synthetic stress set, seed {TUNING_SEED}, 24 months (the tuning seed)",
                 x=0.01, ha="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(IMG / "score_histogram.png", dpi=150)

    # 2. Reliability diagram on the seeds given (held-out ones for the README).
    pool = [c for seed in a.seeds for hard in (False, True) for c in all_candidates(dataset(seed, a.months, hard))]
    edges = [0.0, 0.2, 0.4, 0.6, 0.8, 0.97, 1.0001]
    fig, ax = plt.subplots(figsize=(6, 5))
    ax.plot([0, 1], [0, 1], color=muted, linewidth=1, linestyle="--")
    ax.text(0.62, 0.55, "perfect calibration", color=muted, fontsize=9, rotation=38)
    print("| Confidence bin | Candidates | Mean confidence | Fraction correct |\n|---|---|---|---|")
    xs, ys = [], []
    for lo, hi in pairwise(edges):
        members = [(c, k) for c, k, _ in pool if lo <= c < hi]
        if not members:
            print(f"| {lo:.2f} to {min(hi, 1):.2f} | 0 | - | - |")
            continue
        x, y = sum(c for c, _ in members) / len(members), sum(k for _, k in members) / len(members)
        print(f"| {lo:.2f} to {min(hi, 1):.2f} | {len(members)} | {x:.3f} | {y:.3f} |")
        xs.append(x)
        ys.append(y)
        ax.annotate(f"n = {len(members)}", (x, y), textcoords="offset points",
                    xytext=(-8 if lo == 0.8 else 0, 9 if y < 0.1 else -18),
                    ha="right" if lo == 0.8 else "center", fontsize=9)
    ax.plot(xs, ys, color=blue, linewidth=0, marker="o", markersize=8, clip_on=False)
    ax.set(xlim=(0, 1), ylim=(0, 1), xlabel="mean confidence in bin", ylabel="fraction of candidates exactly right")
    ax.grid(color=grid)
    ax.set_title(f"Reliability of the confidence score\nSynthetic, clean + stress sets, "
                 f"{len(a.seeds)} seeds from {min(a.seeds)} to {max(a.seeds)}", loc="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(IMG / "reliability.png", dpi=150)
    brier = sum((c - k) ** 2 for c, k, _ in pool) / len(pool)
    print(f"Brier score {brier:.4f} over {len(pool)} candidates; wrote {IMG}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True)
    commands = {"table": cmd_table, "scenarios": cmd_scenarios, "sweep": cmd_sweep, "features": cmd_features,
                "bench": cmd_bench, "plots": cmd_plots}
    for name, fn in commands.items():
        p = sub.add_parser(name)
        if name in ("table", "scenarios", "plots"):
            p.add_argument("--seeds", type=int, nargs="+", required=True)
            p.add_argument("--months", type=int, default=6)
        if name in ("table", "scenarios"):
            p.add_argument("--hard", action="store_true")
        p.set_defaults(fn=fn)
    a = parser.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()

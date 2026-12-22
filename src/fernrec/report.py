"""Render a Metrics object as Markdown. PLUMBING (the numbers come from eval.metrics, core)."""

from __future__ import annotations

from fernrec.eval.metrics import Metrics


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def render_markdown(m: Metrics, title: str = "Reconciliation run") -> str:
    lines = [
        f"# {title}",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Bank lines | {m.n_bank_lines} |",
        f"| Lines with a true match | {m.n_matchable_lines} |",
        f"| Auto-match rate | {_pct(m.auto_match_rate)} |",
        f"| Auto-match precision (links) | {_pct(m.auto_precision)} |",
        f"| Auto-match recall (links) | {_pct(m.auto_recall)} |",
        f"| Line accuracy (exact link set) | {_pct(m.line_accuracy)} |",
        f"| Review queue size | {m.review_queue_size} |",
        f"| Human agreement with proposals | {_pct(m.human_agreement)} |",
        f"| Minutes saved (estimate) | {'n/a' if m.minutes_saved is None else f'{m.minutes_saved:.0f}'} |",
    ]
    if m.per_scenario:
        keys = sorted({k for v in m.per_scenario.values() for k in v})
        lines += ["", "## By scenario", "", "| Scenario | " + " | ".join(keys) + " |",
                  "|---|" + "---|" * len(keys)]
        for name in sorted(m.per_scenario):
            row = m.per_scenario[name]
            lines.append(f"| {name} | " + " | ".join(f"{row.get(k, float('nan')):.3f}" for k in keys) + " |")
    if m.notes:
        lines += ["", "## Notes and assumptions", ""] + [f"- {n}" for n in m.notes]
    return "\n".join(lines) + "\n"

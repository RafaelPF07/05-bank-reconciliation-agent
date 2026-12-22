"""Evaluation metrics. CORE.

Definitions (pair level: a "link" is one (bank_id, ledger_id) pair):
  auto links    A = links in proposals with status AUTO_MATCHED
  true links    T = ground-truth links
  precision     |A & T| / |A|           (of what we auto-matched, how much was right)
  recall        |A & T| / |T|           (of all true links, how many we auto-matched)
  auto-match rate (line level) = bank lines with at least one auto link / bank lines that
                  have a true match (exclude expected_unmatched lines from the denominator)
  line accuracy  a bank line is correct only if its auto link SET equals its true link set
                  (a batch payment with 4 of 5 bills right is wrong). Denominator: lines with
                  at least one auto link, including fee lines that should have had none
  human agreement = approved / (approved + rejected) for reviewed proposals
  time saved    = correct auto lines x manual_seconds_per_line
                  - proposals sent to review x mean measured review seconds
                  (None until enough reviews have been timed)
State the time-saved assumptions next to the number, every time.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from fernrec.models import Decision, GroundTruth, Proposal, ProposalStatus


@dataclass
class Metrics:
    n_bank_lines: int
    n_matchable_lines: int
    auto_match_rate: float
    auto_precision: float
    auto_recall: float
    line_accuracy: float
    review_queue_size: int
    human_agreement: float | None
    minutes_saved: float | None
    per_scenario: dict[str, dict[str, float]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def precision_recall(predicted: set[tuple[str, str]], truth: set[tuple[str, str]]) -> tuple[float, float]:
    """Return (precision, recall) of a set of links.

    Empty cases: precision of an empty prediction set is 1.0 (nothing claimed, nothing
    wrong), and recall of an empty truth set is 1.0 (nothing to find). compute_metrics adds
    a note when the first happens, so nobody is fooled by a perfect precision on nothing.
    """
    hits = len(predicted & truth)
    precision = hits / len(predicted) if predicted else 1.0
    recall = hits / len(truth) if truth else 1.0
    return precision, recall


def _ratio(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def compute_metrics(proposals: list[Proposal], truth: GroundTruth, decisions: list[Decision],
                    n_bank_lines: int, manual_seconds_per_line: float = 90.0,
                    min_timed_reviews: int = 10) -> Metrics:
    """Fill a Metrics object, including the same measures per truth.scenario.

    Time saved stays None below min_timed_reviews: one quick click is not a measurement.
    """
    auto = [p for p in proposals if p.status == ProposalStatus.AUTO_MATCHED]
    auto_links = {(link.bank_id, link.ledger_id) for p in auto for link in p.links}
    precision, recall = precision_recall(auto_links, truth.links)

    predicted_by_line: dict[str, set[str]] = defaultdict(set)
    true_by_line: dict[str, set[str]] = defaultdict(set)
    for bank_id, ledger_id in auto_links:
        predicted_by_line[bank_id].add(ledger_id)
    for bank_id, ledger_id in truth.links:
        true_by_line[bank_id].add(ledger_id)
    auto_lines, matchable = set(predicted_by_line), set(true_by_line)
    correct_lines = {b for b in auto_lines if predicted_by_line[b] == true_by_line.get(b, set())}

    # What a person had or still has to look at. A decision changes a proposal's status, so
    # decided ones are counted through their decision.
    final = {d.proposal_id: d for d in decisions}  # the last decision on a proposal wins
    pending = [p for p in proposals if p.status == ProposalStatus.NEEDS_REVIEW]
    sent_to_review = {p.id for p in pending} | set(final)
    review_lines = {b for p in proposals if p.id in sent_to_review for b in p.candidate.bank_ids}

    approved = sum(d.approved for d in final.values())
    human_agreement = approved / len(final) if final else None
    timed = [d.seconds_spent for d in final.values() if d.seconds_spent is not None]
    minutes_saved = None
    if timed and len(timed) >= min_timed_reviews:
        saved = len(correct_lines) * manual_seconds_per_line
        spent = len(sent_to_review) * sum(timed) / len(timed)
        minutes_saved = (saved - spent) / 60

    by_scenario: dict[str, set[str]] = defaultdict(set)
    for bank_id, tag in truth.scenario.items():
        by_scenario[tag].add(bank_id)
    per_scenario = {}
    for tag, lines in by_scenario.items():
        tag_auto = {link for link in auto_links if link[0] in lines}
        tag_truth = {link for link in truth.links if link[0] in lines}
        tag_precision, tag_recall = precision_recall(tag_auto, tag_truth)
        auto_here = lines & auto_lines
        per_scenario[tag] = {
            "lines": float(len(lines)),
            "auto_lines": float(len(auto_here)),
            "wrong_auto_lines": float(len(auto_here - correct_lines)),
            "review_lines": float(len((lines & review_lines) - auto_here)),
        }
        # Left out when undefined: a scenario with no auto links has no precision, and one with
        # no true links (fees) has no recall. The report prints n/a.
        if tag_auto:
            per_scenario[tag]["precision"] = tag_precision
        if tag_truth:
            per_scenario[tag]["recall"] = tag_recall

    false_on_unmatchable = len(auto_lines - matchable)
    untouched = matchable - auto_lines - review_lines
    notes = [
        f"Auto-match rate = lines with at least one auto link / lines with a true match = "
        f"{len(auto_lines & matchable)} / {len(matchable)}.",
        f"Precision = correct auto links / auto links = {len(auto_links & truth.links)} / {len(auto_links)}.",
        f"Recall = correct auto links / true links = {len(auto_links & truth.links)} / {len(truth.links)}.",
        f"Line accuracy = lines whose auto link set is exactly right / lines with an auto link = "
        f"{len(correct_lines)} / {len(auto_lines)}.",
        f"Lines with no true match (fees, transfers) are not in the auto-match rate; "
        f"{false_on_unmatchable} of {n_bank_lines - len(matchable)} were wrongly auto-matched.",
        f"Review queue counts proposals; they cover {len(review_lines)} distinct bank lines.",
        f"Matchable lines with neither an auto-match nor a review proposal: {len(untouched)}.",
    ]
    if not auto_links:
        notes.append("Nothing was auto-matched, so precision is 100% by convention, not by merit.")
    if minutes_saved is None:
        notes.append(f"Time saved is not reported: {len(timed)} timed reviews, at least {min_timed_reviews} needed.")
    else:
        notes.append(f"Time saved assumes {manual_seconds_per_line:g} s per line by hand and uses the mean of "
                     f"{len(timed)} measured review times for all {len(sent_to_review)} reviewed proposals.")
    return Metrics(
        n_bank_lines=n_bank_lines,
        n_matchable_lines=len(matchable),
        auto_match_rate=_ratio(len(auto_lines & matchable), len(matchable)),
        auto_precision=precision,
        auto_recall=recall,
        line_accuracy=_ratio(len(correct_lines), len(auto_lines)),
        review_queue_size=len(pending),
        human_agreement=human_agreement,
        minutes_saved=minutes_saved,
        per_scenario=per_scenario,
        notes=notes,
    )

"""Core tests on small hand-made cases. Every bug found on seed 7 has a case here.

Amounts are in pence. Names are invented. Nothing here depends on the synthetic generator.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from itertools import permutations

import pytest

from fernrec.eval.metrics import compute_metrics, precision_recall
from fernrec.match import assignment, confidence, deterministic, fuzzy
from fernrec.match.pipeline import run
from fernrec.models import (
    BankLine,
    Candidate,
    Decision,
    GroundTruth,
    LedgerItem,
    LedgerKind,
    Link,
    Proposal,
    ProposalStatus,
    Stage,
)

pytestmark = pytest.mark.core
CFG = fuzzy.FuzzyConfig()
POLICY = confidence.ThresholdPolicy()
DAY0 = date(2026, 5, 1)


def bill(id_: str, gross: int, number: str = "", contact: str = "Harrow Timber Supplies Ltd", day: int = 0,
         kind: LedgerKind = LedgerKind.BILL, currency: str = "GBP", foreign: int | None = None,
         retention_bp: int = 0, cis_bp: int | None = None, reference: str = "") -> LedgerItem:
    issue = DAY0 + timedelta(days=day)
    return LedgerItem(id=id_, kind=kind, contact_name=contact, number=number or f"HT-{id_}", issue_date=issue,
                      due_date=issue + timedelta(days=30), net_pence=gross, vat_pence=0, gross_pence=gross,
                      currency=currency, foreign_gross_minor=foreign, retention_rate_bp=retention_bp,
                      cis_rate_bp=cis_bp, reference=reference)


def paid(id_: str, amount: int, text: str = "HARROW TIMBER", day: int = 20) -> BankLine:
    return BankLine(id_, "A", DAY0 + timedelta(days=day), amount, text)


# ---- stage 1 --------------------------------------------------------------------------------
def test_stage1_duplicate_payment_is_left_for_a_person() -> None:
    lines = [paid("B1", -5000, "HARROW TIMBER HT-101"), paid("B2", -5000, "HARROW TIMBER HT-101", day=22)]
    res = deterministic.match_deterministic(lines, [bill("L1", 5000, "HT-101")])
    assert res.candidates == [] and len(res.unmatched_bank) == 2 and len(res.unmatched_ledger) == 1


def test_stage1_window_and_reference_rules() -> None:
    item = bill("L1", 5000, "HT-101")  # due on day 30, so the window is day -7 to day 90
    for day, expected in ((-8, 0), (-7, 1), (90, 1), (91, 0)):
        res = deterministic.match_deterministic([paid("B1", -5000, "HARROW HT101", day)], [item])
        assert len(res.candidates) == expected, day
    no_ref = [paid("B1", -5000, "HARROW TIMBER PAYMENT")]
    assert deterministic.match_deterministic(no_ref, [item]).candidates == []
    loose = deterministic.DeterministicRules(require_reference=False)
    assert len(deterministic.match_deterministic(no_ref, [item], loose).candidates) == 1


def test_stage1_direction_matters() -> None:
    refund_line = paid("B1", 5000, "HARROW HT-101")
    assert deterministic.match_deterministic([refund_line], [bill("L1", 5000, "HT-101")]).candidates == []


# ---- stage 2 features -----------------------------------------------------------------------
@pytest.mark.parametrize(("text", "contact", "score"), [
    ("HARROW TIMBER SUPPL HT-9", "Harrow Timber Supplies Ltd", (2 + 1 + 0.95) / 4),  # last word truncated
    ("D PENLOW", "Penlow Plastering", 2 / 3),  # first word counts double, second is missing
    ("KBM LTD INVOICE", "Kestrel Builders Merchants Ltd", 0.85),  # initials
    ("BWPS", "Brightwater Plumbing Supplies", 0.85),  # BW + P + S
    ("HMRC CIS 0626", "HM Revenue & Customs", 0.85),  # HM + R + C
    ("SERVICE CHARGES", "Harrow Timber Supplies Ltd", 0.0),
    ("", "Harrow Timber Supplies Ltd", 0.0),
])
def test_name_similarity_by_hand(text: str, contact: str, score: float) -> None:
    assert fuzzy.name_similarity(text, contact) == pytest.approx(score)


@pytest.mark.parametrize(("text", "score"), [
    ("HARROW HT-04471", 1.0), ("HARROW ht4471", 1.0), ("HARROW INV HT-04471", 1.0),
    ("HARROW 4471", 0.9),  # letters missing
    ("HARROW HT-0447", 0.7),  # last digit missing
    ("HARROW HT-04472", 0.0),  # one digit different is a different invoice, not a near miss
    ("HARROW PAYMENT", 0.0),
])
def test_reference_similarity_by_hand(text: str, score: float) -> None:
    assert fuzzy.reference_similarity(text, bill("L1", 1, "HT-04471")) == score


def test_foreign_total_in_the_bank_text_counts_as_a_reference() -> None:
    item = bill("L1", 149_940, "FT 5211", currency="EUR", foreign=176_400)
    assert fuzzy.reference_similarity("AZULEJOS EUR 1764.00", item) == 1.0
    assert fuzzy.reference_similarity("AZULEJOS EUR 1765.00", item) == 0.0


def test_amount_fit_by_hand() -> None:
    gbp = bill("L1", 100_000)
    assert fuzzy.amount_fit(-100_000, gbp, CFG) == 1.0
    assert fuzzy.amount_fit(-100_001, gbp, CFG) == fuzzy.NEAR_FIT
    assert fuzzy.amount_fit(-100_500, gbp, CFG) == pytest.approx(fuzzy.NEAR_FIT / 2)  # 0.5% of a 1% allowance
    assert fuzzy.amount_fit(-95_000, gbp, CFG) == 0.0  # the FX tolerance must not leak to GBP
    eur = bill("L2", 100_000, currency="EUR", foreign=117_000)
    assert fuzzy.amount_fit(-97_500, eur, CFG) == pytest.approx(0.75)  # 2.5% of a 5% allowance
    assert fuzzy.amount_fit(-94_000, eur, CFG) == 0.0
    cis = bill("L3", 1_000_000, cis_bp=2000)
    assert fuzzy.amount_fit(-800_000, cis, CFG) == 1.0
    assert fuzzy.amount_fit(-1_000_000, cis, CFG) == fuzzy.ALTERNATIVE_AMOUNT_FIT  # deduction forgotten


def test_date_fit_by_hand() -> None:
    item = bill("L1", 1)  # issued day 0, due day 30, full marks to day 60, zero at day 120
    fits = {day: fuzzy.date_fit(DAY0 + timedelta(days=day), item) for day in (-30, -15, 0, 60, 90, 120)}
    assert fits == {-30: 0.0, -15: 0.5, 0: 1.0, 60: 1.0, 90: 0.5, 120: 0.0}


# ---- stage 2 candidates ---------------------------------------------------------------------
def test_impossible_date_is_blocked_unless_the_reference_is_quoted() -> None:
    """Bug: a June direct debit was offered a bill issued the next January."""
    item = bill("L1", 36_000, "HT-900", day=200)
    assert fuzzy.candidate_pairs([paid("B1", -36_000, "HARROW TIMBER")], [item], CFG) == []
    assert len(fuzzy.candidate_pairs([paid("B1", -36_000, "HARROW TIMBER HT-900")], [item], CFG)) == 1


def test_quoting_a_bill_that_is_not_in_the_ledger_blocks_auto_match() -> None:
    """Bug: a line quoting HT-7853 (never entered) scored 0.96 against bill HT-7833."""
    c, = fuzzy.candidate_pairs([paid("B1", -36_000, "HARROW TIMBER HT-7853")], [bill("L1", 36_000, "HT-7833")], CFG)
    assert c.features["ref_conflict"] == 1.0
    assert confidence.decide(confidence.confidence(c), c, 36_000) != ProposalStatus.AUTO_MATCHED


def test_twin_bills_are_a_coin_toss() -> None:
    """Bug: two identical open bills scored 0.95 and looked right only because of id order."""
    items = [bill("L1", 36_000, "HT-1001"), bill("L2", 36_000, "HT-2002", day=3)]
    cands = fuzzy.candidate_pairs([paid("B1", -36_000)], items, CFG)
    assert [c.features["margin"] for c in cands] == [0.0, 0.0]
    assert all(confidence.confidence(c) == pytest.approx(0.5, abs=0.01) for c in cands)
    assert "close rival" in cands[0].explanation


def test_greedy_can_be_suboptimal() -> None:
    """Greedy takes B1-L1 (0.90), which leaves B2 nothing: total 0.90. The best assignment is
    B1-L2 + B2-L1: 0.80 + 0.80 = 1.60. The Hungarian algorithm would find it."""
    scores = {("B1", "L1"): 0.90, ("B1", "L2"): 0.80, ("B2", "L1"): 0.80}
    cands = [Candidate((b,), (lid,), Stage.FUZZY, score=s) for (b, lid), s in scores.items()]
    greedy = sum(c.score for c in fuzzy.one_to_one(cands))
    optimal = max(sum(scores.get(pair, 0.0) for pair in zip(("B1", "B2"), order, strict=True))
                  for order in permutations(("L1", "L2")))
    assert greedy == pytest.approx(0.90) and optimal == pytest.approx(1.60)


# ---- stage 3 --------------------------------------------------------------------------------
def test_search_reports_a_budget_hit_and_find_subsets_then_returns_nothing() -> None:
    amounts = [500, *range(2, 400, 2)]
    limits = assignment.SubsetSearchLimits(max_nodes=50, max_solutions=10_000)
    result = assignment.search_subsets(500, amounts, limits)
    assert result.budget_hit and result.nodes == 50 and (0,) in result.solutions
    assert assignment.find_subsets(500, amounts, limits) == []  # found one, but cannot call it unique


def test_pruning_proves_there_is_no_answer_cheaply() -> None:
    result = assignment.search_subsets(10**9, [3 * k + 1 for k in range(40)])
    assert result == assignment.SubsetSearch([], 1, False)


def test_zero_and_negative_amounts_are_ignored() -> None:
    assert assignment.find_subsets(300, [0, 100, 200, -50]) == [(1, 2)]
    assert assignment.find_subsets(0, [100]) == []


def test_batch_is_auto_matched_only_if_unique() -> None:
    line = paid("B1", -50_000, "HARROW TIMBER STATEMENT")
    c, = assignment.batch_payment_candidates(line, [bill("L1", 10_000), bill("L2", 40_000), bill("L3", 33_333)])
    assert c.ledger_ids == ("L1", "L2") and c.features["unique"] == 1.0
    assert confidence.confidence(c) >= POLICY.auto_threshold
    rivals = assignment.batch_payment_candidates(
        line, [bill("L1", 10_000), bill("L2", 40_000), bill("L3", 20_000), bill("L4", 30_000)])
    assert len(rivals) == 2 and all(confidence.confidence(r) <= 0.5 for r in rivals)


def test_one_bill_for_the_full_amount_makes_a_batch_ambiguous() -> None:
    items = [bill("L1", 10_000), bill("L2", 40_000), bill("L3", 50_000)]
    c, = assignment.batch_payment_candidates(paid("B1", -50_000), items)
    assert c.ledger_ids == ("L1", "L2") and c.features["unique"] == 0.0


def test_batch_never_mixes_suppliers() -> None:
    items = [bill("L1", 10_000), bill("L2", 40_000, contact="Quarry Lane Aggregates Ltd")]
    assert assignment.batch_payment_candidates(paid("B1", -50_000), items) == []


def test_retention_release_longer_than_max_items() -> None:
    """Ten bills of 10,000 + k pounds at 5%: the release is the sum of ten retentions."""
    bills = [bill(f"L{k:02d}", 1_000_000 + 100 * k, day=10 * k, retention_bp=500, cis_bp=0) for k in range(10)]
    release = sum(50_000 + 5 * k for k in range(10))
    assert release == 500_225
    lines = [paid(f"B{k:02d}", -(950_000 + 95 * k), f"HARROW TIMBER HT-L{k:02d}", day=10 * k + 9) for k in range(10)]
    result = run([*lines, paid("B99", -release, "HARROW TIMBER RETENTION RELEASE", day=150)], bills)
    p = next(p for p in result.proposals if p.candidate.bank_ids == ("B99",))
    assert set(p.candidate.ledger_ids) == {b.id for b in bills}
    assert p.status == ProposalStatus.AUTO_MATCHED
    assert sum(link.amount_pence for link in p.links) == release  # retentions, not the bills' cash


def test_retention_on_an_unpaid_twin_is_not_released() -> None:
    """Bug (first held-out run, stress seeds 102, 103, 116): the release was matched to a run of
    bills that contained an unpaid twin instead of the paid original."""
    bills = [bill(f"L{k}", 1_000_000 + 10_000 * k, day=10 * k, retention_bp=500, cis_bp=0) for k in range(8)]
    twin = bill("L0T", bills[0].gross_pence, day=5, retention_bp=500, cis_bp=0)
    lines = [paid(f"B{k}", -bills[k].gross_pence * 95 // 100, f"HARROW TIMBER HT-L{k}", day=10 * k + 9)
             for k in range(8)]
    release = paid("B99", -sum(b.gross_pence * 5 // 100 for b in bills), "HARROW TIMBER RETENTION RELEASE", day=120)
    result = run([*lines, release], [*bills, twin])
    p, = [p for p in result.proposals if p.candidate.bank_ids == ("B99",)]
    assert set(p.candidate.ledger_ids) == {b.id for b in bills}


def test_release_that_needs_an_unpaid_bill_is_only_a_guess() -> None:
    open_bills = [bill("L1", 1_000_000, retention_bp=500), bill("L2", 400_000, retention_bp=500)]
    c, = assignment.batch_payment_candidates(paid("B1", -70_000, day=200), open_bills)
    assert c.features["unique"] == 0.0 and "no payment found" in c.explanation


def test_very_late_payment_without_a_reference_goes_to_review() -> None:
    """Bug (same run, seed 116): the real bill was missing from the ledger, and a 115-day-old
    bill for the same round amount was auto-matched at 0.985."""
    c, = fuzzy.candidate_pairs([paid("B1", -82_800, "HARROW TIMBER", day=115)], [bill("L1", 82_800)], CFG)
    assert confidence.decide(confidence.confidence(c), c, 82_800) == ProposalStatus.NEEDS_REVIEW


def _paid_up(id_: str, gross: int, day: int) -> LedgerItem:
    """A bill whose cash part is paid, so only its 5% retention is outstanding."""
    return replace(bill(id_, gross, day=day, retention_bp=500), amount_due_pence=gross // 20)


def test_scattered_retention_set_is_only_a_guess() -> None:
    """Bug (seed 7 stress, 24 months): four bills spread over 14 months hit a total by accident."""
    items = [_paid_up("L1", 1_000_000, 0), _paid_up("L2", 1_111_100, 30), _paid_up("L3", 1_400_000, 60)]
    run_of_two, = assignment.batch_payment_candidates(paid("B1", -105_555, day=200), items)
    assert run_of_two.ledger_ids == ("L1", "L2") and run_of_two.features["unique"] == 1.0
    scattered, = assignment.batch_payment_candidates(paid("B1", -120_000, day=200), items)
    assert scattered.ledger_ids == ("L1", "L3") and scattered.features["unique"] == 0.0


def test_batch_line_quoting_an_unknown_invoice_goes_to_review() -> None:
    line = paid("B1", -50_000, "HARROW TIMBER HT-7030")
    c, = assignment.batch_payment_candidates(line, [bill("L1", 10_000, "HT-1001"), bill("L2", 40_000, "HT-1002")])
    assert c.features["ref_conflict"] == 1.0
    assert confidence.decide(confidence.confidence(c), c, 50_000) != ProposalStatus.AUTO_MATCHED


def test_instalments_quoting_other_invoices_go_to_review() -> None:
    """Bug: two payments quoting HT-201 and HT-202 (never entered) add up to HT-555 and were
    auto-matched to it at 0.991. Batches had this check from the start; instalments did not."""
    item = bill("L1", 100_000, "HT-555")
    others = [paid("B1", -30_000, "HARROW TIMBER HT-201"), paid("B2", -70_000, "HARROW TIMBER HT-202", day=25)]
    p, = run(others, [item]).proposals
    assert p.candidate.features["ref_conflict"] == 1.0 and p.status == ProposalStatus.NEEDS_REVIEW
    silent = [replace(b, description="HARROW TIMBER") for b in others]
    p, = run(silent, [item]).proposals
    assert p.status == ProposalStatus.AUTO_MATCHED

def test_a_damaged_reference_does_not_outweigh_an_exact_one_elsewhere() -> None:
    """Bug (robustness run, seeds 900 to 919): the line quotes HT-1755, whose amount was keyed wrongly.
    HT-17559 has the right amount, and HT-1755 also looks like it with a digit missing. That scored
    0.984 and was auto-matched: +2.1 points for the damaged reference nearly paid for the conflict."""
    items = [bill("L1", 45_000, "HT-1755"), bill("L2", 54_000, "HT-17559")]
    p, = run([paid("B1", -54_000, "HARROW TIMBER SUPPLIES HT-1755")], items).proposals
    assert p.candidate.ledger_ids == ("L2",) and p.candidate.features["ref_conflict"] == 1.0
    assert p.confidence == pytest.approx(0.8808, abs=1e-4)  # -14 + 6 + 10 + 4 - 4 = 2 points
    assert p.status == ProposalStatus.NEEDS_REVIEW


def test_retention_stays_open_only_if_it_was_withheld() -> None:
    item = bill("L1", 1_000_000, retention_bp=500)
    c = Candidate(("B1",), ("L1",), Stage.DETERMINISTIC)
    held = assignment.retention_still_held([c], {"B1": paid("B1", -950_000)}, {"L1": item})
    assert [i.outstanding_pence for i in held] == [50_000]
    assert assignment.retention_still_held([c], {"B1": paid("B1", -1_000_000)}, {"L1": item}) == []


def test_deposit_and_completion_pay_one_house() -> None:
    sale = bill("L1", 35_000_000, "INV-0007", "Marlow Law LLP", kind=LedgerKind.SALES_INVOICE,
                reference="PLOT ELM-02/3")
    lines = [paid("B1", 500_000, "MARLOW LAW RESERVATION PLOT ELM-02/3", day=-40),
             paid("B2", 34_500_000, "MARLOW LAW COMPLETION ELM-02/3", day=7)]
    c, = assignment.partial_payment_candidates(sale, lines)
    assert c.bank_ids == ("B1", "B2") and c.features["ref_sim"] == 1.0
    alone, = assignment.partial_payment_candidates(sale, lines[:1])
    assert alone.features["part_payment"] == 1.0
    assert confidence.decide(confidence.confidence(alone), alone, 500_000) == ProposalStatus.NEEDS_REVIEW


def test_two_groups_claiming_one_bill_both_go_to_review() -> None:
    def group(bid: str, lids: tuple[str, ...], **f: float) -> Candidate:
        return Candidate((bid,), lids, Stage.ASSIGNMENT, {"unique": 1.0, **f})

    flagged = assignment.flag_conflicts(
        [group("B1", ("L1", "L2")), group("B2", ("L2", "L3")), group("B3", ("L4", "L5"))])
    assert [c.features["unique"] for c in flagged] == [0.0, 0.0, 1.0]
    separate = assignment.flag_conflicts([group("B1", ("L1", "L2")), group("B2", ("L1", "L2"), retention=1.0)])
    assert [c.features["unique"] for c in separate] == [1.0, 1.0]  # a bill's cash and its retention


def test_unsure_stage2_guess_does_not_hide_a_rival_from_stage3() -> None:
    """Bug: a 41% guess used up bill HT-1755, so the instalments that quoted HT-1755 looked
    like a unique match for its twin HT-17559 and were auto-matched to the wrong bill."""
    twins = [bill("L1", 661_800, "HT-1755", day=15), bill("L2", 661_800, "HT-17559", day=12)]
    lines = [paid("B1", -330_900, "HARROW TIMBER HT-1755", day=30),
             paid("B2", -330_900, "HARROW TIMBER HT-1755", day=60),
             paid("B3", -661_800, "HARROW TIMBER", day=80)]
    result = run(lines, twins)
    auto = {(link.bank_id, link.ledger_id) for p in result.proposals if p.status == ProposalStatus.AUTO_MATCHED
            for link in p.links}
    assert not auto & {("B1", "L2"), ("B2", "L2")}
    offered = {(p.candidate.bank_ids, p.candidate.ledger_ids) for p in result.proposals}
    assert (("B1", "B2"), ("L1",)) in offered  # the right answer is in the queue


def test_unfinished_search_is_never_unique(caplog: pytest.LogCaptureFixture) -> None:
    items = [bill(f"L{k:02d}", 10_000 + 7 * k * k) for k in range(20)]
    line = paid("B1", -(items[0].gross_pence + items[1].gross_pence))
    cands = assignment.batch_payment_candidates(line, items, assignment.SubsetSearchLimits(max_nodes=5))
    assert cands and all(c.features["unique"] == 0.0 for c in cands)  # found, but the search gave up
    assert "stopped at 5 nodes" in caplog.text


def test_bill_with_only_retention_left_takes_no_instalments() -> None:
    assert assignment.partial_payment_candidates(_paid_up("L1", 1_000_000, 0), [paid("B1", -20_000)]) == []


def test_llm_answers_only_ever_go_to_review() -> None:
    def confident_llm(line: BankLine, items: list[LedgerItem]) -> Candidate | None:
        if line.id == "B2":
            return None
        return Candidate((line.id,), (items[0].id,), Stage.LLM, {"llm_confidence": 1.0}, 1.0, "sure")

    lines = [paid("B1", -7_000, "UNKNOWN PAYEE"), paid("B2", -12, "SERVICE CHARGES")]
    result = run(lines, [bill("L1", 5_000)], llm=confident_llm)
    assert [(p.candidate.stage, p.status) for p in result.proposals] == [(Stage.LLM, ProposalStatus.NEEDS_REVIEW)]
    assert [b.id for b in result.unexplained_bank] == ["B2"]


def test_allocation_adds_up_to_the_line() -> None:
    items = [bill("L1", 1_000_000, retention_bp=500), bill("L2", 400_000, retention_bp=500)]
    assert assignment.allocate_pence(-70_000, items) == [50_000, 20_000]
    assert assignment.allocate_pence(-1_330_000, items) == [950_000, 380_000]


# ---- confidence and policy ------------------------------------------------------------------
def _fuzzy(**f: float) -> float:
    base = {"name_sim": 1.0, "ref_sim": 0.0, "amount_fit": 1.0, "date_fit": 1.0, "margin": 0.5}
    return confidence.confidence(Candidate(("B",), ("L",), Stage.FUZZY, base | f))


def test_confidence_by_hand() -> None:
    assert _fuzzy() == pytest.approx(0.9975, abs=1e-4)  # -14 + 6 + 10 + 4 = 6 points
    assert _fuzzy(margin=0.1) == pytest.approx(0.9975 * 0.75, abs=1e-4)  # half of a decisive lead
    assert _fuzzy(amount_fit=fuzzy.NEAR_FIT, ref_sim=1.0) < POLICY.auto_threshold  # a penny out: a person looks
    assert _fuzzy(amount_fit=fuzzy.ALTERNATIVE_AMOUNT_FIT) < POLICY.auto_threshold  # unusual amount: same
    assert _fuzzy(name_sim=0.0) == pytest.approx(0.5)  # right amount from an unknown payee


def test_threshold_never_splits_ties() -> None:
    assert confidence.choose_auto_threshold([0.9, 0.9, 0.8], [True, False, True], 0.99) == 1.01
    assert confidence.choose_auto_threshold([0.9, 0.9, 0.8, 0.8], [True, True, True, False], 0.75) == 0.8
    assert confidence.choose_auto_threshold([], [], 0.99) == 1.01


# ---- metrics --------------------------------------------------------------------------------
def _auto(pid: str, bank: str, *ledger: str, status: ProposalStatus = ProposalStatus.AUTO_MATCHED) -> Proposal:
    return Proposal(pid, Candidate((bank,), ledger, Stage.FUZZY), 0.99, status,
                    links=[Link(bank, x, 1) for x in ledger])


def test_metrics_with_errors_reviews_and_timing() -> None:
    truth = GroundTruth({("B1", "L1"), ("B2", "L2"), ("B2", "L3"), ("B3", "L4"), ("B4", "L5")}, {"B5": "bank_fee"},
                        {"B1": "exact", "B2": "batch", "B3": "exact", "B4": "exact", "B5": "fee"})
    props = [_auto("p1", "B1", "L1"), _auto("p2", "B2", "L2", "L9"), _auto("p3", "B5", "L8"),
             _auto("p4", "B3", "L4", status=ProposalStatus.APPROVED),
             _auto("p5", "B3", "L7", status=ProposalStatus.REJECTED)]
    decisions = [Decision("p4", True, "r", "t1", seconds_spent=20), Decision("p5", False, "r", "t2", seconds_spent=10)]
    assert compute_metrics(props, truth, decisions, 5).minutes_saved is None  # two timings prove nothing
    m = compute_metrics(props, truth, decisions, n_bank_lines=5, manual_seconds_per_line=60, min_timed_reviews=2)
    assert m.auto_precision == pytest.approx(2 / 4)  # L1 and L2 right, L9 and the fee's L8 wrong
    assert m.auto_recall == pytest.approx(2 / 5)
    assert m.auto_match_rate == pytest.approx(2 / 4)  # B1, B2 of the four matchable lines
    assert m.line_accuracy == pytest.approx(1 / 3)  # only B1; B2 is half right, B5 should be empty
    assert m.review_queue_size == 0 and m.human_agreement == 0.5
    assert m.minutes_saved == pytest.approx((1 * 60 - 2 * 15) / 60)
    assert m.per_scenario["fee"]["wrong_auto_lines"] == 1 and m.per_scenario["batch"]["recall"] == 0.5
    assert any("neither an auto-match nor a review proposal: 1" in n for n in m.notes)  # B4


def test_metrics_with_nothing_auto_matched_says_so() -> None:
    m = compute_metrics([], GroundTruth({("B1", "L1")}, {}, {"B1": "exact"}), [], 1)
    assert m.auto_precision == 1.0 and m.auto_match_rate == 0.0 and m.minutes_saved is None
    assert any("by convention" in n for n in m.notes)
    assert precision_recall({("B1", "L1")}, set()) == (0.0, 1.0)

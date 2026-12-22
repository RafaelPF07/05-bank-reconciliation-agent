"""Stage 2: fuzzy scoring of (bank line, ledger item) pairs. CORE.

Features (each in 0..1):
  name_sim      payee name similarity on normalised words, abbreviation-aware
  ref_sim       how well a reference in the bank text matches the item's number/reference
  amount_fit    1.0 for the expected cash to the penny, decaying with error
  date_fit      1.0 inside [issue, due + 30], decaying outside
The score is a weighted sum of those four. candidate_pairs then adds two features that need
the other pairs to be known, and that the confidence model reads but the score does not:
  margin        score minus the best rival's score (same line or same item)
  ref_conflict  1.0 if the bank text quotes a different invoice of the same supplier
and, only when it applies, balance_in_doubt: the ledger balance is below the full retention.

The score ranks candidates. It is not a probability: confidence.py turns it into one.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Set
from dataclasses import dataclass, field, replace
from datetime import date
from functools import lru_cache

from rapidfuzz import fuzz

from fernrec.match.expected import balance_in_doubt, expected_amounts
from fernrec.match.normalise import bank_text, extract_reference_tokens, item_references, normalise_name
from fernrec.models import BankLine, Candidate, LedgerItem, Stage

# date_fit: full marks from issue date to this many days after the due date ...
LATE_GRACE_DAYS = 30
# ... then falling in a straight line to zero over this many days on each side.
EARLY_DECAY_DAYS = 30
LATE_DECAY_DAYS = 60

ALTERNATIVE_AMOUNT_FIT = 0.7  # exact, but not the usual amount: plausible, a person should look
NEAR_PENCE = 2  # VAT rounded per line instead of per invoice moves a total by a penny or two
NEAR_FIT = 0.4  # low enough that a pair a penny out is always reviewed, never auto-matched
CLOSE_MARGIN = 0.1  # tell the reviewer about a rival this close
GBP_TOLERANCE = 0.01  # beyond 1% a GBP amount is simply a different amount


@dataclass(frozen=True)
class FuzzyConfig:
    weights: dict[str, float] = field(default_factory=lambda: {
        "name_sim": 0.35, "ref_sim": 0.25, "amount_fit": 0.30, "date_fit": 0.10})
    fx_tolerance: float = 0.05  # relative amount error allowed for non-GBP items
    top_k: int = 5  # candidates kept per bank line
    min_score: float = 0.4  # below this a pair is not a candidate at all


def _is_subsequence(short: str, long: str) -> bool:
    remaining = iter(long)
    return all(ch in remaining for ch in short)


def _abbreviates(token: str, words: tuple[str, ...]) -> bool:
    """True if token is made of one piece per word, each piece starting with the word's first
    letter: "BWPS" = BrightWater + Plumbing + Supplies, "HMRC" = HM + Revenue + Customs."""
    if not words:
        return not token
    if not token or token[0] != words[0][0]:
        return False
    longest_piece = len(token) - (len(words) - 1)
    return any(_is_subsequence(token[:n], words[0]) and _abbreviates(token[n:], words[1:])
               for n in range(1, longest_piece + 1))


def _word_similarity(bank_word: str, contact_word: str) -> float:
    if bank_word == contact_word:
        return 1.0
    shorter, longer = sorted((bank_word, contact_word), key=len)
    if len(shorter) >= 4 and longer.startswith(shorter):
        return 0.95  # cut off by the bank: GROUNDWO / GROUNDWORKS
    if len(bank_word) >= 3 and _abbreviates(bank_word, (contact_word,)):
        return 0.8  # squeezed by a person: BLDRS / BUILDERS
    ratio = fuzz.ratio(bank_word, contact_word) / 100
    return ratio if ratio >= 0.8 else 0.0  # a typo; anything looser is a different word


@lru_cache(maxsize=200_000)
def name_similarity(bank_text: str, contact_name: str) -> float:
    """0..1 similarity between a bank description and a ledger contact name.

    Weighted share of the contact's words found in the bank text. The first word counts
    double because it is usually the distinctive one ("Halden"), while later words repeat
    across suppliers ("Supplies", "Services"). Extra words in the bank text cost nothing:
    they are references. Whole-string scorers such as partial_ratio give unrelated names
    0.4 to 0.5, because any two English company names share letters.
    """
    bank_words = [w for w in normalise_name(bank_text).split() if w.isalpha()]
    contact_words = tuple(w for w in normalise_name(contact_name).split() if w != "&")
    if not bank_words or not contact_words:
        return 0.0

    per_word = [max(_word_similarity(b, c) for b in bank_words) for c in contact_words]
    short_words = [w for w in bank_words if 2 <= len(w) <= 5]
    if any(_abbreviates(w, contact_words[1:]) for w in short_words) and len(contact_words) > 1:
        per_word[1:] = [max(s, 0.9) for s in per_word[1:]]  # "NORTHMERE HA"
    weights = [2.0] + [1.0] * (len(contact_words) - 1)
    by_words = sum(w * s for w, s in zip(weights, per_word, strict=True)) / sum(weights)

    whole_name_abbreviated = len(contact_words) > 1 and any(
        len(w) >= 3 and _abbreviates(w, contact_words) for w in short_words)
    return max(by_words, 0.85 if whole_name_abbreviated else 0.0)


def reference_similarity(bank_text: str, item: LedgerItem) -> float:
    """0..1: best match between reference tokens in the bank text and item.number/reference.

    Only damage people and banks really do is accepted: letters missing (0.9), last digit
    missing (0.7). Edit distance is deliberately not used. CES1070 and CES1071 are 86%
    similar as strings, but they are two different invoices.
    """
    tokens = extract_reference_tokens(bank_text)
    refs = item_references(item)
    if tokens & refs:
        return 1.0
    if item.foreign_gross_minor is not None and str(item.foreign_gross_minor) in tokens:
        return 1.0  # "EUR 1764.00" quotes the invoice total in its own currency
    best = 0.0
    for ref in refs:
        digits = ref.lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        for token in tokens:
            if len(token) >= 3 and token == digits:
                best = max(best, 0.9)
            elif len(token) >= 3 and token == ref[:-1]:
                best = max(best, 0.7)
    return best


def quotes_another_reference(bank_text: str, item: LedgerItem, contact_refs: Set[str]) -> bool:
    """True if the bank text names a different invoice of the same supplier.

    Either the token is a known reference of that contact, or it is in the item's own numbering
    style (same letters, about as many digits) but is a different number: "LSW7853" against
    item LSW7833. The second case catches a payment of a bill nobody has entered yet.
    """
    similarity = reference_similarity(bank_text, item)
    if similarity == 1.0:
        return False
    tokens = extract_reference_tokens(bank_text)
    if tokens & contact_refs:  # an exact hit elsewhere beats a damaged match here
        return True
    if similarity > 0:
        return False
    styles = [(r.rstrip("0123456789"), len(r)) for r in item_references(item)]
    return any(prefix and t.rstrip("0123456789") == prefix and abs(len(t) - length) <= 1
               for t in tokens for prefix, length in styles)


def references_by_contact(ledger: list[LedgerItem]) -> dict[str, set[str]]:
    """Every reference each supplier or customer has in the ledger, for quotes_another_reference."""
    refs: dict[str, set[str]] = defaultdict(set)
    for item in ledger:
        refs[item.contact_name] |= item_references(item)
    return refs


def amount_fit(bank_amount_pence: int, item: LedgerItem, cfg: FuzzyConfig) -> float:
    """0..1: how well abs(bank amount) fits any of expected_amounts(item).

    Wrong direction is 0. For GBP, exact is 1.0 (0.7 if it is one of the unusual amounts),
    one or two pence out is 0.4, and then the fit falls to 0 at 1% error. Only
    non-GBP items get the wide tolerance, falling from 1.0 to 0.5 at the edge of it.
    """
    if (bank_amount_pence > 0) != (item.direction.value == "in"):
        return 0.0
    paid = abs(bank_amount_pence)
    best = 0.0
    for position, (_, expected) in enumerate(expected_amounts(item)):
        usual = 1.0 if position == 0 else ALTERNATIVE_AMOUNT_FIT
        error = abs(paid - expected)
        relative = error / expected
        if error == 0:
            fit = 1.0
        elif item.currency != "GBP":
            fit = 1.0 - 0.5 * relative / cfg.fx_tolerance if relative <= cfg.fx_tolerance else 0.0
        elif error <= NEAR_PENCE:
            fit = NEAR_FIT
        else:
            fit = max(0.0, NEAR_FIT * (1 - relative / GBP_TOLERANCE))
        best = max(best, usual * fit)
    return best


def date_fit(bank_date: date, item: LedgerItem) -> float:
    """0..1: plausibility of paying this item on this date."""
    days_early = (item.issue_date - bank_date).days
    days_late = (bank_date - item.due_date).days - LATE_GRACE_DAYS
    if days_early > 0:
        return max(0.0, 1 - days_early / EARLY_DECAY_DAYS)
    if days_late > 0:
        return max(0.0, 1 - days_late / LATE_DECAY_DAYS)
    return 1.0


def score_pair(line: BankLine, item: LedgerItem, cfg: FuzzyConfig) -> Candidate:
    """Build a Candidate(stage=FUZZY) with features filled and score = weighted sum."""
    text = bank_text(line)
    features = {
        "name_sim": name_similarity(text, item.contact_name),
        "ref_sim": reference_similarity(text, item),
        "amount_fit": amount_fit(line.amount_pence, item, cfg),
        "date_fit": date_fit(line.date, item),
    }
    score = sum(cfg.weights[name] * value for name, value in features.items()) / sum(cfg.weights.values())
    explanation = ", ".join(f"{name.split('_')[0]} {value:.2f}" for name, value in features.items())
    return Candidate((line.id,), (item.id,), Stage.FUZZY, features, score,
                     f"{item.contact_name} {item.number}: {explanation}")


def candidate_pairs(bank: list[BankLine], ledger: list[LedgerItem], cfg: FuzzyConfig) -> list[Candidate]:
    """Top-k fuzzy candidates per bank line, best first.

    Blocking: a pair is scored only if the direction agrees, the amount fits at least a
    little, and either the date is plausible or the text quotes the item's reference (a very
    late payment). The amount is the strongest block and the cheapest test, so it runs first.
    It also stops half of an instalment being paired one-to-one with a full invoice, which
    would hide it from stage 3.
    """
    scored: list[Candidate] = []
    contact_refs = references_by_contact(ledger)
    for line in bank:
        text = bank_text(line)
        for item in ledger:
            if amount_fit(line.amount_pence, item, cfg) == 0:
                continue
            if date_fit(line.date, item) == 0 and reference_similarity(text, item) < 0.9:
                continue
            c = score_pair(line, item, cfg)
            if c.score < cfg.min_score:
                continue
            c.features["ref_conflict"] = float(quotes_another_reference(text, item, contact_refs[item.contact_name]))
            if balance_in_doubt(item):
                c.features["balance_in_doubt"] = 1.0
                c = replace(c, explanation=f"{c.explanation}; less than the full retention is owed, please check")
            scored.append(c)

    # Margin over the best rival, measured before top_k so that no rival is forgotten.
    per_line: dict[str, list[Candidate]] = defaultdict(list)
    per_item: dict[str, list[Candidate]] = defaultdict(list)
    for c in scored:
        per_line[c.bank_ids[0]].append(c)
        per_item[c.ledger_ids[0]].append(c)
    numbers = {item.id: item.number for item in ledger}
    out: list[Candidate] = []
    for line in bank:
        mine = sorted(per_line[line.id], key=lambda c: (-c.score, c.ledger_ids))
        for c in mine[:cfg.top_k]:
            rivals = [r for r in per_line[line.id] + per_item[c.ledger_ids[0]] if r is not c]
            best = max(rivals, key=lambda r: r.score, default=None)
            margin = max(0.0, c.score - best.score) if best else c.score
            note = f"; close rival: line {best.bank_ids[0]} with {numbers[best.ledger_ids[0]]}" \
                if best and margin < CLOSE_MARGIN else ""
            out.append(replace(c, features={**c.features, "margin": margin}, explanation=c.explanation + note))
    return out


def one_to_one(candidates: list[Candidate]) -> list[Candidate]:
    """Pick candidates so that each bank line and each ledger item is used at most once.

    Greedy: best score first, skip anything already used. O(n log n). It can lose to the
    optimal (Hungarian) assignment when the best single pair blocks two good ones; see
    test_greedy_can_be_suboptimal. Those cases have a small margin, so they go to review.
    """
    used_bank: set[str] = set()
    used_ledger: set[str] = set()
    chosen: list[Candidate] = []
    for c in sorted(candidates, key=lambda c: (-c.score, c.bank_ids, c.ledger_ids)):
        if used_bank.isdisjoint(c.bank_ids) and used_ledger.isdisjoint(c.ledger_ids):
            chosen.append(c)
            used_bank.update(c.bank_ids)
            used_ledger.update(c.ledger_ids)
    return chosen

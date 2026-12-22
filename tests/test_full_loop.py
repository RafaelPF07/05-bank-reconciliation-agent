"""The whole loop on synthetic files through the CLI: ingest, match, review, chase, report."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fernrec.cli import main
from fernrec.ingest.truth_csv import parse_truth_csv
from fernrec.models import Candidate, Link, Proposal, ProposalStatus, Stage
from fernrec.review.app import create_app
from fernrec.store import Store
from fernrec.synth import SynthDataset


@pytest.fixture
def loop(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> tuple[Path, Path]:
    db = tmp_path / "t.db"
    main(["synth", "--seed", "7", "--out", str(tmp_path)])
    main(["ingest", "--bank", str(tmp_path / "bank.csv"), "--ledger", str(tmp_path / "ledger.csv"), "--db", str(db)])
    main(["match", "--db", str(db)])
    capsys.readouterr()
    return tmp_path, db


def test_loop_end_to_end(loop: tuple[Path, Path], capsys: pytest.CaptureFixture[str],
                         open_store: Callable[..., Store]) -> None:
    folder, db = loop
    store = open_store(db)
    client = TestClient(create_app(store))
    page = client.get("/").text
    assert "SERVICE CHARGES" in page  # fees are listed as unexplained, not hidden
    queue = store.proposals(ProposalStatus.NEEDS_REVIEW)
    assert queue
    client.post(f"/proposals/{queue[0].id}/approve?seconds=3")
    client.post(f"/proposals/{queue[1].id}/reject?seconds=5")
    main(["chase", "--today", "2026-12-31", "--db", str(db), "--out", str(folder / "drafts")])
    main(["report", "--truth", str(folder / "truth.csv"), "--db", str(db)])
    out = capsys.readouterr().out
    assert "NOT sent" in out and "| Human agreement with proposals | 50.0% |" in out and "| fee | 6 | 0 |" in out


def test_demo_writes_only_its_own_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("fernrec.cli.PROJECT_ROOT", tmp_path)
    for _ in range(2):  # the second run replaces the first
        main(["demo", "--no-review"])
        assert "Synthetic stress set, seed 7" in capsys.readouterr().out
    assert [p.name for p in tmp_path.rglob("*.db")] == ["demo.db"]


def test_second_match_run_replaces_the_first_but_keeps_decisions(loop: tuple[Path, Path],
                                                                 open_store: Callable[..., Store]) -> None:
    _, db = loop
    store = open_store(db)
    before = store.proposals()
    ok, bad = store.proposals(ProposalStatus.NEEDS_REVIEW)[:2]
    client = TestClient(create_app(store))
    client.post(f"/proposals/{ok.id}/approve")
    client.post(f"/proposals/{bad.id}/reject")
    main(["match", "--db", str(db)])
    after = store.proposals()
    assert len(after) == len(before)
    assert {p.id: p.status for p in after}[ok.id] == ProposalStatus.APPROVED
    assert sum(p.candidate.ledger_ids == bad.candidate.ledger_ids and p.candidate.bank_ids == bad.candidate.bank_ids
               for p in after) == 1  # the rejected one is kept once and not proposed again


def test_approving_one_alternative_closes_the_others(ds: SynthDataset, open_store: Callable[..., Store]) -> None:
    store = open_store(":memory:")
    store.upsert_ledger_items([replace(ds.ledger_items[0], id=i) for i in ("L1", "L2")])
    for pid, item in (("a", "L1"), ("b", "L2")):
        store.save_proposal(Proposal(pid, Candidate(("B1",), (item,), Stage.FUZZY), 0.5, ProposalStatus.NEEDS_REVIEW,
                                     links=[Link("B1", item, 1)]), "r")
    client = TestClient(create_app(store))
    client.post("/proposals/a/approve")
    rival = store.proposal("b")
    assert rival is not None and rival.status == ProposalStatus.NO_MATCH and "a was approved" in rival.reason
    assert len(store.decisions()) == 1  # closing a rival is not a human rejection
    store.save_proposal(Proposal("c", Candidate(("B1",), ("L3",), Stage.FUZZY), 0.5, ProposalStatus.NEEDS_REVIEW), "r")
    assert client.post("/proposals/c/approve").status_code == 409


def test_report_refuses_unlabelled_lines(loop: tuple[Path, Path]) -> None:
    folder, db = loop
    rows = (folder / "truth.csv").read_text(encoding="utf-8").splitlines()
    (folder / "part.csv").write_text("\n".join(rows[:-1]), encoding="utf-8")
    with pytest.raises(SystemExit, match="no label"):
        main(["report", "--truth", str(folder / "part.csv"), "--db", str(db)])


def test_truth_csv_rejects_contradictions(tmp_path: Path) -> None:
    path = tmp_path / "labels.csv"
    path.write_text("bank_id,ledger_id,scenario,unmatched_reason\nB1,L1,,\nB1,,,bank_fee\n", encoding="utf-8")
    with pytest.raises(ValueError, match="both"):
        parse_truth_csv(path)
    path.write_text("bank_id,ledger_id,scenario,unmatched_reason\nB1,,,\n", encoding="utf-8")
    with pytest.raises(ValueError, match="row 2"):
        parse_truth_csv(path)


def test_label_sheet_round_trip(tmp_path: Path) -> None:
    from fernrec.ingest.truth_csv import parse_truth_csv, write_label_sheet
    from fernrec.synth import SynthConfig, generate

    lines = generate(SynthConfig(seed=7)).bank_lines[:2]
    sheet = tmp_path / "labels.csv"
    assert write_label_sheet(lines, sheet) == 2
    with pytest.raises(ValueError, match="needs a ledger_id"):  # an unfilled sheet cannot be scored
        parse_truth_csv(sheet)
    with pytest.raises(FileExistsError):  # a second call must not wipe labelling work
        write_label_sheet(lines, sheet)
    text = sheet.read_text(encoding="utf-8-sig").replace(",,,,", ",L1,exact,,", 1).replace(",,,,", ",,,bank_fee,", 1)
    sheet.write_text(text, encoding="utf-8-sig")
    truth = parse_truth_csv(sheet)
    assert len(truth.links) == 1 and len(truth.expected_unmatched) == 1

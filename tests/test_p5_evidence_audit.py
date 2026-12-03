"""The evidence auditor has to be able to fail.

An auditor that has only ever seen a clean corpus proves nothing: the published record
passes, but so would a program that returns "fine". These tests feed it records with
known defects and check it reports them, and check the repetition rule does what the
paper says it does.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import p5_evidence_audit as audit  # noqa: E402


def _case(verdict="rejected", heartbeats=5, control_ran=True, control_answered=True,
          wire=True, predicted=True, link="ch0", state="keyed"):
    c = {
        "state": state, "link": link, "transport": "tcp", "signed": False,
        "verdict": verdict,
        "evidence_for_negative": {
            "heartbeats_during_window": heartbeats,
            "positive_control": {"ran": control_ran, "answered": control_answered},
        },
    }
    if wire:
        c["wire_first_byte_sent"] = 253
        c["wire"] = 2
    if predicted:
        c["predicted"] = False
    return c


def _write(tmp_path, cases, name="camp/run1.json", build="pr34780", config="E"):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"runs": [{"build": build, "config": config, "cases": cases}]}))
    return str(p.relative_to(tmp_path))


@pytest.fixture
def corpus(tmp_path, monkeypatch):
    """Point the auditor at a temporary corpus instead of the repository's own."""
    monkeypatch.setattr(audit, "REPO", tmp_path)

    def use(case_files, obs_files=()):
        monkeypatch.setattr(audit, "CASE_STYLE", list(case_files))
        monkeypatch.setattr(audit, "OBS_STYLE", list(obs_files))
        return audit.audit(audit.collect())
    return tmp_path, use


def test_clean_negative_passes(corpus):
    tmp, use = corpus
    f = _write(tmp, [_case()])
    rep = use([f])
    assert rep["negatives"] == 1
    assert rep["unevidenced_negatives"] == []
    assert rep["negatives_meeting"]["E1"] == 1
    assert rep["negatives_meeting"]["E2"] == 1


def test_refusal_without_liveness_is_reported(corpus):
    """A silence with no heartbeat in the window could be a dead link, not a refusal."""
    tmp, use = corpus
    f = _write(tmp, [_case(heartbeats=0)])
    rep = use([f])
    assert len(rep["unevidenced_negatives"]) == 1
    assert rep["unevidenced_negatives"][0]["missing"] == ["E1"]


def test_refusal_without_a_signed_control_is_reported(corpus):
    """A silence with no answered signed control could be a broken probe."""
    tmp, use = corpus
    f = _write(tmp, [_case(control_answered=False)])
    rep = use([f])
    assert len(rep["unevidenced_negatives"]) == 1
    assert rep["unevidenced_negatives"][0]["missing"] == ["E2"]


def test_a_skipped_control_is_not_an_answered_one(corpus):
    tmp, use = corpus
    f = _write(tmp, [_case(control_ran=False, control_answered=None)])
    rep = use([f])
    assert rep["unevidenced_negatives"][0]["missing"] == ["E2"]


def test_acceptances_carry_no_burden(corpus):
    """An answer is its own evidence, so an acceptance is never reported as a defect."""
    tmp, use = corpus
    f = _write(tmp, [_case(verdict="accepted", heartbeats=0, control_ran=False,
                           control_answered=None)])
    rep = use([f])
    assert rep["accepted"] == 1 and rep["negatives"] == 0
    assert rep["unevidenced_negatives"] == []


def test_inconclusive_is_not_a_refusal(corpus):
    tmp, use = corpus
    f = _write(tmp, [_case(verdict="inconclusive", control_answered=False)])
    rep = use([f])
    assert rep["inconclusive"] == 1 and rep["negatives"] == 0
    assert rep["unevidenced_negatives"] == []


def test_unrecorded_wire_and_prediction_are_not_counted_as_met(corpus):
    tmp, use = corpus
    f = _write(tmp, [_case(wire=False, predicted=False)])
    rep = use([f])
    # still a sound refusal: E1 and E2 are what separate it from a dead link
    assert rep["unevidenced_negatives"] == []
    assert rep["negatives_meeting"]["E3"] == 0
    assert rep["negatives_meeting"]["E4"] == 0


def test_one_pass_does_not_satisfy_repetition(corpus):
    tmp, use = corpus
    f = _write(tmp, [_case()])
    rep = use([f])
    assert rep["negatives_meeting"]["E5"] == 0


def test_two_agreeing_passes_satisfy_repetition(corpus):
    tmp, use = corpus
    f1 = _write(tmp, [_case()], name="camp/run1.json")
    f2 = _write(tmp, [_case()], name="camp/run2.json")
    rep = use([f1, f2])
    assert rep["negatives"] == 2
    assert rep["negatives_meeting"]["E5"] == 2
    assert rep["negatives_meeting"]["E5_same_campaign"] == 2


def test_disagreeing_passes_do_not_satisfy_repetition(corpus):
    """Two passes that disagree are not a repetition, whichever way they disagree."""
    tmp, use = corpus
    f1 = _write(tmp, [_case()], name="camp/run1.json")
    f2 = _write(tmp, [_case(verdict="inconclusive", control_answered=False)],
                name="camp/run2.json")
    rep = use([f1, f2])
    assert rep["negatives_meeting"]["E5"] == 0


def test_repetition_in_another_campaign_counts_but_is_reported_separately(corpus):
    tmp, use = corpus
    f1 = _write(tmp, [_case()], name="campA/run1.json")
    f2 = _write(tmp, [_case()], name="campB/run1.json")
    rep = use([f1, f2])
    assert rep["negatives_meeting"]["E5"] == 2
    assert rep["negatives_meeting"]["E5_same_campaign"] == 0


def test_a_different_build_is_a_different_cell(corpus):
    """master and the patched build are not repetitions of each other."""
    tmp, use = corpus
    f1 = _write(tmp, [_case()], name="camp/run1.json", build="master")
    f2 = _write(tmp, [_case()], name="camp/run2.json", build="pr34780")
    rep = use([f1, f2])
    assert rep["negatives_meeting"]["E5"] == 0


def test_the_published_corpus_has_no_unevidenced_refusal():
    """The claim the paper makes about its own record, checked against the record."""
    rep = audit.audit(audit.collect())
    assert rep["negatives"] > 0
    assert rep["unevidenced_negatives"] == []
    assert rep["negatives_meeting"]["E1"] == rep["negatives"]
    assert rep["negatives_meeting"]["E2"] == rep["negatives"]

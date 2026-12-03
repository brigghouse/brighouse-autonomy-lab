"""Audit every published refusal claim against the paper's own evidence standard.

The paper (Section V) states a standard for recording that an implementation refused a
request rather than merely failed to answer it:

    E1  the vehicle was seen alive in the same window (heartbeats > 0);
    E2  a correctly signed positive control on the same link was answered;
    E3  the protocol version actually put on the wire was recorded;
    E4  the verdict was predicted by the policy model before the run;
    E5  the same cell was observed in more than one run and agreed.

Stating a standard in prose and meeting it are different things. This script reads the
published records and checks each *negative* claim in them against the five elements, so
that a reader can re-derive the claim "every refusal we report is evidenced" instead of
taking it on trust. It is deliberately dumb: it reads what the campaigns wrote, applies
the rules, and reports what it finds, including failures.

Scope. Only observations whose verdict is a negative ("rejected") carry a burden here: an
"accepted" verdict is self-evidencing, because an answer arrived, and "inconclusive" is
the standard already refusing to score a case. The audit therefore reports three
populations and does not mix them.

    python scripts/p5_evidence_audit.py --out results/p5-evidence-audit

Exit status is non-zero if any negative claim in the corpus is unevidenced.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

# Campaigns that record per-case refusal claims, and the schema each one uses.
CASE_STYLE = [
    "results/pr34780/pr34780.json",
    "results/pr34780/pr34780-run2.json",
    "results/linux-hal-ch0/linux-hal-ch0.json",
    "results/linux-hal-ch0/linux-hal-ch0-run2.json",
    "results/p5-rebase/pr34780.json",
    "results/p5-rebase/linux-hal-ch0-7250f9d.json",
    "results/p5-indep/indep.json",
    "results/p5-dec/pr34780.json",
]
OBS_STYLE = ["results/p5-surface/surface.json"]

# Records that make no per-case refusal claim, and why the audit leaves them alone.
OUT_OF_SCOPE = {
    "results/p5-ablation/ablation.json":
        "tests the standard itself by injecting faults; its cases are meant to fail E1/E2",
    "results/p5-board-census/census.json":
        "a static census of board definitions; makes no runtime claim",
    "results/p5-board-census/summary.json":
        "a static census of board definitions; makes no runtime claim",
    "results/p5-dec/state-oracle-sitl.json":
        "scores a read-back of state, not a silence; its evidence is the read-back itself",
    "results/p5-state-oracle/sitl.json":
        "scores a read-back of state, not a silence; its evidence is the read-back itself",
    "results/p5-state-oracle/sitl-run2.json":
        "scores a read-back of state, not a silence; its evidence is the read-back itself",
    "results/p5-state-oracle/linux-run1.json":
        "scores a read-back of state, not a silence; its evidence is the read-back itself",
    "results/p5-state-oracle/linux-run2.json":
        "scores a read-back of state, not a silence; its evidence is the read-back itself",
    "results/linux-hal-ch0/vehicle-state.json":
        "records vehicle state around the campaign, not per-case verdicts",
}


def _norm_case(src: str, run: dict, case: dict, run_index: int) -> dict:
    """One observation from the case-style campaigns."""
    ev = case.get("evidence_for_negative") or {}
    pc = ev.get("positive_control") or {}
    # A repetition is a second pass over the same cell. The main campaigns put each pass
    # in its own file (pr34780.json, pr34780-run2.json); the independence campaign puts
    # both in one file and numbers them. run_index is the position of a configuration
    # within a file, which is not a repetition, so it is not used here.
    rep = case.get("variation_run") or run.get("variation_run") or Path(src).stem
    return {
        "source": src,
        "campaign": Path(src).parent.name,
        "build": run.get("build"),
        # the cell a repetition has to match
        "cell": (run.get("config"), case.get("state"), case.get("link"),
                 case.get("transport"), bool(case.get("signed"))),
        "run": rep,
        "verdict": case.get("verdict"),
        "E1": (ev.get("heartbeats_during_window") or 0) > 0,
        "E2": bool(pc.get("ran")) and pc.get("answered") is True,
        "E3": case.get("wire_first_byte_sent") is not None and case.get("wire") is not None,
        "E4": isinstance(case.get("predicted"), bool),
    }


def _norm_obs(src: str, o: dict) -> dict:
    """One observation from the breadth campaign."""
    return {
        "source": src,
        "campaign": Path(src).parent.name,
        "build": o.get("build"),
        "cell": (o.get("kind"), o.get("link")),
        "run": o.get("run"),
        "verdict": o.get("verdict"),
        "E1": (o.get("heartbeats") or 0) > 0,
        "E2": o.get("control_answered") is True,
        # the breadth campaign drives the same MAVLink 2 writer as the main campaign but
        # does not re-record the first byte or a per-case prediction; say so rather than
        # scoring it as present.
        "E3": None,
        "E4": None,
    }


def collect() -> list[dict]:
    obs: list[dict] = []
    for src in CASE_STYLE:
        p = REPO / src
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        for i, run in enumerate(d.get("runs", []), start=1):
            for case in run.get("cases", []):
                obs.append(_norm_case(src, run, case, i))
    for src in OBS_STYLE:
        p = REPO / src
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        for o in d.get("observations", []):
            obs.append(_norm_obs(src, o))
    return obs


def audit(obs: list[dict]) -> dict:
    # E5 is a property of a cell across passes, not of a single observation. A pass is one
    # sweep of a configuration: the main campaigns wrote one per file, the independence
    # campaign numbered them inside one file. A repetition of the same cell in a different
    # campaign still counts, and when it ran against a different revision of the autopilot
    # it is the stronger evidence, so the cell is tracked across the whole corpus and the
    # within-campaign count is reported alongside it.
    seen: dict[tuple, set] = defaultdict(set)
    verdicts: dict[tuple, set] = defaultdict(set)
    seen_local: dict[tuple, set] = defaultdict(set)
    for o in obs:
        key = (o["build"], o["cell"])
        seen[key].add((o["campaign"], o["run"]))
        verdicts[key].add(o["verdict"])
        seen_local[(o["campaign"], o["build"], o["cell"])].add(o["run"])

    negatives, accepted, inconclusive, defects = [], [], [], []
    for o in obs:
        key = (o["build"], o["cell"])
        o = dict(o)
        o["E5_passes"] = len(seen[key])
        o["E5_passes_same_campaign"] = len(seen_local[(o["campaign"], o["build"], o["cell"])])
        o["E5"] = len(seen[key]) >= 2 and len(verdicts[key]) == 1
        o["E5_same_campaign"] = o["E5_passes_same_campaign"] >= 2 and len(verdicts[key]) == 1
        if o["verdict"] == "rejected":
            negatives.append(o)
            missing = [e for e in ("E1", "E2") if o[e] is not True]
            if missing:
                o["missing"] = missing
                defects.append(o)
        elif o["verdict"] == "accepted":
            accepted.append(o)
        else:
            inconclusive.append(o)

    def pct(n, d):
        return round(100.0 * n / d, 1) if d else None

    n = len(negatives)
    by_campaign: dict[str, dict] = defaultdict(
        lambda: {"negatives": 0, "E1": 0, "E2": 0, "E3": 0, "E4": 0, "E5": 0,
                 "E5_same_campaign": 0})
    for o in negatives:
        c = by_campaign[o["campaign"]]
        c["negatives"] += 1
        for e in ("E1", "E2", "E3", "E4", "E5", "E5_same_campaign"):
            if o[e] is True:
                c[e] += 1

    return {
        "what": "audit of every published refusal claim against the paper's E1-E5 standard",
        "observations_total": len(obs),
        "accepted": len(accepted),
        "inconclusive": len(inconclusive),
        "negatives": n,
        "negatives_meeting": {e: sum(1 for o in negatives if o[e] is True)
                              for e in ("E1", "E2", "E3", "E4", "E5", "E5_same_campaign")},
        "negatives_meeting_pct": {e: pct(sum(1 for o in negatives if o[e] is True), n)
                                  for e in ("E1", "E2", "E3", "E4", "E5",
                                            "E5_same_campaign")},
        "negatives_meeting_E1_and_E2": sum(
            1 for o in negatives if o["E1"] is True and o["E2"] is True),
        "unevidenced_negatives": [
            {k: v for k, v in o.items() if k in ("source", "build", "cell", "run", "missing")}
            for o in defects],
        "by_campaign": dict(by_campaign),
        "out_of_scope": OUT_OF_SCOPE,
        "note": ("E3 and E4 are recorded per case by the main campaigns only; the breadth "
                 "campaign drives the same MAVLink 2 writer but does not re-record them, "
                 "so they are reported as not-recorded rather than as met."),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO / "results/p5-evidence-audit")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    obs = collect()
    rep = audit(obs)
    (a.out / "evidence-audit.json").write_text(json.dumps(rep, indent=2))

    print(f"observations           {rep['observations_total']}")
    print(f"  accepted             {rep['accepted']}")
    print(f"  inconclusive         {rep['inconclusive']}")
    print(f"  negatives (refusals) {rep['negatives']}")
    for e in ("E1", "E2", "E3", "E4", "E5", "E5_same_campaign"):
        print(f"    {e}: {rep['negatives_meeting'][e]}/{rep['negatives']} "
              f"({rep['negatives_meeting_pct'][e]}%)")
    print(f"  negatives with both E1 and E2: {rep['negatives_meeting_E1_and_E2']}")
    if rep["unevidenced_negatives"]:
        print(f"\nUNEVIDENCED NEGATIVES: {len(rep['unevidenced_negatives'])}")
        for d in rep["unevidenced_negatives"]:
            print("  ", d)
        return 1
    print("\nevery published refusal carries E1 and E2")
    return 0


if __name__ == "__main__":
    sys.exit(main())

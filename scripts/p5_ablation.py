"""Does the refusal evidence standard (E1, E2) change a verdict that a timeout rule gets wrong?

Paper 5 argues that "no reply within T seconds" is not evidence of a refusal. In the
main campaign every silence happened to be a genuine refusal, so the standard
reclassified nothing. This ablation injects faults that produce a silence which is *not*
a policy refusal, and records what three rules conclude from the same observation:

  timeout   rejected iff no reply within the window
  E1        rejected iff no reply AND the vehicle was heard (HEARTBEAT) in the same window
  E1+E2     as E1, AND a correctly signed read on the same link was answered right after

Scenarios, all on configuration E (SERIAL0 off; channel 0 = SERIAL1 TCP), keyed:

  baseline-unsigned  unsigned read on ch0.  master accepts; the PR refuses (ground truth).
  F1-frozen          unsigned read on ch0 on *master* (which accepts), but the SITL process
                     is paused (SIGSTOP) for the whole window and resumed afterwards.
                     Truth: not a refusal -- the vehicle was not running.
  F2-misaddressed    unsigned read on ch0 on *master*, addressed to target system 42,
                     which does not exist. The vehicle is alive and silent.
                     Truth: not a refusal -- the probe was wrong. The signed control uses
                     the same (wrong) addressing, as a faulty harness would.

Only a local SITL started and stopped by this script is touched.

    python scripts/p5_ablation.py --master ~/ap-master --pr ~/ap-pr --runs 2
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import tempfile
import time
from pathlib import Path

import labkit
from pr34780 import CONFIGS, start_sitl

WINDOW = 5.0
CFG = CONFIGS["E-ser0off-ch0ser1tcp"]


def observe(conn, key, *, target=1, freeze_pid=None, sign_request=False):
    """Send one PARAM_REQUEST_READ, watch the window, then run the signed control.
    Returns the raw observation; the rules are applied afterwards."""
    if sign_request:
        conn.setup_signing(key, sign_outgoing=True, allow_unsigned_callback=lambda m, i: True)
    conn.mav.param_request_read_send(target, 1, b"", 0)
    if freeze_pid:
        os.kill(freeze_pid, signal.SIGSTOP)
    answered, hb = False, 0
    deadline = time.time() + WINDOW
    while time.time() < deadline:
        m = conn.recv_match(type=["PARAM_VALUE", "HEARTBEAT"], blocking=True, timeout=0.5)
        if m is None or m.get_srcSystem() != 1:
            continue
        if m.get_type() == "HEARTBEAT":
            hb += 1
        elif int(getattr(m, "param_index", -2)) == 0:
            answered = True
            break
    if freeze_pid:
        os.kill(freeze_pid, signal.SIGCONT)
        time.sleep(1.0)
    # E2: a correctly signed read, same link, same addressing as the probe
    if not sign_request:
        conn.setup_signing(key, sign_outgoing=True, allow_unsigned_callback=lambda m, i: True)
    conn.mav.param_request_read_send(target, 1, b"", 0)
    control = False
    deadline = time.time() + WINDOW
    while time.time() < deadline:
        m = conn.recv_match(type="PARAM_VALUE", blocking=True, timeout=0.5)
        if m is not None and m.get_srcSystem() == 1 and int(getattr(m, "param_index", -2)) == 0:
            control = True
            break
    return {"answered": answered, "heartbeats": hb, "control_answered": control}


def rules(o):
    if o["answered"]:
        return {"timeout": "accepted", "E1": "accepted", "E1+E2": "accepted"}
    e1 = "rejected" if o["heartbeats"] > 0 else "inconclusive"
    e12 = "rejected" if (o["heartbeats"] > 0 and o["control_answered"]) else "inconclusive"
    return {"timeout": "rejected", "E1": e1, "E1+E2": e12}


def run_build(build, ap, key):
    from pymavlink import mavutil
    work = Path(tempfile.mkdtemp(prefix=f"p5abl-{build}-"))
    proc = start_sitl(ap, work, CFG)
    out = []
    try:
        labkit.provision_signing(CFG["ch0"], key)
        scen = [("baseline-unsigned", {}, "refusal" if build == "pr34780" else "accepted")]
        if build == "master":
            scen += [("F1-frozen", {"freeze_pid": proc.pid}, "not a refusal (vehicle paused)"),
                     ("F2-misaddressed", {"target": 42}, "not a refusal (probe misaddressed)")]
        for name, kw, truth in scen:
            conn = mavutil.mavlink_connection(CFG["ch0"], source_system=251, dialect="all")
            conn.wait_heartbeat(timeout=15)
            o = observe(conn, key, **kw)
            conn.close()
            r = rules(o)
            out.append({"build": build, "scenario": name, "truth": truth, **o, "verdicts": r})
            print(build, name, o, r, flush=True)
            time.sleep(1)
    finally:
        try:
            os.kill(proc.pid, signal.SIGCONT)
        except ProcessLookupError:
            pass
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--master", type=Path, required=True)
    p.add_argument("--pr", type=Path, required=True)
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--out", type=Path, default=labkit.REPO / "results/p5-ablation")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    key = labkit.lab_key()
    res = {"what": "refusal evidence standard ablation (paper 5)", "config": "E",
           "window_s": WINDOW, "master_rev": labkit.git_rev(a.master),
           "pr_rev": labkit.git_rev(a.pr),
           "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "runs": []}
    for run in range(1, a.runs + 1):
        for build, ap in (("master", a.master), ("pr34780", a.pr)):
            for c in run_build(build, ap, key):
                c["run"] = run
                res["runs"].append(c)
            (a.out / "ablation.json").write_text(json.dumps(res, indent=2))
            time.sleep(2)


if __name__ == "__main__":
    main()

"""Paper 5, E5 independent variation: re-run the discriminating configs (E, F) with a
different set of TCP/UDP port numbers, so the result is shown not to depend on the
particular ports used in the main campaign. Two runs, both builds.

This is a weak form of replication (same host, same binaries), but it is a real
variation of the setup rather than a repeat of the identical command, which is what the
two runs in the main campaign test.

    python scripts/p5_indep.py --master ~/ap-master --pr ~/ap-pr --runs 2 \
        --out results/p5-indep
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import labkit
from pr34780 import run_config

# Ports shifted well clear of the main campaign's 5760-5763 / 14600-14601.
CONFIGS = {
    "E-ser0off-ch0ser1tcp": {
        "serials": {0: "tcp:0", 1: "tcp:4", 2: "tcp:5"},
        "extra": {"SERIAL0_PROTOCOL": -1, "SERIAL2_PROTOCOL": 2},
        "ch0": "tcp:127.0.0.1:5764", "ch1": "tcp:127.0.0.1:5765", "ch0_port": "SERIAL1"},
    "F-ser0off-ch0ser1udp": {
        "serials": {0: "tcp:0", 1: "udpclient:127.0.0.1:14701", 2: "tcp:5"},
        "extra": {"SERIAL0_PROTOCOL": -1, "SERIAL2_PROTOCOL": 2},
        "ch0": "udpin:127.0.0.1:14701", "ch1": "tcp:127.0.0.1:5765", "ch0_port": "SERIAL1"},
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--master", type=Path, required=True)
    p.add_argument("--pr", type=Path, required=True)
    p.add_argument("--runs", type=int, default=2)
    p.add_argument("--out", type=Path, default=labkit.REPO / "results/p5-indep")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    res = {"what": "E5 independent variation: shifted ports", "stack": "ArduPilot Copter SITL",
           "master_rev": labkit.git_rev(a.master), "pr_rev": labkit.git_rev(a.pr),
           "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "runs": []}
    for run in range(1, a.runs + 1):
        for build, ap in (("master", a.master), ("pr34780", a.pr)):
            for name, cfg in CONFIGS.items():
                r = run_config(build, name, cfg, ap)
                r["variation_run"] = run
                res["runs"].append(r)
                print(run, build, name, f"{r['agree']}/{r['total']}", "inconclusive",
                      r["inconclusive"], r["keyed_unsigned_read"], flush=True)
                (a.out / "indep.json").write_text(json.dumps(res, indent=2))
                time.sleep(2)
    agree = sum(r["agree"] for r in res["runs"]); total = sum(r["total"] for r in res["runs"])
    inc = sum(r["inconclusive"] for r in res["runs"])
    res["totals"] = {"agree": agree, "total": total, "inconclusive": inc}
    (a.out / "indep.json").write_text(json.dumps(res, indent=2))
    print(f"\nTOT: {agree}/{total} agree, {inc} inconclusive")


if __name__ == "__main__":
    main()

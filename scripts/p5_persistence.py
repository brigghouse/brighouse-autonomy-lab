"""Paper 5: does the blank-key disable survive a reboot?

The state oracle's D campaign shows a keyless peer can switch signing off on every link
with an unsigned blank-key SETUP_SIGNING on an exempt channel 0. ArduPilot's
handle_setup_signing() writes the key to persistent storage (signing_key_save ->
_signing_storage.write_block), and load_signing_key() reads it back at boot
(GCS_Common.cpp calls it during init). So the disable should persist a power cycle: an
operator could not recover by rebooting, only by actively re-provisioning. This measures
that, which is what decides the severity of the silent disable.

Read-only throughout: the only writes are SETUP_SIGNING provisioning (reversible) and a
blank-key SETUP_SIGNING; nothing arms, moves, or changes a flight parameter. The oracle is
an unsigned read on channel 1 (refused while signing is enforced, answered once it is not),
with a signed read as the E2 positive control and its heartbeats as the E1 liveness control
so a refusal after reboot is never read off a dead link.

Config E (channel 0 = SERIAL1, the fix's target). Two sub-cases per build, each on a
vehicle whose storage is kept across one restart (first boot wipes, second reloads):
  CONTROL  install K_o, stop, restart -> signing should still be ENFORCED, which shows a
           restart preserves stored state rather than clearing or disabling it.
  ATTACK   install K_o, blank-key disable on ch0, stop, restart -> is signing still OFF?

    python scripts/p5_persistence.py --master ~/ap-master --pr ~/ap-pr \
        --out results/p5-persistence
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path

import labkit
from p5_state_oracle import BLANK_KEY, K_O, SITL_CONFIGS, answered, setup_signing


def start(root: Path, cfg: dict, workdir: Path, wipe: bool):
    """Start Copter SITL in workdir. wipe=True clears storage (-w); wipe=False reloads the
    eeprom.bin left by the previous boot in the same workdir."""
    log = open(workdir / "vehicle.log", "a")
    defaults = [str(root / "Tools/autotest/default_params/copter.parm")]
    if cfg["extra"]:
        extra = workdir / "extra.parm"
        extra.write_text("".join(f"{k} {v}\n" for k, v in cfg["extra"].items()))
        defaults.append(str(extra))
    cmd = [str(root / "build/sitl/bin/arducopter"), "--model", "+", "--speedup", "1", "-I0"]
    if wipe:
        cmd.append("-w")
    cmd += ["--defaults", ",".join(defaults)]
    for n, dev in cfg["serials"].items():
        if dev:
            cmd += [f"--serial{n}", dev]
    proc = subprocess.Popen(cmd, cwd=workdir, stdout=log, stderr=subprocess.STDOUT)
    for link in ("ch0", "ch1"):
        if cfg[link].startswith("tcp:"):
            labkit.wait_tcp(int(cfg[link].rsplit(":", 1)[1]))
    time.sleep(4)
    return proc


def stop(proc):
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def enforced(cfg) -> dict:
    """Signing-enforced reading under E1/E2. The signed read on ch1 is the E2 positive
    control and carries E1 liveness via its heartbeats; the unsigned read must be refused.
    A warm-up connect lets a freshly (re)started vehicle begin heartbeating first."""
    answered(cfg["ch1"], K_O)                       # warm-up, discarded
    s = answered(cfg["ch1"], K_O)
    u = answered(cfg["ch1"], None)
    return {"signed_answered": s["answered"], "unsigned_answered": u["answered"],
            "heartbeats": s["heartbeats"], "link_live": s["heartbeats"] > 0,
            "signing_enforced": s["answered"] and not u["answered"]}


def reboot_state(cfg) -> dict:
    """Post-reboot oracle: an unsigned read on ch1 with its heartbeats as the E1 liveness
    control. The signed E2 control is established *before* the reboot (after_install); it is
    not repeated here, because a vehicle reloads its persisted signing timestamp on boot,
    which sits ahead of a freshly-connected peer's clock and would reject that peer's first
    signed frames -- a real MAVLink behaviour unrelated to whether signing is enforced. So
    after reboot we read the enforced/disabled state from the unsigned probe on a link we
    show is live: unsigned refused + live = still enforced; unsigned answered = signing off."""
    for _ in range(2):
        u = answered(cfg["ch1"], None)
        if u["heartbeats"] > 0 or u["answered"]:
            break
        time.sleep(2)
    return {"unsigned_answered": u["answered"], "heartbeats": u["heartbeats"],
            "link_live": u["heartbeats"] > 0 or u["answered"],
            "signing_enforced": not u["answered"]}


def run_case(root: Path, cfg: dict, attack: bool) -> dict:
    workdir = Path(tempfile.mkdtemp(prefix="p5-persist-"))
    steps = {}
    proc = start(root, cfg, workdir, wipe=True)         # first boot: clean storage
    try:
        setup_signing(cfg["ch0"], K_O)
        time.sleep(1.0)
        steps["after_install"] = enforced(cfg)          # full E1/E2: signed works, unsigned refused
        if attack:
            setup_signing(cfg["ch0"], BLANK_KEY, timestamp=0)
            time.sleep(1.0)
            steps["after_attack"] = enforced(cfg)
    finally:
        stop(proc)
    time.sleep(2)
    proc = start(root, cfg, workdir, wipe=False)        # reboot: reload the same storage
    try:
        time.sleep(4)                                    # let the rebooted vehicle settle
        steps["after_reboot"] = reboot_state(cfg)
    finally:
        stop(proc)
    return steps


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--master", type=Path, required=True)
    p.add_argument("--pr", type=Path, required=True)
    p.add_argument("--out", type=Path, default=labkit.REPO / "results/p5-persistence")
    p.add_argument("--name", default="persistence-sitl.json")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    cfg = SITL_CONFIGS["E-ser0off-ch0ser1tcp"]
    res = {"what": "does the blank-key disable (and a normal key) survive a reboot?",
           "platform": "sitl", "config": "E (channel 0 = SERIAL1)",
           "pr": "ArduPilot/ardupilot#34780",
           "master_rev": labkit.git_rev(a.master), "pr_rev": labkit.git_rev(a.pr),
           "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "runs": []}
    for build, root in (("master", a.master), ("pr34780", a.pr)):
        for attack in (False, True):
            steps = run_case(root, cfg, attack)
            res["runs"].append({"build": build, "config": "E",
                                "case": "attack" if attack else "control", "steps": steps})
            print(build, "attack" if attack else "control", json.dumps(steps), flush=True)
            (a.out / a.name).write_text(json.dumps(res, indent=2))
            time.sleep(2)


if __name__ == "__main__":
    main()

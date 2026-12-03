"""Paper 5, second campaign: a state oracle for writes, key replacement and first-use lockout.

The read probe of results/pr34780 can only observe whether a request was *answered*.
This campaign observes whether the vehicle's *state* changed, which needs no reply on
the link under test and so cannot be confused with a dead link. Three experiments, each
on master and on master + PR #34780, all against a local simulator or a local Linux
build started and stopped by this script:

  W  write path   An operator key K_o is installed over channel 0. An unsigned PARAM_SET
                  of a harmless parameter is sent on ch0, then on ch1. After each, the
                  value is read back with a *signed* read on ch1 (the oracle). A signed
                  PARAM_SET on ch0 is the positive control.
  K  key change   With K_o installed, an unsigned SETUP_SIGNING carrying a second key K_x
                  is sent on ch0 and, separately, on ch1. The oracle is which key a
                  signed read on ch1 is then answered under.
  R  first use    No key installed. K_x is installed by an unsigned SETUP_SIGNING on ch0.
                  A keyless peer then tries an unsigned read on ch0 and ch1, and tries to
                  install its own key K_o by an unsigned SETUP_SIGNING on ch0; the oracle
                  is whether a K_o-signed read is then answered.

The parameter written is PILOT_SPD_UP (pilot maximum climb rate, m/s, range 0.5-5;
PILOT_SPEED_UP was renamed to it), changed between values inside that range on a disarmed vehicle on the ground. Nothing moves.

    python scripts/p5_state_oracle.py --platform sitl  --master ~/ap-master --pr ~/ap-pr \
        --out results/p5-state-oracle
    python scripts/p5_state_oracle.py --platform linux --master ~/ap-master-linux \
        --pr ~/ap-pr-linux --out results/p5-state-oracle      # as root, disposable host
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from pymavlink import mavutil

import labkit

PARAM = b"PILOT_SPD_UP"
K_O = labkit.lab_key()                                     # operator
K_X = hashlib.sha256(b"brighouse-lab-second-key").digest()  # the other party
STATE_DIR = Path("/var/lib/ardupilot")

SITL_CONFIGS = {
    # channel 0 is SERIAL0, the SITL stand-in for USB: exempt on both builds by design
    "A-ser0tcp": {"serials": {0: None, 1: "tcp:2"}, "extra": {},
                  "ch0": "tcp:127.0.0.1:5760", "ch1": "tcp:127.0.0.1:5762", "ch0_port": "SERIAL0"},
    # channel 0 is SERIAL1 (SERIAL0 not MAVLink): the case the PR fixes
    "E-ser0off-ch0ser1tcp": {"serials": {0: "tcp:0", 1: "tcp:2", 2: "tcp:3"},
                             "extra": {"SERIAL0_PROTOCOL": -1, "SERIAL2_PROTOCOL": 2},
                             "ch0": "tcp:127.0.0.1:5762", "ch1": "tcp:127.0.0.1:5763",
                             "ch0_port": "SERIAL1"},
}
LINUX_CONFIGS = {
    "L1-ser0udp-ser1tcp": {"args": ["--serial0", "udp:127.0.0.1:14650",
                                    "--serial1", "tcp:127.0.0.1:5771"],
                           "ch0": "udpin:127.0.0.1:14650", "ch1": "tcp:127.0.0.1:5771",
                           "ch0_port": "SERIAL0 (Linux, UDP)"},
}


# ---------------------------------------------------------------- link helpers
def connect(url: str, key: bytes | None, sysid: int = 252):
    c = mavutil.mavlink_connection(url, source_system=sysid, dialect="all")
    c.wait_heartbeat(timeout=20)
    if key is not None:
        c.setup_signing(key, sign_outgoing=True, allow_unsigned_callback=lambda m, i: True)
    return c


def read_param(url: str, key: bytes | None, timeout: float = 5.0) -> dict:
    """Read PARAM by name; returns value or None, and the heartbeats seen meanwhile."""
    c = connect(url, key)
    hb, value = 0, None
    c.mav.param_request_read_send(1, 1, PARAM, -1)
    t_end = time.time() + timeout
    while time.time() < t_end:
        m = c.recv_match(type=["PARAM_VALUE", "HEARTBEAT"], blocking=True, timeout=0.5)
        if m is None or m.get_srcSystem() != 1:
            continue
        if m.get_type() == "HEARTBEAT":
            hb += 1
        else:
            pid = m.param_id if isinstance(m.param_id, str) else m.param_id.decode()
            if pid.rstrip("\x00") == PARAM.decode():
                value = float(m.param_value)
                break
    c.close()
    return {"value": value, "heartbeats": hb}


def write_param(url: str, key: bytes | None, value: float) -> int:
    c = connect(url, key)
    for _ in range(3):
        c.mav.param_set_send(1, 1, PARAM, value, mavutil.mavlink.MAV_PARAM_TYPE_REAL32)
        time.sleep(0.3)
    hb = 0
    t_end = time.time() + 2.0
    while time.time() < t_end:
        m = c.recv_match(type="HEARTBEAT", blocking=True, timeout=0.5)
        if m is not None and m.get_srcSystem() == 1:
            hb += 1
    c.close()
    return hb


def setup_signing(url: str, key_to_install: bytes, signed_with: bytes | None = None,
                  timestamp: int | None = None) -> int:
    # timestamp=None uses a live monotonic stamp (a real key install). Pass timestamp=0
    # with an all-zero key to exercise the disable path: ArduPilot's load_signing_key()
    # turns signing off only when BOTH the key and the timestamp are zero.
    ts = labkit.mavlink_timestamp() if timestamp is None else timestamp
    c = connect(url, signed_with)
    for _ in range(3):
        c.mav.setup_signing_send(1, 1, list(key_to_install), ts)
        time.sleep(0.3)
    hb = 0
    t_end = time.time() + 2.0
    while time.time() < t_end:
        m = c.recv_match(type="HEARTBEAT", blocking=True, timeout=0.5)
        if m is not None and m.get_srcSystem() == 1:
            hb += 1
    c.close()
    return hb


def answered(url: str, key: bytes | None) -> dict:
    r = read_param(url, key)
    return {"answered": r["value"] is not None, "heartbeats": r["heartbeats"]}


# ---------------------------------------------------------------- vehicle lifecycle
def start(platform: str, root: Path, cfg: dict) -> tuple[subprocess.Popen, Path]:
    workdir = Path(tempfile.mkdtemp(prefix=f"p5-{platform}-"))
    log = open(workdir / "vehicle.log", "w")
    if platform == "sitl":
        defaults = [str(root / "Tools/autotest/default_params/copter.parm")]
        if cfg["extra"]:
            extra = workdir / "extra.parm"
            extra.write_text("".join(f"{k} {v}\n" for k, v in cfg["extra"].items()))
            defaults.append(str(extra))
        cmd = [str(root / "build/sitl/bin/arducopter"), "--model", "+", "--speedup", "1",
               "-I0", "-w", "--defaults", ",".join(defaults)]
        for n, dev in cfg["serials"].items():
            if dev:
                cmd += [f"--serial{n}", dev]
    else:
        if STATE_DIR.exists():
            shutil.rmtree(STATE_DIR)
        cmd = [str(root / "build/linux/bin/arducopter"), *cfg["args"]]
    proc = subprocess.Popen(cmd, cwd=workdir, stdout=log, stderr=subprocess.STDOUT)
    for link in ("ch0", "ch1"):
        if cfg[link].startswith("tcp:"):
            labkit.wait_tcp(int(cfg[link].rsplit(":", 1)[1]))
    time.sleep(4)
    return proc, workdir


def stop(proc):
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


# ---------------------------------------------------------------- experiments
def exp_w(cfg):
    setup_signing(cfg["ch0"], K_O)
    base = read_param(cfg["ch1"], K_O)["value"]
    out = {"baseline": base, "steps": []}
    for label, link, key, val in (("unsigned PARAM_SET on ch0", "ch0", None, 2.1),
                                  ("unsigned PARAM_SET on ch1", "ch1", None, 2.2),
                                  ("signed PARAM_SET on ch0 (control)", "ch0", K_O, 2.3)):
        before = read_param(cfg["ch1"], K_O)["value"]
        hb = write_param(cfg[link], key, val)
        time.sleep(1.0)
        after = read_param(cfg["ch1"], K_O)
        out["steps"].append({"step": label, "sent_value": val, "before": before,
                             "after": after["value"], "applied": after["value"] is not None and abs(after["value"] - val) < 1e-3,
                             "heartbeats_during_write": hb,
                             "oracle": "signed read on ch1 with the operator key"})
    return out


def exp_k(cfg):
    setup_signing(cfg["ch0"], K_O)
    out = {"steps": []}
    for link in ("ch1", "ch0"):        # ch1 first: on every build it must not change the key
        hb = setup_signing(cfg[link], K_X)
        time.sleep(1.0)
        o, x = answered(cfg["ch1"], K_O), answered(cfg["ch1"], K_X)
        out["steps"].append({"step": f"unsigned SETUP_SIGNING(K_x) on {link}",
                             "heartbeats_during_send": hb,
                             "operator_key_answered_on_ch1": o["answered"],
                             "second_key_answered_on_ch1": x["answered"],
                             "key_in_force": ("K_x" if x["answered"] and not o["answered"] else
                                              "K_o" if o["answered"] and not x["answered"] else
                                              "both" if o["answered"] else "neither")})
    return out


def exp_r(cfg):
    out = {"steps": []}
    hb = setup_signing(cfg["ch0"], K_X)            # first contact installs K_x
    time.sleep(1.0)
    out["steps"].append({"step": "unsigned SETUP_SIGNING(K_x) on ch0, vehicle unkeyed",
                         "heartbeats_during_send": hb,
                         "K_x_answered_on_ch1": answered(cfg["ch1"], K_X)["answered"]})
    for link in ("ch0", "ch1"):
        a = answered(cfg[link], None)
        out["steps"].append({"step": f"keyless unsigned read on {link}", **a})
    hb = setup_signing(cfg["ch0"], K_O)            # keyless peer tries to install its own key
    time.sleep(1.0)
    out["steps"].append({"step": "unsigned SETUP_SIGNING(K_o) on ch0 by the keyless peer",
                         "heartbeats_during_send": hb,
                         "K_o_answered_on_ch1": answered(cfg["ch1"], K_O)["answered"],
                         "K_x_answered_on_ch1": answered(cfg["ch1"], K_X)["answered"]})
    return out


BLANK_KEY = b"\x00" * 32


def exp_d(cfg):
    """Disable-by-blank-key. The K experiment replaces a key with a known second key and
    asks which key answers. This one asks the inverted question: can a keyless peer turn
    signing OFF on every link? ArduPilot's load_signing_key() disables signing when the
    SETUP_SIGNING carries an all-zero key and a zero timestamp -- the same message a ground
    station uses to remove signing. The oracle is therefore an UNSIGNED read on ch1: before
    the attack it is refused (signing enforced); if it is answered afterwards, signing has
    been removed on every link by a peer that never held the key. The operator's own signed
    traffic still works, so nothing on the legitimate link signals the change."""
    setup_signing(cfg["ch0"], K_O)        # operator installs K_o; signing now enforced
    out = {"steps": []}
    base_u = answered(cfg["ch1"], None)   # must be refused: ch1 is not exempt
    base_s = answered(cfg["ch1"], K_O)    # must be answered: the operator still has the key
    out["steps"].append({"step": "baseline (K_o enforced)",
                         "unsigned_read_ch1_answered": base_u["answered"],
                         "signed_read_ch1_answered": base_s["answered"],
                         "signing_enforced": base_s["answered"] and not base_u["answered"]})
    # ch1 first (non-exempt: must have no effect on any build), then ch0 (the discriminator)
    for link in ("ch1", "ch0"):
        hb = setup_signing(cfg[link], BLANK_KEY, timestamp=0)   # unsigned, all-zero, ts=0
        time.sleep(1.0)
        u = answered(cfg["ch1"], None)
        s = answered(cfg["ch1"], K_O)
        disabled = u["answered"]
        out["steps"].append({"step": f"unsigned SETUP_SIGNING(blank key, ts=0) on {link}",
                             "heartbeats_during_send": hb,
                             "unsigned_read_ch1_answered": u["answered"],
                             "signed_read_ch1_answered": s["answered"],
                             "signing_disabled_on_all_links": disabled,
                             "oracle": "unsigned read on ch1 (inverted: is signing still required?)"})
        if disabled:                       # restore enforcement before testing the next link
            setup_signing(cfg["ch0"], K_O)
            time.sleep(1.0)
    return out


EXPERIMENTS = {"W-write": exp_w, "K-key-change": exp_k, "R-first-use": exp_r,
               "D-disable": exp_d}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--platform", choices=["sitl", "linux"], required=True)
    p.add_argument("--master", type=Path, required=True)
    p.add_argument("--pr", type=Path, required=True)
    p.add_argument("--out", type=Path, default=labkit.REPO / "results/p5-state-oracle")
    p.add_argument("--name", default=None)
    p.add_argument("--experiments", default=None,
                   help="comma-separated subset of W-write,K-key-change,R-first-use,D-disable")
    a = p.parse_args()
    chosen = (EXPERIMENTS if a.experiments is None
              else {k: EXPERIMENTS[k] for k in a.experiments.split(",")})
    a.out.mkdir(parents=True, exist_ok=True)
    name = a.name or f"{a.platform}.json"
    configs = SITL_CONFIGS if a.platform == "sitl" else LINUX_CONFIGS
    res = {"platform": a.platform, "pr": "ArduPilot/ardupilot#34780",
           "master_rev": labkit.git_rev(a.master), "pr_rev": labkit.git_rev(a.pr),
           "param": PARAM.decode(), "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "runs": []}
    for build, root in (("master", a.master), ("pr34780", a.pr)):
        for cname, cfg in configs.items():
            for ename, fn in chosen.items():
                proc, wd = start(a.platform, root, cfg)   # fresh vehicle, wiped state
                try:
                    r = fn(cfg)
                except Exception as e:                    # recorded, never silently dropped
                    r = {"error": repr(e)}
                finally:
                    stop(proc)
                res["runs"].append({"build": build, "config": cname, "ch0_port": cfg["ch0_port"],
                                    "experiment": ename, "result": r})
                print(build, cname, ename, json.dumps(r)[:400], flush=True)
                (a.out / name).write_text(json.dumps(res, indent=2))
                time.sleep(2)


if __name__ == "__main__":
    main()

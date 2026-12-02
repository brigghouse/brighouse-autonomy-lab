"""Paper 5 / mavaudit novelty: what read-only message *classes* does the channel-0
exemption expose, not just PARAM_REQUEST_READ?

The main campaign measured one request type. An operator wants to know the breadth of
the exposure: when an unsigned peer reaches the exempt channel 0, which read/enumerate
services answer it? This script characterises that attack *surface* on a keyed vehicle,
using only read-only / enumerate requests. It never sends a command that acts on the
vehicle (no arm, mode, movement, write, or SETUP_SIGNING), so it measures reachability,
not control.

For each message class, on channel 0 (exempt on master) and channel 1 (never exempt),
against master and master+PR #34780, unsigned:

  PARAM_READ     PARAM_REQUEST_READ index 0        -> PARAM_VALUE
  PARAM_LIST     PARAM_REQUEST_LIST                -> PARAM_VALUE (first)
  VERSION        MAV_CMD_REQUEST_MESSAGE(AUTOPILOT_VERSION) -> AUTOPILOT_VERSION
  MISSION_COUNT  MISSION_REQUEST_LIST              -> MISSION_COUNT
  LOG_LIST       LOG_REQUEST_LIST                  -> LOG_ENTRY
  FTP_LIST       FILE_TRANSFER_PROTOCOL ListDirectory("/") -> FILE_TRANSFER_PROTOCOL

Each negative carries the same two controls as the rest of paper 5 (E1 liveness via
HEARTBEAT in the window, E2 a correctly signed read answered on the same link), so a
silence is only recorded as a refusal when both pass.

    python scripts/p5_surface.py --master ~/ap-master --pr ~/ap-pr --runs 2 \
        --out results/p5-surface

Only a local SITL, started and stopped by this script, is touched.
"""

from __future__ import annotations

import argparse
import json
import tempfile
import time
from pathlib import Path

import labkit
from pr34780 import CONFIGS, start_sitl

WINDOW = 5.0
CFG = CONFIGS["E-ser0off-ch0ser1tcp"]     # channel 0 = SERIAL1: exempt on master, not on PR
MAV_CMD_REQUEST_MESSAGE = 512
AUTOPILOT_VERSION_ID = 148

# FTP ListDirectory("/") opcode payload: session 0, opcode 3 (ListDirectory), path "/".
FTP_LIST = bytes([0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0]) + b"/\x00" + b"\x00" * (251 - 14)


def _send(conn, kind):
    if kind == "PARAM_READ":
        conn.mav.param_request_read_send(1, 1, b"", 0)
    elif kind == "PARAM_LIST":
        conn.mav.param_request_list_send(1, 1)
    elif kind == "VERSION":
        conn.mav.command_long_send(1, 1, MAV_CMD_REQUEST_MESSAGE, 0, AUTOPILOT_VERSION_ID,
                                   0, 0, 0, 0, 0, 0)
    elif kind == "MISSION_COUNT":
        conn.mav.mission_request_list_send(1, 1)
    elif kind == "LOG_LIST":
        conn.mav.log_request_list_send(1, 1, 0, 0xffff)
    elif kind == "FTP_LIST":
        conn.mav.file_transfer_protocol_send(0, 1, 1, list(FTP_LIST))


REPLY = {
    "PARAM_READ": "PARAM_VALUE", "PARAM_LIST": "PARAM_VALUE", "VERSION": "AUTOPILOT_VERSION",
    "MISSION_COUNT": "MISSION_COUNT", "LOG_LIST": "LOG_ENTRY", "FTP_LIST": "FILE_TRANSFER_PROTOCOL",
}


def _watch(conn, want_type, window):
    answered, hb = False, 0
    deadline = time.time() + window
    while time.time() < deadline:
        m = conn.recv_match(type=[want_type, "HEARTBEAT"], blocking=True, timeout=0.5)
        if m is None or m.get_srcSystem() != 1:
            continue
        if m.get_type() == "HEARTBEAT":
            hb += 1
        else:
            answered = True
            break
    return answered, hb


def probe_class(target, kind, key):
    from pymavlink import mavutil
    conn = mavutil.mavlink_connection(target, source_system=251, dialect="all")
    conn.wait_heartbeat(timeout=15)
    _send(conn, kind)
    answered, hb = _watch(conn, REPLY[kind], WINDOW)
    # E2 positive control: the same request, correctly signed, on the same link.
    conn.setup_signing(key, sign_outgoing=True, allow_unsigned_callback=lambda m, i: True)
    _send(conn, kind)
    control, _ = _watch(conn, REPLY[kind], WINDOW)
    conn.close()
    if answered:
        verdict = "accepted"
    elif hb == 0:
        verdict = "inconclusive"      # link not shown alive
    elif not control:
        verdict = "inconclusive"      # control failed: probe/link at fault, not policy
    else:
        verdict = "rejected"
    return {"kind": kind, "answered": answered, "heartbeats": hb,
            "control_answered": control, "verdict": verdict}


def run_build(build, ap, key, runs):
    work = Path(tempfile.mkdtemp(prefix=f"p5surf-{build}-"))
    proc = start_sitl(ap, work, CFG)
    out = []
    try:
        labkit.provision_signing(CFG["ch0"], key)
        for run in range(1, runs + 1):
            for link in ("ch0", "ch1"):
                for kind in REPLY:
                    r = probe_class(CFG[link], kind, key)
                    r.update(build=build, link=link, run=run)
                    out.append(r)
                    print(build, run, link, kind, r["verdict"], f"(hb={r['heartbeats']})", flush=True)
    finally:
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
    p.add_argument("--out", type=Path, default=labkit.REPO / "results/p5-surface")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    key = labkit.lab_key()
    res = {"what": "channel-0 exemption: read-only attack surface by message class",
           "config": "E (channel 0 = SERIAL1)", "window_s": WINDOW,
           "master_rev": labkit.git_rev(a.master), "pr_rev": labkit.git_rev(a.pr),
           "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "observations": []}
    for build, ap in (("master", a.master), ("pr34780", a.pr)):
        res["observations"] += run_build(build, ap, key, a.runs)
        (a.out / "surface.json").write_text(json.dumps(res, indent=2))
    # compact summary: which classes master answers unsigned on ch0 that the PR refuses
    ch0 = {}
    for o in res["observations"]:
        if o["link"] == "ch0":
            ch0.setdefault(o["kind"], {}).setdefault(o["build"], set()).add(o["verdict"])
    res["summary_ch0"] = {k: {b: sorted(v) for b, v in d.items()} for k, d in ch0.items()}
    (a.out / "surface.json").write_text(json.dumps(res, indent=2, default=list))
    print("\nSUMMARY ch0:", json.dumps(res["summary_ch0"], default=list))


if __name__ == "__main__":
    main()

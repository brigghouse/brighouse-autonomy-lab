"""`mavaudit verify`: prove, with the operator's own key, whether a link actually
*enforces* MAVLink 2 signing, instead of only flagging that unsigned traffic was seen.

The passive `scan` can tell that frames are unsigned, and the unsigned active probe can
tell that an unsigned request was *answered*. Neither can prove the opposite: that a
silent link is refusing unsigned requests rather than merely idle or dead. This command
closes that gap with the state-oracle method used in the lab's paper 5:

  E1  liveness        a HEARTBEAT from the vehicle arrives in the measurement window
  E2  signed control  a correctly signed read (with the operator's key) is answered
  then an unsigned read is sent, and the verdict is:
      answered            -> signing NOT enforced on this link (exposed)
      silent, E1 & E2 ok  -> signing enforced (verified refusal)
      otherwise           -> inconclusive (link or key problem; stated, never a pass)

It is strictly read-only: it signs with the key the operator supplies and sends only
PARAM_REQUEST_READ. It never writes a parameter, sends SETUP_SIGNING, or changes the key.
Where it finds the link exposed, it reports -- as a derived advisory, without performing
it -- that the same exemption also reaches the other read/enumerate services and the
SETUP_SIGNING key-change path; see results/p5-surface and ArduPilot issue #34489.
"""

from __future__ import annotations

import hashlib
import sys
import time

from pymavlink import mavutil

from .checks import Finding, Observer
from .safety import ScopeError, check_scope

WINDOW = 5.0
PARAM_INDEX = 0


def key_from_args(key_hex: str | None, key_pass: str | None) -> bytes:
    if key_hex:
        b = bytes.fromhex(key_hex.strip())
        if len(b) != 32:
            raise ValueError("signing key must be 32 bytes (64 hex characters)")
        return b
    if key_pass:
        return hashlib.sha256(key_pass.encode()).digest()
    raise ValueError("verify needs the vehicle's signing key: --key-hex <64 hex> or --key-pass <phrase>")


def _watch(conn, want="PARAM_VALUE"):
    answered, hb = False, 0
    deadline = time.time() + WINDOW
    while time.time() < deadline:
        m = conn.recv_match(type=[want, "HEARTBEAT"], blocking=True, timeout=0.5)
        if m is None:
            continue
        if m.get_type() == "HEARTBEAT":
            hb += 1
            sysid = m.get_srcSystem()
        elif int(getattr(m, "param_index", -2)) == PARAM_INDEX:
            answered = True
            break
    return answered, hb


def verify_link(target: str, key: bytes, source_system: int, observer: Observer) -> dict:
    # One connection throughout: SITL TCP serial serves a single client, and a second
    # connection to the same link would receive no traffic. The unsigned read goes first,
    # then signing is enabled on the same connection for the control.
    conn = mavutil.mavlink_connection(target, source_system=source_system, dialect="all")
    conn.mav.robust_parsing = True
    hb = conn.wait_heartbeat(timeout=15)
    sysid = hb.get_srcSystem() if hb else 1
    compid = hb.get_srcComponent() if hb else 1

    # unsigned read, measured with liveness in the same window
    conn.mav.param_request_read_send(sysid, compid, b"", PARAM_INDEX)
    unsigned_answered, hb_window = _watch(conn)

    # E2 signed positive control on the same connection
    conn.setup_signing(key, sign_outgoing=True, allow_unsigned_callback=lambda m, i: True)
    conn.mav.param_request_read_send(sysid, compid, b"", PARAM_INDEX)
    signed_ok, _ = _watch(conn)
    conn.close()

    if unsigned_answered:
        verdict = "exposed"
    elif not signed_ok:
        verdict = "inconclusive_control"   # key wrong or link down: cannot attribute the silence
    elif hb_window == 0:
        verdict = "inconclusive_liveness"
    else:
        verdict = "enforced"
    return {"sysid": sysid, "compid": compid, "verdict": verdict,
            "signed_control_answered": signed_ok, "unsigned_answered": unsigned_answered,
            "heartbeats_in_window": hb_window}


def findings_for(v: dict) -> list[Finding]:
    name = f"{v['sysid']}/{v['compid']}"
    cra_auth = ["Annex I.I.2(d) protection from unauthorised access",
                "Annex I.I.2(f) integrity of data and commands"]
    if v["verdict"] == "exposed":
        return [Finding(
            "MAV-010", "high", "Signing not enforced: unsigned request answered under a valid key",
            "With a correct signing key provisioned, an unsigned PARAM_REQUEST_READ on this link was "
            "still answered. The link does not enforce signing (e.g. a channel-0 / USB-style exemption "
            "on a non-local port). The same exemption reaches the other read/enumerate services "
            "(parameter list, mission, logs, MAVLink FTP directory listing) and the SETUP_SIGNING "
            "key-change path; see ArduPilot issue #34489 and results/p5-surface.",
            name, cra_auth + ["Annex I.I.2(j) limit attack surface"],
            "Ensure channel 0 on this board is the local USB/console port, or apply the fix that limits "
            "the exemption to the USB port (ArduPilot PR #34780); re-verify until this link reports enforced.",
        )]
    if v["verdict"] == "enforced":
        return [Finding(
            "MAV-011", "info", "Signing enforced on this link (verified refusal)",
            "An unsigned PARAM_REQUEST_READ was not answered, while the vehicle was live (heartbeats "
            "in the window) and a correctly signed read on the same link was answered. The refusal is "
            "observed, not a timeout.", name, cra_auth,
            "No action: this link rejects unsigned requests. Re-run after firmware or serial-port changes.",
        )]
    if v["verdict"] == "inconclusive_control":
        return [Finding(
            "MAV-012", "medium", "Could not verify: signed control went unanswered",
            "A read signed with the supplied key was not answered, so a silence on the unsigned read "
            "cannot be attributed to the signing policy. The key may be wrong for this vehicle, or the "
            "link may be down.", name, cra_auth,
            "Check that the key matches the vehicle's provisioned key and that the link is up, then re-run.",
        )]
    return [Finding(
        "MAV-013", "medium", "Could not verify: vehicle not shown live",
        "No HEARTBEAT arrived during the unsigned-read window, so the link cannot be shown to have been "
        "up when the read went unanswered.", name, cra_auth,
        "Re-run with the vehicle powered and the link active.",
    )]


def run(args) -> int:
    try:
        key = key_from_args(getattr(args, "key_hex", None), getattr(args, "key_pass", None))
    except ValueError as e:
        print(f"[verify] {e}", file=sys.stderr)
        return 2
    try:
        check_scope(args.target, args.authorized, args.scope_ref, active=True)
    except ScopeError as e:
        print(f"[scope] {e}", file=sys.stderr)
        return 2
    observer = Observer()
    v = verify_link(args.target, key, args.source_system, observer)
    findings = findings_for(v)
    print(render(args.target, v, findings))
    return 3 if v["verdict"] == "exposed" else 0


def render(target: str, v: dict, findings: list[Finding]) -> str:
    head = {"exposed": "EXPOSED — signing not enforced on this link",
            "enforced": "ENFORCED — unsigned requests refused (verified)",
            "inconclusive_control": "INCONCLUSIVE — signed control unanswered",
            "inconclusive_liveness": "INCONCLUSIVE — vehicle not shown live"}[v["verdict"]]
    lines = [f"# mavaudit verify — {target}", "", f"**{head}**", "",
             f"- system {v['sysid']}/{v['compid']}",
             f"- signed control answered: {v['signed_control_answered']}",
             f"- unsigned request answered: {v['unsigned_answered']}",
             f"- heartbeats during window: {v['heartbeats_in_window']}", ""]
    for f in findings:
        lines += [f"## [{f.severity.upper()}] {f.id} {f.title}", f.detail,
                  f"*Remediation:* {f.recommendation}", ""]
    return "\n".join(lines)

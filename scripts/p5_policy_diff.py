"""Compare the unsigned-acceptance policy of ArduPilot and PX4 from their own source.

The paper's measurements are of ArduPilot. The obvious question a reader asks is whether
the other large open-source autopilot shares the exemption. Answering it by quoting
documentation is weak, because the whole point of the paper is that an implementation's
acceptance rule is what decides, not its prose. So this script reads the two acceptance
policies out of the source of record and states the differences structurally.

It is static analysis of public code: no vehicle, no simulator, no network. Each claim is
a named predicate over a named file at a named commit, so a reader can re-run it.

    python scripts/p5_policy_diff.py --ardupilot ~/ap/ap-master --px4-dir ~/px4 \\
        --out results/p5-policy-diff

Either source may instead be a directory of files already fetched; what is recorded is
the sha256 of each file read, with the revision when the directory is a git checkout.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

AP_FILES = {
    "acceptance": "libraries/GCS_MAVLink/GCS_Signing.cpp",
}
PX4_FILES = {
    "acceptance": "src/modules/mavlink/mavlink_sign_control.cpp",
    "dispatch": "src/modules/mavlink/mavlink_main.cpp",
}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def git_rev(d: Path) -> str | None:
    try:
        return subprocess.run(["git", "-C", str(d), "rev-parse", "--short=9", "HEAD"],
                              capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return None


def body(text: str, signature: str) -> str:
    """The brace-balanced body of the function whose definition line contains `signature`."""
    i = text.find(signature)
    if i < 0:
        raise SystemExit(f"not found in source: {signature!r}")
    start = text.index("{", i)
    depth, j = 0, start
    while j < len(text):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return text[start:j + 1]
        j += 1
    raise SystemExit(f"unbalanced braces after {signature!r}")


def analyse_ardupilot(src: Path) -> dict:
    t = (src / AP_FILES["acceptance"]).read_text()
    accept = body(t, "accept_unsigned_callback(const mavlink_status_t")
    setup = body(t, "void GCS_MAVLINK::handle_setup_signing")
    allow = re.findall(r"MAVLINK_MSG_ID_(\w+)", t.split("accept_list[]")[1].split("}")[0]) \
        if "accept_list[]" in t else []
    return {
        "exemption_is_per_channel": "mavlink_get_channel_status(MAVLINK_COMM_0)" in accept,
        "channel0_exempt_unconditionally": bool(
            re.search(r"MAVLINK_COMM_0\)\)\s*\{\s*(//[^\n]*\n\s*)*return true;", accept)),
        "channel0_exempt_only_when_usb": "is_usb()" in accept or "port_is_usb()" in accept,
        "unsigned_allow_list": sorted(allow),
        "setup_signing_checks_signed_flag": "MAVLINK_IFLAG_SIGNED" in setup,
        "setup_signing_checks_armed": "get_soft_armed" in setup,
        # with no key, or an all-zero one, the parser is given no signing state at all,
        # so no signature is checked: look for that in the loader's body, not anywhere
        # in the file
        "accepts_everything_before_a_key_exists": bool(
            re.search(r"all_zero[\s\S]{0,200}?_channel_status\.signing\s*=\s*nullptr",
                      body(t, "void GCS_MAVLINK::load_signing_key"))),
    }


def analyse_px4(src: Path) -> dict:
    t = (src / PX4_FILES["acceptance"]).read_text()
    d = (src / PX4_FILES["dispatch"]).read_text()
    accept = body(t, "bool MavlinkSignControl::accept_unsigned")
    setup = body(t, "MavlinkSignControl::check_for_signing")
    allow = re.findall(r"MAVLINK_MSG_ID_(\w+)",
                       t.split("unsigned_messages[] =")[1].split("};")[0])
    traffic = re.findall(r"MAVLINK_MSG_ID_(\w+)",
                         t.split("unsigned_traffic_messages[] =")[1].split("};")[0])
    return {
        "exemption_is_per_channel": "MAVLINK_COMM_0" in accept,
        "channel0_exempt_unconditionally": False if "MAVLINK_COMM_0" not in accept else None,
        "unsigned_allow_list": sorted(allow),
        "unsigned_allow_list_traffic_links": sorted(traffic),
        # a blank key disables signing: that path does check the signed flag
        "blank_key_requires_signed_message": "MAVLINK_IFLAG_SIGNED" in setup,
        # replacing a non-blank key does not re-check it locally; it is unreachable
        # unsigned because the acceptance policy above drops the frame first
        "key_replacement_checks_signed_flag_locally": bool(
            re.search(r"memcpy\(_mavlink_signing\.secret_key[\s\S]{0,400}?"
                      r"MAVLINK_IFLAG_SIGNED", setup)),
        "setup_signing_checks_armed": bool(
            re.search(r"MAVLINK_MSG_ID_SETUP_SIGNING[\s\S]{0,2000}?ARMING_STATE_ARMED", d)),
        "setup_signing_never_forwarded": "SETUP_SIGNING" in d and "not forwarded" in d,
        "accepts_everything_before_a_key_exists": bool(
            re.search(r"if\s*\(!_is_signing_initialized\)\s*\{\s*return true;", accept)),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ardupilot", type=Path, required=True)
    ap.add_argument("--px4-dir", type=Path, required=True)
    ap.add_argument("--px4-rev", default=None,
                    help="revision the PX4 files were taken from, when the directory is "
                         "a set of fetched files rather than a git checkout")
    ap.add_argument("--out", type=Path, default=REPO / "results/p5-policy-diff")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)

    apd, px4d = analyse_ardupilot(a.ardupilot), analyse_px4(a.px4_dir)
    rep = {
        "what": "unsigned-acceptance policy of ArduPilot and PX4, read from source",
        "method": ("static reading of the acceptance callback and the SETUP_SIGNING handler "
                   "in each project; no vehicle, simulator or network involved"),
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "sources": {
            "ardupilot": {"rev": git_rev(a.ardupilot),
                          "files": {k: {"path": v, "sha256_16": sha256(a.ardupilot / v)}
                                    for k, v in AP_FILES.items()}},
            "px4": {"rev": git_rev(a.px4_dir) or a.px4_rev,
                    "files": {k: {"path": v, "sha256_16": sha256(a.px4_dir / v)}
                              for k, v in PX4_FILES.items()}},
        },
        "ardupilot": apd,
        "px4": px4d,
        "findings": [],
    }

    f = rep["findings"]
    if apd["exemption_is_per_channel"] and not px4d["exemption_is_per_channel"]:
        f.append("ArduPilot exempts by channel; PX4 exempts by message identifier only, so "
                 "PX4 has no trusted-channel exemption for an attacker to land on.")
    if apd["channel0_exempt_unconditionally"]:
        f.append("On this ArduPilot revision channel 0 is exempt unconditionally.")
    if apd["channel0_exempt_only_when_usb"]:
        f.append("On this ArduPilot revision channel 0 is exempt only when the port "
                 "reports itself as USB.")
    if not apd["setup_signing_checks_signed_flag"]:
        f.append("ArduPilot's SETUP_SIGNING handler does not check whether the request was "
                 "signed; the only local guard is the armed check.")
    if not px4d["key_replacement_checks_signed_flag_locally"]:
        f.append("PX4's key-replacement path does not check the signed flag locally either; "
                 "what protects it is positional, the acceptance policy dropping an "
                 "unsigned SETUP_SIGNING before the handler runs.")
    if px4d["blank_key_requires_signed_message"]:
        f.append("PX4 does check the signed flag locally for the one case that disables "
                 "signing with a blank key.")
    if apd["accepts_everything_before_a_key_exists"] and \
            px4d["accepts_everything_before_a_key_exists"]:
        f.append("Both accept everything before a key exists: first-use trust is shared.")

    (a.out / "policy-diff.json").write_text(json.dumps(rep, indent=2))
    print(json.dumps({k: rep[k] for k in ("ardupilot", "px4")}, indent=2))
    print("\nfindings:")
    for x in f:
        print(" -", x)


if __name__ == "__main__":
    main()

"""Paper 5: census of every ArduPilot ChibiOS board definition.

For each board directory with a hwdef.dat in libraries/AP_HAL_ChibiOS/hwdef/, run
ArduPilot's own hwdef generator (the code that produces the board's hwdef.h at build
time, includes resolved) and record:
  - SERIAL_ORDER, i.e. which physical device each SERIALn is;
  - the default protocol of each SERIALn (hwdef DEFAULT_SERIALn_PROTOCOL, the board's
    default parameter file, else AP_SerialManager's built-in default);
  - therefore which port is MAVLink channel 0 at defaults (lowest-index MAVLink port);
  - whether that port is USB in the generated config (an OTG entry), which is exactly
    the flag PR #34780 makes is_usb() return.
master exempts channel 0 whatever it is; the PR exempts it only if it is USB.
No firmware is compiled and no hardware is needed.

    python scripts/p5_board_census.py --ardupilot ~/ap-pr --out results/p5-board-census
"""
from __future__ import annotations
import argparse, json, multiprocessing as mp, os, re, sys, tempfile, io, contextlib
from pathlib import Path

BUILTIN = {0: 2, 1: 2, 2: 2, 3: 5, 4: 5}  # AP_SerialManager defaults: MAVLink2, MAVLink2, MAVLink2, GPS, GPS
MAVLINK = {1, 2}
PROTO_NAMES = {"SerialProtocol_MAVLink": 1, "SerialProtocol_MAVLink2": 2, "SerialProtocol_None": -1,
               "SerialProtocol_GPS": 5, "SerialProtocol_RCIN": 23, "SerialProtocol_MSP": 32,
               "SerialProtocol_MSP_DisplayPort": 42, "SerialProtocol_ESCTelemetry": 16,
               "SerialProtocol_SLCAN": 22, "SerialProtocol_DroneCAN": 41, "SerialProtocol_Rangefinder": 9,
               "SerialProtocol_FrSky_SPort_Passthrough": 10, "SerialProtocol_DDS_XRCE": 45,
               "SerialProtocol_MAVLinkHL": 43, "SerialProtocol_Scripting": 28}


def one(args):
    root, board = args
    hwdir = Path(root) / "libraries/AP_HAL_ChibiOS/hwdef"
    sys.path.insert(0, str(hwdir / "scripts"))
    import chibios_hwdef  # noqa
    out = tempfile.mkdtemp(prefix=f"hw-{board}-")
    empty = Path(out) / "empty.parm"; empty.write_text("")
    rec = {"board": board}
    os.chdir(hwdir / board)
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            c = chibios_hwdef.ChibiOSHWDef(outdir=out, bootloader=False, signed_fw=False,
                                           hwdef=[str(hwdir / board / "hwdef.dat")],
                                           default_params_filepath=("defaults.parm" if (hwdir / board / "defaults.parm").exists() else str(empty)), quiet=True)
            c.run()
        order = c.get_config("SERIAL_ORDER", required=False, aslist=True) or []
        hdr = (Path(out) / "hwdef.h").read_text(errors="replace")
        env = getattr(c, "env_vars", {}) or {}
        rec["periph"] = str(env.get("AP_PERIPH", "0")) not in ("0", "", "None") or "AP_PERIPH" in (hwdir / board / "hwdef.dat").read_text(errors="replace")
        rec["iomcu"] = bool(env.get("IOMCU_FW")) if "IOMCU_FW" in env else None
        defaults = (Path(out) / "processed_defaults.parm")
        dtext = defaults.read_text(errors="replace") if defaults.exists() else ""
        ports = []
        for i, dev in enumerate(order[:10]):
            proto, src = BUILTIN.get(i, -1), "AP_SerialManager default"
            m = re.search(rf"#define DEFAULT_SERIAL{i}_PROTOCOL\s+(\S+)", hdr)
            if m:
                tok = m.group(1)
                proto = int(tok) if tok.lstrip("-").isdigit() else PROTO_NAMES.get(tok, tok)
                src = "hwdef DEFAULT_SERIALn_PROTOCOL"
            if dev.startswith("OTG2") and re.search(r"#define HAL_OTG2_PROTOCOL\s+(\S+)", hdr):
                tok = re.search(r"#define HAL_OTG2_PROTOCOL\s+(\S+)", hdr).group(1)
                proto, src = PROTO_NAMES.get(tok, tok), "hwdef HAL_OTG2_PROTOCOL"
            m = re.search(rf"^SERIAL{i}_PROTOCOL\s*,?\s*(-?\d+)", dtext, re.M)
            if m:
                proto, src = int(m.group(1)), "board default parameters"
            ports.append({"serial": i, "device": dev, "usb": dev.startswith("OTG"),
                          "protocol": proto, "protocol_source": src})
        rec["ports"] = ports
        ch0 = next((p for p in ports if p["device"] != "EMPTY" and p["protocol"] in MAVLINK), None)
        rec["ch0"] = ch0
        rec["serial0"] = ports[0] if ports else None
        rec["has_usb"] = any(p["usb"] for p in ports)
    except BaseException as e:  # noqa
        import traceback; rec["error"] = (repr(e) + " " + traceback.format_exc()[-300:])[:600]
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ardupilot", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    hwdir = a.ardupilot / "libraries/AP_HAL_ChibiOS/hwdef"
    boards = sorted(d.name for d in hwdir.iterdir() if (d / "hwdef.dat").exists())
    with mp.Pool(2) as pool:
        recs = pool.map(one, [(str(a.ardupilot), b) for b in boards], chunksize=4)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "census.json").write_text(json.dumps(recs, indent=1))
    print(len(recs), "boards;", sum("error" in r for r in recs), "errors")


if __name__ == "__main__":
    main()

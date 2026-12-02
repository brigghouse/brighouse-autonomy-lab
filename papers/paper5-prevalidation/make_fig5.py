"""Figure and table for Paper 5, generated from the committed records.

Reads results/pr34780/*.json and results/linux-hal-ch0/*.json and writes
  fig_matrix.pdf   - every observation of run 1, by build, configuration and case
  stats.tex        - macros with the counts quoted in the text
Run from the repository root:  python papers/paper5-prevalidation/make_fig5.py
"""
from __future__ import annotations

import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "papers" / "common"))
import figstyle  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

OUT = pathlib.Path(__file__).resolve().parent
FILES = {
    "sitl": ["results/pr34780/pr34780.json", "results/pr34780/pr34780-run2.json"],
    "linux": ["results/linux-hal-ch0/linux-hal-ch0.json", "results/linux-hal-ch0/linux-hal-ch0-run2.json"],
}
CASES = [("unkeyed", "ch0", False), ("unkeyed", "ch1", False),
         ("keyed", "ch0", False), ("keyed", "ch0", True),
         ("keyed", "ch1", False), ("keyed", "ch1", True)]
CASE_LABELS = ["no key\nch0", "no key\nch1", "key, unsigned\nch0", "key, signed\nch0",
               "key, unsigned\nch1", "key, signed\nch1"]
CFG_SHORT = {"A-ser0tcp": "A", "B-ser0udp": "B", "E-ser0off-ch0ser1tcp": "E",
             "F-ser0off-ch0ser1udp": "F", "L1-ser0udp-ser1tcp": "L1", "L2-ser0tcp-ser1udp": "L2"}


def load(path):
    d = json.loads((ROOT / path).read_text())
    idx = {}
    for r in d["runs"]:
        for c in r["cases"]:
            idx[(r["build"], r["config"], c["state"], c["link"], c["signed"])] = c
    return d, idx


def stats():
    s = collections.Counter()
    hb = {"sitl": [], "linux": []}
    identical = True
    for camp, files in FILES.items():
        verdicts = []
        for f in files:
            _, idx = load(f)
            verdicts.append({k: v["verdict"] for k, v in idx.items()})
            for (b, cfg, st, l, sg), c in idx.items():
                s["total"] += 1
                s["agree"] += bool(c["agree"])
                s["inconclusive"] += c["verdict"] == "inconclusive"
                other = idx[("pr34780" if b == "master" else "master", cfg, st, l, sg)]
                if other["predicted"] != c["predicted"]:
                    s["discriminating"] += 1
                elif st == "unkeyed":
                    s["unkeyed"] += 1
                if c["verdict"] == "rejected":
                    s["rejected"] += 1
                    ev = c["evidence_for_negative"]
                    s["ctrl_answered"] += bool(ev["positive_control"]["answered"])
                    hb[camp].append(ev["heartbeats_during_window"])
        identical &= verdicts[0] == verdicts[1]
    return s, hb, identical


def figure():
    figstyle.apply()
    rows = []
    for camp in ("sitl", "linux"):
        d, idx = load(FILES[camp][0])
        cfgs = sorted({r["config"] for r in d["runs"]}, key=lambda c: list(CFG_SHORT).index(c))
        for cfg in cfgs:
            for b in ("master", "pr34780"):
                rows.append((camp, cfg, b, idx))
    fig, ax = plt.subplots(figsize=(figstyle.COL2 * 0.78, 0.26 * len(rows) + 0.9))
    for i, (camp, cfg, b, idx) in enumerate(rows):
        y = len(rows) - 1 - i
        for j, key in enumerate(CASES):
            c = idx[(b, cfg) + key]
            other = idx[("pr34780" if b == "master" else "master", cfg) + key]
            acc = c["verdict"] == "accepted"
            fc = "#d9d9d9" if acc else "#222222"
            ax.add_patch(Rectangle((j, y), 0.94, 0.86, facecolor=fc, edgecolor="none"))
            txt = "acc" if acc else "rej"
            ax.text(j + 0.47, y + 0.43, txt, ha="center", va="center", fontsize=6,
                    color="#000000" if acc else "#ffffff")
            if other["predicted"] != c["predicted"]:
                ax.add_patch(Rectangle((j - 0.03, y - 0.04), 1.0, 0.94, fill=False,
                                       edgecolor="#E69F00", linewidth=1.6))
        lab = f"{CFG_SHORT[cfg]}  {'master' if b == 'master' else 'PR'}"
        ax.text(-0.15, y + 0.43, lab, ha="right", va="center", fontsize=7)
    ax.axhline(len(rows) - 8 - 0.07, color="#777777", linewidth=0.6)
    ax.set_xlim(-1.6, len(CASES))
    ax.set_ylim(-0.2, len(rows) + 0.1)
    ax.set_xticks([j + 0.47 for j in range(len(CASES))])
    ax.set_xticklabels(CASE_LABELS, fontsize=6)
    ax.xaxis.tick_top()
    ax.set_yticks([])
    ax.grid(False)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.tick_params(length=0)
    fig.savefig(OUT / "fig_matrix.pdf")


def main():
    s, hb, identical = stats()
    macros = {
        "NObs": s["total"], "NAgree": s["agree"], "NInconc": s["inconclusive"],
        "NDisc": s["discriminating"], "NUnkeyed": s["unkeyed"], "NRej": s["rejected"],
        "NCtrl": s["ctrl_answered"],
        "HbSitlMin": min(hb["sitl"]), "HbSitlMax": max(hb["sitl"]),
        "HbLinMin": min(hb["linux"]), "HbLinMax": max(hb["linux"]),
    }
    lines = [f"\\newcommand{{\\{k}}}{{{v}}}" for k, v in macros.items()]
    lines.append(f"% runs identical within each campaign: {identical}")
    (OUT / "stats.tex").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    figure()


if __name__ == "__main__":
    main()

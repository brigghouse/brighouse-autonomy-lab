# PR #34780 re-tested on current master (`7250f9d`, 25 Nov 2026)

The four PR commits (`566ed41`, `641ffcc`, `3290e3b`, `3527020`) cherry-pick onto
ArduPilot `master` at `7250f9d` without conflicts. Builds: SITL and generic Linux board,
Copter, gcc, x86-64. Scripts unchanged: `scripts/pr34780.py`, `scripts/linux_hal_ch0.py`.

| Campaign | File | Cases | Agree | Inconclusive |
|---|---|---|---|---|
| SITL A/B/E/F | `pr34780.json` | 48 | 48 | 0 |
| Linux HAL L1/L2 | `linux-hal-ch0-7250f9d.json` | 24 | 24 | 0 |

Keyed unsigned read on channel 0: master answered in every configuration; with the PR,
answered in A and B (SERIAL0, the SITL USB stand-in) and rejected in E, F, L1, L2 —
the same pattern as on `9d7be65` (`results/pr34780`, `results/linux-hal-ch0`). One run
each; the earlier commit had two identical runs.

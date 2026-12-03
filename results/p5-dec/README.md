# Does the result still hold on current master? (December re-test)

ArduPilot Copter SITL, recorded 2026-12-03. Scripts: `scripts/pr34780.py` and
`scripts/p5_state_oracle.py`.
Data: `pr34780.json` (read campaign) and `state-oracle-sitl.json` (state oracle).

The campaigns behind paper 5 were run against `master` as it stood in November. Pull
request #34780 has not moved since 15 October 2026 and is still unreviewed, so the
question a reader will ask is whether the behaviour it fixes is still there. This
re-test answers that against the `master` of the day.

## What was built

| Build | Source |
|---|---|
| `master` | ArduPilot `master` at `da4c631` (2026-12-03) |
| `pr34780` | the same commit with the four commits of PR #34780 (head `3527020`) applied on top; local commit `cbb572e` |

Both built with `./waf configure --board sitl && ./waf copter`. The four commits apply
to `da4c631` without conflict.

## Read campaign (`pr34780.json`)

Keyed vehicle, unsigned `PARAM_REQUEST_READ` per channel, four configurations, both
builds. **48/48 cases agreed with the predicted policy, 0 inconclusive**, the same
pattern as the November campaign:

| Configuration | `master` ch0 | PR ch0 |
|---|---|---|
| A: SERIAL0 = TCP (the 5760 workflow) | answered | answered |
| B: SERIAL0 = UDP | answered | answered |
| E: `SERIAL0_PROTOCOL=-1`, ch0 = SERIAL1 TCP | answered | rejected |
| F: `SERIAL0_PROTOCOL=-1`, ch0 = SERIAL1 UDP | answered | rejected |

Channel 1 rejected unsigned reads on both builds. Signed reads were answered on every
channel. A and B are unchanged by design: in SITL the PR reports SERIAL0 as the USB
port.

## State oracle (`state-oracle-sitl.json`)

Observes whether the vehicle's *state* changed, read back over a signed link, rather
than whether a reply arrived.

| | `master` A | `master` E | PR A | PR E |
|---|---|---|---|---|
| Unsigned `PARAM_SET` on ch0 applied | yes | yes | yes | **no** |
| Key in force after unsigned `SETUP_SIGNING` on ch0 | `K_x` | `K_x` | `K_x` | **`K_o`** |

`K_o` is the operator's key, `K_x` the one a peer without the key sends. So on current
`master` the key replacement of the paper's Section VII still works, and the pull
request still prevents it in the configuration where channel 0 is not the USB stand-in.

## What this does not cover

Real hardware (ChibiOS hwdef path), Bebop and Disco images, and anything beyond
`PARAM_REQUEST_READ`, `PARAM_SET` and `SETUP_SIGNING`. The Linux HAL case was run in
November against an earlier master and is in `results/linux-hal-ch0` and
`results/p5-rebase`.

## Safety

Local simulators on 127.0.0.1 only, started and stopped by the scripts. The parameter
written is `PILOT_SPD_UP`, changed within its documented range on a disarmed vehicle on
the ground. Nothing was commanded to move; no aircraft, radio or third-party system was
involved.

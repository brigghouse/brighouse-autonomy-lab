# State oracle: writes, key replacement and first-use (paper 5)

Script: `scripts/p5_state_oracle.py`. Builds: ArduPilot `master` `7250f9d` with and
without the four commits of PR #34780; SITL (configs A, E) and generic Linux board (L1).
Two runs per platform (`sitl.json`, `sitl-run2.json`, `linux-run1.json`,
`linux-run2.json`); every recorded outcome is identical between runs.

Unlike the read probe, the oracle here is **state**: whether a parameter value or the
key in force changed, read back afterwards with a *signed* request on channel 1. A
refusal therefore never rests on silence. Parameter: `PILOT_SPD_UP` (m/s, range 0.5–5),
disarmed vehicle on the ground.

| | A (SITL, ch0 = SERIAL0) | E (SITL, ch0 = SERIAL1) | L1 (Linux, ch0 = SERIAL0 UDP) |
|---|---|---|---|
| W: unsigned PARAM_SET on ch0 applied | master yes · PR yes | master **yes** · PR **no** | master **yes** · PR **no** |
| W: unsigned PARAM_SET on ch1 applied | no · no | no · no | no · no |
| W: signed PARAM_SET on ch0 (control) | yes · yes | yes · yes | yes · yes |
| K: unsigned SETUP_SIGNING on ch0 replaces operator key | yes · yes | **yes** · **no** | **yes** · **no** |
| K: unsigned SETUP_SIGNING on ch1 replaces it | no · no | no · no | no · no |
| R: first contact installs a key on an unkeyed vehicle | yes · yes | yes · yes | yes · yes |
| R: afterwards a keyless peer can re-key via ch0 | yes · yes | **yes** · **no** | **yes** · **no** |

Reading: on master, a keyless peer on a channel-0 network link can write parameters and
**replace the signing key**, after which the legitimate operator's signed traffic is no
longer accepted on any channel. The same capability is what lets a legitimate user who
lost the key recover. The PR removes both on non-USB ports; it does not change first
contact. Note that `handle_setup_signing()` does not check whether the request itself
was signed; acceptance is decided only at parse time.

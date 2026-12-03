# State oracle: writes, key replacement, first-use and disable (paper 5)

Script: `scripts/p5_state_oracle.py`. Builds: ArduPilot `master` with and without the
commits of PR #34780; SITL (configs A, E) and generic Linux board (L1). Every recorded
outcome is identical between the two runs of each campaign.

Unlike the read probe, the oracle here is **state**: whether a parameter value, the key
in force, or *whether signing is required at all* changed, read back afterwards on
channel 1. A refusal therefore never rests on silence. Parameter: `PILOT_SPD_UP` (m/s,
range 0.5–5), disarmed vehicle on the ground.

## Write / key-replacement / first-use (W, K, R)

Runs: `sitl.json`, `sitl-run2.json`, `linux-run1.json`, `linux-run2.json`.
Builds: master `7250f9d` / PR `bb93b1b`.

| | A (SITL, ch0 = SERIAL0) | E (SITL, ch0 = SERIAL1) | L1 (Linux, ch0 = SERIAL0 UDP) |
|---|---|---|---|
| W: unsigned PARAM_SET on ch0 applied | master yes · PR yes | master **yes** · PR **no** | master **yes** · PR **no** |
| W: unsigned PARAM_SET on ch1 applied | no · no | no · no | no · no |
| W: signed PARAM_SET on ch0 (control) | yes · yes | yes · yes | yes · yes |
| K: unsigned SETUP_SIGNING on ch0 replaces operator key | yes · yes | **yes** · **no** | **yes** · **no** |
| K: unsigned SETUP_SIGNING on ch1 replaces it | no · no | no · no | no · no |
| R: first contact installs a key on an unkeyed vehicle | yes · yes | yes · yes | yes · yes |
| R: afterwards a keyless peer can re-key via ch0 | yes · yes | **yes** · **no** | **yes** · **no** |

## Disable by blank key (D)

Runs: `disable-sitl.json`, `disable-sitl-run2.json`, `disable-linux.json`,
`disable-linux-run2.json`. Builds: master `da4c631` / PR `cbb572e` (a later point on the
same PR branch; the built PR tree's `accept_unsigned_callback` checks `port_is_usb()`, the
built master's does not, and the built master's `GCS_Signing.cpp` is byte-identical to the
current `master` source). SITL (configs A, E) and the Linux HAL (L1, ch0 = SERIAL0 over
UDP). Two runs per platform; every cell is identical between them.

The K experiment replaces a key with a known second key and asks which key answers. This
one asks the inverted question: can a keyless peer turn signing **off** on every link?
ArduPilot's `handle_setup_signing()` loops over every channel calling `load_signing_key()`,
which disables signing when the SETUP_SIGNING carries an all-zero key **and** a zero
timestamp — the same message a ground station uses to remove signing. The oracle is an
**unsigned** read on ch1: before the attack it is refused (signing enforced); if it is
answered afterwards, signing has been removed on every link by a peer that never held the
key. The operator's own signed traffic still works, so nothing on the legitimate link
signals the change.

| | A (SITL, ch0 = SERIAL0) | E (SITL, ch0 = SERIAL1) | L1 (Linux, ch0 = SERIAL0 UDP) |
|---|---|---|---|
| baseline: signing enforced before the attack | master yes · PR yes | master yes · PR yes | master yes · PR yes |
| unsigned SETUP_SIGNING(blank key, ts=0) on ch1 disables signing | no · no | no · no | no · no |
| unsigned SETUP_SIGNING(blank key, ts=0) on ch0 disables signing | **yes** · **yes** | **yes** · **no** | **yes** · **no** |

Reading: on master, a keyless peer on a channel-0 network link (config E) can not only
write parameters and replace the key, but **switch signing off on every link** with an
unsigned blank-key SETUP_SIGNING. Nothing on the operator's own link changes — a signed
read still succeeds — so the removal is silent: the aircraft now answers an unsigned
command from anyone, while the operator keeps flying a link it believes is authenticated.
This is the "signed yet unprotected" posture of paper 1, here induced at will by a third
party that never held the key. The attack on ch1 (a non-exempt link) has no effect on any
build; the attack via SERIAL0-as-USB (config A) disables on both builds, which is the
recovery path the fix deliberately leaves on USB. On a non-USB channel 0 (config E) the PR
removes it, exactly as it removes key replacement. `handle_setup_signing()` still checks
only `get_soft_armed()`, not whether the request was signed; the fix works by dropping the
unsigned frame earlier, at `accept_unsigned_callback()`.

The author of PR #34780 confirmed this mechanism from the source on 3 December 2026 and
noted they had not run the blank-key variant; this campaign runs it.

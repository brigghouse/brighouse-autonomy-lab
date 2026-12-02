# Paper 5 / mavaudit: read-only attack surface of the channel-0 exemption

The main campaign (`results/pr34780`) measured one request type, PARAM_REQUEST_READ.
This campaign measures the *breadth* of the exposure: when an unsigned peer reaches the
exempt channel 0, which read/enumerate services answer it? Only read-only / enumerate
requests are sent; nothing arms, changes mode, moves, writes, or changes the key.

Setup: configuration E (SERIAL0 off, channel 0 = SERIAL1 TCP), vehicle keyed; ArduPilot
`master` 7250f9d with and without the four PR #34780 commits; two runs. Each negative
carries E1 (a HEARTBEAT in the window) and E2 (a correctly signed request answered on the
same link); a silence is recorded as `rejected` only when both pass, `inconclusive`
otherwise.

## Result (channel 0)

| Message class | request | master (ch0) | PR (ch0) |
|---|---|---|---|
| PARAM_READ | PARAM_REQUEST_READ | accepted | rejected |
| PARAM_LIST | PARAM_REQUEST_LIST | accepted | rejected |
| VERSION | REQUEST_MESSAGE(AUTOPILOT_VERSION) | accepted | rejected |
| MISSION_COUNT | MISSION_REQUEST_LIST | accepted | rejected |
| LOG_LIST | LOG_REQUEST_LIST | accepted | rejected* |
| FTP_LIST | FTP ListDirectory("/") | accepted | rejected* |

On channel 1 (never exempt) every class is rejected on both builds.

\* For LOG_LIST and FTP_LIST on the patched build some runs are `inconclusive`, not
`rejected`: the slower log/FTP services did not answer the signed control inside the
5 s window, so the case cannot be scored, and is not counted as acceptance. No run on
the patched build answered an unsigned request on either channel.

## Reading

On `master`, the channel-0 exemption exposes the full read/enumerate surface over an
unsigned link, not only parameter reads: firmware and capabilities, the mission, the
log index, and a directory listing of the vehicle's filesystem over MAVLink FTP. The
PR removes all of it on non-USB channel 0. This is the breadth result mavaudit reports
to an operator.

Reproduce:

    python scripts/p5_surface.py --master ~/ap-master --pr ~/ap-pr --runs 2

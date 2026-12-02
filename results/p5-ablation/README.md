# Paper 5: fault-injection ablation of the refusal evidence standard

`ablation.json` records one observation per scenario and the verdicts of three rules applied to it:

- **timeout:** no reply within 5 s means "rejected".
- **E1:** no reply, and a HEARTBEAT from the vehicle in the same window.
- **E1+E2:** as E1, and a correctly signed read on the same link answered straight after.

Setup:
- configuration E (SERIAL0 off, channel 0 = SERIAL1 TCP), vehicle keyed;
- ArduPilot `master` 7250f9d, with and without the four PR #34780 commits (`bb93b1b`);
- two runs.

| Scenario | Truth | timeout | E1 | E1+E2 |
|---|---|---|---|---|
| unsigned read, master | accepted | accepted | accepted | accepted |
| unsigned read, PR | refusal | rejected | rejected | rejected |
| F1: SITL paused (SIGSTOP) for the window, master | not a refusal | **rejected** | inconclusive | inconclusive |
| F2: read sent to a non-existent system id, control likewise, master | not a refusal | **rejected** | **rejected** | inconclusive |

Both runs gave identical results.

Reproduce:

    python scripts/p5_ablation.py --master ~/ap-master --pr ~/ap-pr --runs 2

Only a local SITL, started and stopped by the script, is touched.

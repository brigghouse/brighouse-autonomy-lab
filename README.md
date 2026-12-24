# Brighouse Autonomy Security Lab

[![ci](https://github.com/brigghouse/brighouse-autonomy-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/brigghouse/brighouse-autonomy-lab/actions/workflows/ci.yml)
![license](https://img.shields.io/badge/license-Apache--2.0-blue)

Defensive security research on **MAVLink drones and autonomous systems**, with a focus on what the **EU Cyber Resilience Act (CRA)** now requires from manufacturers. By [Ian Brighouse](https://www.linkedin.com/in/ian-brighouse-349548338) / BrighouseSec, independent security research.

This repository contains:

- **mavaudit**, a key-less MAVLink security auditor with CRA-mapped findings;
- an **offline SOC export bridge** that converts saved mavaudit findings into provenance-linked JSONL and analyst case notes;
- a **reproducible SITL lab**: ArduPilot and PX4 built from source, headless, with no hardware or RF;
- **measured results** on ArduPilot Copter 4.7.2, PX4 v1.17.0 and PX4 v1.18.0-rc1;
- a **paper draft** and a referenced **literature review**.

## Key findings (re-measured 2026-11-04, simulation)

| | ArduPilot 4.7.2 | PX4 v1.17.0 (stable) | PX4 v1.18.0-rc1 |
|---|---|---|---|
| Signing on by default | no | no | no |
| Unauthenticated parameter read answered (default) | yes | yes | yes |
| MAVLink FTP advertised to unauthenticated peer (default) | yes | yes | yes |
| Signing can be enabled | yes | **no: not in the release** | yes |
| After provisioning: unsigned input rejected | SERIAL1 yes; **SERIAL0 / channel 0 no, by design** | n/a | yes, on both links |
| Unsigned re-key after first key rejected | **not measured** | n/a | yes |
| Read-only FTP directory listing answered (default) | yes | yes | yes |
| `mavlink_shell` present in the build (static check) | no | yes | yes |
| Unauthenticated second control plane (uXRCE-DDS) | **not established** | **yes** | **yes** |

Three of those rows need a word of care, and one of them is a claim we withdrew.

The FTP row says *answered*, not merely advertised: we asked for a directory listing and got
one. It no longer carries a byte count. The size we used to print was the size field of a
listing of whatever directory the simulator happened to start in — re-running the same probe
from elsewhere changes it — so it was never a property of the release.

**The second-plane row used to read "none in this build" for ArduPilot. That was wrong, and
it was our error.** Our probe captured no datagrams on the port ArduPilot would use, and we
read that silence as the stack offering no second plane. Zero datagrams cannot distinguish
that from a probe that listened in the wrong place or started too late. The probe now marks
such a capture inconclusive, the criterion earns nothing, and any score that depends on it is
reported as a lower bound. Correcting it removed eight points and the ordering it had
produced: ArduPilot signed on SERIAL1 no longer sits above PX4 v1.18 signed — they tie.

For PX4 the row is firmer, and narrower than we first wrote. Unauthenticated agent discovery
was *observed*. But `uxrce_dds_client` is compiled into 73 of the 286 board configurations in
the v1.18.0-rc1 tree and started unconditionally only by the stock **POSIX** startup script
(`ROMFS/px4fmu_common/init.d-posix/rcS:326`); the stock NuttX script never starts it. So the
second plane is a property of POSIX targets — SITL and Linux companion computers — and a
NuttX flight board may carry the module with nothing listening.

Every refusal recorded in this repository is an *observed* refusal, not a timeout. Each one
carries a liveness check and, where it can run, a correctly signed read on the same link in
the same window. An earlier version recorded a five-second silence as a rejection; that was
the method we fixed, and the findings survived it.

Details and raw data: [results/](results/README.md). Per-campaign write-ups, each with its
own limits section:

| | What it measures |
|---|---|
| [`results/ch0-configs/`](results/ch0-configs/README.md) | Whether ArduPilot's unsigned-accept exemption follows the channel index or the transport (it follows the index) |
| [`results/pr34780/`](results/pr34780/README.md) | Whether the proposed upstream fix (PR #34780) closes the exemption, master vs. PR in SITL (it does where SITL can test it; the Linux path is not covered) |
| [`results/linux-hal-ch0/`](results/linux-hal-ch0/README.md) | The Linux case the issue was opened for (SERIAL0 = UDP, as on the Bebop), on a Linux HAL build: master accepts unsigned on SERIAL0, the PR rejects it |
| [`results/dds/`](results/dds/README.md) | The second control plane, whether a MAVLink key reaches it (it does not), and why the ArduPilot capture is inconclusive rather than clean |
| [`results/surface/`](results/surface/README.md) | What each release answers to a peer that has presented no credential |
| [`results/allowlists/`](results/allowlists/README.md) | The exceptions to signing, extracted from source with file and line |
| [`results/scores/`](results/scores/README.md) | The secure-by-default score per configuration, criteria v2 |

## Research papers

Five reproducible IEEE-format papers build on this data and model (see [papers/](papers/README.md)):

1. **Signed but Unprotected** — measurement + a formal acceptance model + a CRA conformance crosswalk. The model, derived from reading `GCS_Signing.cpp`, reproduces the ArduPilot ch0 "signed yet unprotected" behaviour that the SITL measurement then confirms. (That behaviour is tracked upstream as [ArduPilot#34489](https://github.com/ArduPilot/ardupilot/issues/34489) with fix PR [#34780](https://github.com/ArduPilot/ardupilot/pull/34780), unmerged as of Nov 2026; our contribution is the independent measurement, the formal model and the CRA mapping, not the discovery. `results/ch0-configs/` adds the discriminating runs: the exemption follows the channel *index*, not the transport — SERIAL0 over UDP still accepts unsigned commands, SERIAL1 over the same UDP does not; 23/23 observations match the model. `results/pr34780/` tests the proposed fix against master: where channel 0 is not SERIAL0, master answers unsigned reads on it and the PR rejects them, while the documented SITL workflow is unchanged; 48/48 cases in each of two identical runs. `results/linux-hal-ch0/` runs the Linux HAL itself, the case the issue was opened for: master accepts unsigned commands on a UDP SERIAL0, the PR rejects them; 24/24 per run.)
2. **A Decade of Defaults** — a decade of version-control history, plus a *measured* posture matrix covering only the two releases that both build and run on a current toolchain. Signing was added to ArduPilot in 2016 and to PX4 in 2026 and never shipped on by default: the decade-long part of that is archaeology from version control, the measured part is n=2, and the paper says which is which.
3. **Acceptance Semantics for MAVLink 2 Signing** — bounded symbolic analysis + model-based conformance testing; a liveness-constrained *greedy* search finds a two-edit repair for ArduPilot where PX4 1.18 takes one. Greedy is not proven minimal and the recorded alternatives include a single-edit path, so this is what the search found, not what is necessary.
4. **Scoring Secure by Default** — a reproducible, CRA-grounded 0–100 metric that prices the ch0 pitfall numerically (50 vs 74) and states the bound plainly: a link configured as well as MAVLink 2 signing alone allows scores **82, grade B**, never higher. The last 18 points need out-of-band key provisioning (12) and link encryption (6), neither of which the protocol provides.

5. **Proving a Refusal** — states the evidence a claim of *refusal* should carry (liveness in the same window, a signed positive control on the same link, a measured wire version, an a priori model prediction, repetition), shows by fault injection that it catches two silences a timeout rule would score as refusals, and uses it to validate PR [#34780](https://github.com/ArduPilot/ardupilot/pull/34780) before merge, in SITL and on the Linux HAL. 336 observations, none inconclusive. A state oracle then reads back over a signed link whether a parameter or the key in force actually changed, which shows what the channel-0 exemption means on current master: a keyless peer on a channel-0 network link can replace the signing key, after which the operator's own signed traffic is refused until someone re-keys over channel 0 again. A census of all 469 board definitions bounds who is exposed. Reported to the project on the pull request; open and unmerged as of 3 December 2026.

All five are archived on Zenodo with registered DOIs, and mirrored as preprints on
ResearchGate (CC BY 4.0, not peer reviewed):
[10.5281/zenodo.24791143](https://doi.org/10.5281/zenodo.24791143) ·
[10.5281/zenodo.24791321](https://doi.org/10.5281/zenodo.24791321) ·
[10.5281/zenodo.24791411](https://doi.org/10.5281/zenodo.24791411) ·
[10.5281/zenodo.24791468](https://doi.org/10.5281/zenodo.24791468) ·
[10.5281/zenodo.24791567](https://doi.org/10.5281/zenodo.24791567).

What we claim is narrower than it first reads. The formal model and the model-based
conformance tests are, as far as a documented search found, new for MAVLink signing (see
[research/](research/)); the CRA crosswalk form is not ours and Paper 1 says so; and the
"decade" in Paper 2 is version-control history, with measured behaviour for two releases.

## mavaudit

```bash
pip install -e ".[dev]"
mavaudit scan --target tcp:127.0.0.1:5760 --duration 15 --active-probe --out reports/my-drone
mavaudit scan --target udpin:127.0.0.1:14550 --fail-on high      # CI gate, exit code 3
mavaudit verify --target tcp:127.0.0.1:5760 --key-hex <64-hex>   # prove this link refuses unsigned
```

- **Passive by default.** It classifies every frame as MAVLink 1, unsigned MAVLink 2 or signed MAVLink 2, and never needs the key.
- **`--active-probe`** sends two read-only, unsigned requests (a parameter read and an `AUTOPILOT_VERSION` request). This catches links that sign everything they send but still accept unsigned input.
- **`verify`** proves, with the vehicle's own signing key, whether a link actually *enforces* signing: it sends an unsigned read and a signed read on one connection and reports **enforced** only when the unsigned one is refused while the vehicle is live and the signed one is answered, **exposed** when the unsigned one is answered, and **inconclusive** otherwise (never a silent pass). Read-only: it never writes a parameter or sends `SETUP_SIGNING`. Exit code 3 when a link is exposed.
- **A worked example of the report** this produces is in [docs/example-free-check.md](docs/example-free-check.md), including the score breakdown, the protocol ceiling, and an explicit list of what was not tested.
- **Findings MAV-001 to MAV-007** come with CRA Annex I references and related advisories (CVE-2026-1579, CVE-2026-32709, CVE-2020-10283). See [docs/findings.md](docs/findings.md).
- **Scope guard:** loopback and private targets only. Before the active probe it also checks the address the traffic actually came from. An active probe over a serial port, which could go out over a telemetry radio, requires `--authorized --scope-ref <id>`.
- Markdown and JSON reports.

## SOC export bridge

The [offline bridge](integrations/soc/README.md) packages an existing JSON report for SOC review. It emits one normalized posture event per finding, a manifest with the source report SHA-256, and a Markdown case note. The default output redacts the transport target. It never connects to a vehicle or SIEM, and a posture finding is not automatically an incident.

The committed [ArduPilot SITL example](integrations/soc/examples/ardupilot-4.7.2-E1/case.md) is derived from `results/ardupilot-4.7.2/E1-default-serial0.json`; it is explicitly lab-observed, not production telemetry.

## Reproduce the lab

```bash
bash scripts/setup_sitl.sh ~/sitl            # ~25 min on 2 vCPU: ArduPilot + PX4 (SIH, no Gazebo)
source ~/sitl/venv/bin/activate && pip install -e .
python scripts/run_ardupilot.py --ardupilot ~/sitl/ardupilot --out results/ardupilot-4.7.2
python scripts/run_px4.py --px4 ~/sitl/px4 --out results/px4-1.18.0-rc1
# PX4 1.17.0: PX4_REF=v1.17.0 bash scripts/setup_sitl.sh ~/sitl-117, then run_px4.py --px4 ~/sitl-117/px4
python scripts/make_results_table.py
```

Full guide: [docs/setup.md](docs/setup.md) (Spanish: [docs/setup.es.md](docs/setup.es.md)).

## Repository map

| Path | What |
|---|---|
| [`mavaudit/`](mavaudit/) | The auditor; `mavaudit/sim/fake_vehicle.py` is the reference vehicle used in tests |
| [`integrations/soc/`](integrations/soc/) | Offline export from saved mavaudit JSON reports into provenance-linked SOC events |
| [`tests/`](tests/) | 85 tests: auditor (unsigned, signed, signing-exempt and MAVLink 1 vehicles, advisories, exit codes, scope guard), the formal model (incl. conformance against recorded SITL observations), the score (incl. the empty-run guard) and the Paper 5 evidence audit and policy diff |
| [`scripts/`](scripts/) | SITL build and experiment runners |
| [`results/`](results/README.md) | Recorded evidence: measured runs, plus source-derived extraction (`allowlists/`) and static build inspection, each labelled in its own README |
| [`papers/`](papers/README.md) | The five preprints (LaTeX sources, figures regenerated from `results/`) and their DOIs. `paper/paper1-draft.md` is the superseded early draft, kept for the record |
| [`research/`](research/) | [Literature review](research/literature-review.md) (20 academic references plus 17 regulatory and project sources, CVE tables) and [experiment plan](research/experiment-plan.md) |
| [`notebook/`](notebook/INDEX.md) | Lab notebook: diary, lessons learned, roadmap. Open the repo root as an Obsidian vault |
| [`docs/`](docs/) | Setup guides, the findings reference, and an example report |

## Responsible use

This is a **defensive** project. It contains no exploit code, no attack automation and no RF code. Note that on a serial telemetry radio the active probe *would* be transmitted, which is why it needs explicit authorisation there. Test only systems you own or are authorised in writing to test. Report new vulnerabilities to the affected project first; see [SECURITY.md](SECURITY.md). CRA mappings are technical interpretation, not legal advice.

## Cite

See [CITATION.cff](CITATION.cff). Code: Apache-2.0 ([LICENSE](LICENSE)). Paper, results and docs: CC BY 4.0. Changes: [CHANGELOG.md](CHANGELOG.md). Contributing: [CONTRIBUTING.md](CONTRIBUTING.md).


## DOI policy

Zenodo is the canonical DOI source for these five preprints. Cite the five registered Zenodo records linked in the Research papers section. ResearchGate pages are mirrors; their platform-assigned identifiers are not substitutes for the Zenodo publication DOIs. When records are updated, keep this list aligned with the DOI shown on each Zenodo record.

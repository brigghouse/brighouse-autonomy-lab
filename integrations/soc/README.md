# mavaudit → SOC export bridge

This bridge packages an existing, saved `mavaudit` JSON report as normalized JSONL posture observations, a provenance manifest and an analyst-facing Markdown case note.

It is offline and read-only. It does not connect to a vehicle or SIEM, send MAVLink traffic, change autopilot configuration, or take containment actions. The default export redacts the exact connection target; `--include-target` is opt-in.

## Reproduce the committed example

From the repository root, with Python 3.10+ and only the standard library:

```console
python integrations/soc/mavaudit_to_soc.py results/ardupilot-4.7.2/E1-default-serial0.json --out integrations/soc/examples/ardupilot-4.7.2-E1
```

Outputs:

- `manifest.json`: source report hash, mavaudit version, report timestamp and event count.
- `events.jsonl`: one normalized posture observation per mavaudit finding.
- `case.md`: analyst case note with evidence and handling guidance.

The checked-in example is derived from a saved SITL measurement. It is lab evidence, not a live vehicle feed or production telemetry.

## Data contract and interpretation

Each event includes a stable ID derived from the source report hash, endpoint and finding ID; the source report hash; finding severity and evidence; autopilot/firmware; and a timestamp explicitly labelled as the **report-generation time**, not the first-seen time. The adapter preserves mavaudit control references but does not invent MITRE ATT&CK mappings.

MAVLink signing or FTP posture findings describe a configuration/security condition. An analyst must verify the source, asset and operational context before treating a finding as an incident. The output is suitable for offline review or for building a separately reviewed SIEM ingestion adapter; it is not directly posted to a SIEM.

## Safety and privacy

- Input is a local report file; no network code is present.
- Exact `target` values are redacted to the transport scheme by default.
- The source JSON is hashed, not copied wholesale into the output.
- Review the report and scope reference for sensitive information before sharing generated output.

#!/usr/bin/env python3
"""Export an existing mavaudit JSON report as offline SOC events and a case note.

This adapter reads a report file only. It never opens a MAVLink connection, calls
an SIEM, or changes a vehicle. The report timestamp is retained as report time;
it is not relabelled as the original event time.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "1.0"
SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4, "informational": 4}


def utc_timestamp(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("source report must contain generated_utc")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("generated_utc must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError("generated_utc must include a UTC offset")
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def target_label(target: Any, include_target: bool) -> str:
    if not isinstance(target, str) or not target:
        return "unspecified"
    if include_target:
        return target
    scheme = target.split(":", 1)[0]
    return f"{scheme}:<redacted>" if ":" in target else "<redacted>"


def normalize(report: dict[str, Any], raw: bytes, source_name: str, include_target: bool = False) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    if report.get("tool") != "mavaudit":
        raise ValueError("input is not a mavaudit JSON report")
    findings = report.get("findings")
    endpoints = report.get("endpoints")
    if not isinstance(findings, list) or not isinstance(endpoints, list):
        raise ValueError("source report must contain findings and endpoints arrays")

    report_time = utc_timestamp(report.get("generated_utc"))
    source_hash = hashlib.sha256(raw).hexdigest()
    endpoint_by_id = {
        f"{ep.get('sysid')}/{ep.get('compid')}": ep
        for ep in endpoints
        if isinstance(ep, dict) and ep.get("sysid") is not None and ep.get("compid") is not None
    }
    events: list[dict[str, Any]] = []

    for finding in findings:
        if not isinstance(finding, dict):
            raise ValueError("each finding must be an object")
        finding_id = str(finding.get("id", "")).strip()
        endpoint_id = str(finding.get("endpoint", "")).strip()
        title = str(finding.get("title", "")).strip()
        severity = str(finding.get("severity", "info")).lower()
        if not finding_id or not endpoint_id or not title:
            raise ValueError("each finding needs id, endpoint and title")
        if endpoint_id not in endpoint_by_id:
            raise ValueError(f"finding {finding_id} references unknown endpoint {endpoint_id}")

        endpoint = endpoint_by_id[endpoint_id]
        event_key = f"{source_hash}:{finding_id}:{endpoint_id}"
        event_id = "mavaudit-" + hashlib.sha256(event_key.encode("utf-8")).hexdigest()[:20]
        events.append(
            {
                "schema_version": SCHEMA_VERSION,
                "event_id": event_id,
                "timestamp": report_time,
                "timestamp_semantics": "source_report_generated_utc_not_first_seen",
                "source": "mavaudit",
                "event_type": "autopilot_security_posture_finding",
                "severity": severity if severity in SEVERITY_ORDER else "info",
                "finding_id": finding_id,
                "title": title,
                "asset": {
                    "protocol": "MAVLink",
                    "endpoint_id": endpoint_id,
                    "autopilot": endpoint.get("autopilot"),
                    "firmware": endpoint.get("firmware"),
                },
                "observation": {
                    "detail": str(finding.get("detail", "")),
                    "frame_count": endpoint.get("frames"),
                    "mavlink1_frames": endpoint.get("v1_frames"),
                    "mavlink2_frames": endpoint.get("v2_frames"),
                    "signed_frames": endpoint.get("signed_frames"),
                    "ftp_advertised": endpoint.get("ftp_advertised"),
                },
                "recommendation": str(finding.get("recommendation", "")),
                "control_references": finding.get("cra_refs", []),
                "provenance": {
                    "source_report": Path(source_name).name,
                    "source_report_sha256": source_hash,
                    "mavaudit_version": report.get("version"),
                    "scope_ref": report.get("scope_ref"),
                    "target": target_label(report.get("target"), include_target),
                },
            }
        )

    events.sort(key=lambda row: (SEVERITY_ORDER[row["severity"]], row["finding_id"], row["asset"]["endpoint_id"]))
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "adapter": "mavaudit-to-soc",
        "source_tool": "mavaudit",
        "source_report": Path(source_name).name,
        "source_report_sha256": source_hash,
        "source_report_time_utc": report_time,
        "source_mavaudit_version": report.get("version"),
        "target": target_label(report.get("target"), include_target),
        "scope_ref": report.get("scope_ref"),
        "event_count": len(events),
        "interpretation": "Derived posture observations for analyst review; not a live alert stream, incident verdict, or production telemetry.",
    }
    return manifest, events


def render_case(manifest: dict[str, Any], events: list[dict[str, Any]]) -> str:
    lines = [
        "# MAVLink security posture — SOC case note",
        "",
        "> Derived offline from a saved mavaudit report. These posture findings are not a live alert stream and do not establish compromise or a production incident.",
        "",
        f"- Source report: `{manifest['source_report']}`",
        f"- Source SHA-256: `{manifest['source_report_sha256']}`",
        f"- Report time (UTC): {manifest['source_report_time_utc']}",
        f"- mavaudit version: {manifest['source_mavaudit_version']}",
        f"- Target: `{manifest['target']}`",
        f"- Normalized posture findings: {len(events)}",
        "",
        "## Findings",
        "",
    ]
    if not events:
        lines.append("The source report contains no findings.")
    for event in events:
        asset = event["asset"]
        observation = event["observation"]
        lines.extend(
            [
                f"### [{event['severity'].upper()}] {event['finding_id']} — {event['title']}",
                "",
                f"Asset: {asset['autopilot'] or 'unknown autopilot'} {asset['firmware'] or ''} (MAVLink endpoint {asset['endpoint_id']}).",
                f"{observation['detail']}",
                f"Evidence: {observation['signed_frames']} signed of {observation['frame_count']} observed frames; MAVLink 1 frames {observation['mavlink1_frames']}; FTP advertised: {observation['ftp_advertised']}.",
                f"Recommendation: {event['recommendation']}",
                f"Event ID: `{event['event_id']}`",
                "",
            ]
        )
    lines.extend(
        [
            "## Analyst handling",
            "",
            "1. Verify the source report and its SHA-256 before using the export.",
            "2. Confirm asset identity, firmware and observation scope with the operator.",
            "3. Treat this as a configuration/posture finding; assess operational context before opening or severity-ranking an incident.",
            "4. Track remediation and repeat a separately authorized measurement after a change.",
            "",
            "This adapter reads files only. It does not connect to a vehicle or SIEM, send MAVLink traffic, change configuration, or perform containment.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="saved mavaudit JSON report")
    parser.add_argument("--out", type=Path, required=True, help="output directory for manifest.json, events.jsonl and case.md")
    parser.add_argument("--include-target", action="store_true", help="include the exact mavaudit connection target; redacted by default")
    args = parser.parse_args(argv)

    try:
        raw = args.report.read_bytes()
        report = json.loads(raw.decode("utf-8"))
        if not isinstance(report, dict):
            raise ValueError("source report JSON root must be an object")
        manifest, events = normalize(report, raw, args.report.name, args.include_target)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (args.out / "events.jsonl").write_text("".join(json.dumps(event, sort_keys=True, ensure_ascii=False) + "\n" for event in events), encoding="utf-8")
    (args.out / "case.md").write_text(render_case(manifest, events), encoding="utf-8")
    print(f"Wrote {len(events)} offline posture events to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

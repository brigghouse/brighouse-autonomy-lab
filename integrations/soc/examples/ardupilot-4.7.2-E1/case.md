# MAVLink security posture — SOC case note

> Derived offline from a saved mavaudit report. These posture findings are not a live alert stream and do not establish compromise or a production incident.

- Source report: `E1-default-serial0.json`
- Source SHA-256: `5e1bf62c24dc5abe8b209c5c28ab06edfece5cdb7c1b11b342aaab6cde0b5924`
- Report time (UTC): 2026-11-02T16:29:49Z
- mavaudit version: 0.2.0
- Target: `tcp:<redacted>`
- Normalized posture findings: 5

## Findings

### [HIGH] MAV-002 — No signed MAVLink frames

Asset: ardupilot 4.7.2 (type 255) (MAVLink endpoint 1/1).
0/36 frames carry a MAVLink 2 signature. Commands and telemetry on this link have no cryptographic integrity or origin authentication.
Evidence: 0 signed of 36 observed frames; MAVLink 1 frames 0; FTP advertised: True.
Recommendation: Enable MAVLink 2 message signing with a per-vehicle key and a key-provisioning process.
Event ID: `mavaudit-87f03ed6bac1b2f48961`

### [HIGH] MAV-005 — Vehicle answers unsigned requests

Asset: ardupilot 4.7.2 (type 255) (MAVLink endpoint 1/1).
An unsigned PARAM_REQUEST_READ (index:0) was answered by system 1 with PARAM_VALUE. Unsigned peers are served by the parameter protocol, so they can at least read configuration.
Evidence: 0 signed of 36 observed frames; MAVLink 1 frames 0; FTP advertised: True.
Recommendation: Enable signing on the vehicle so unsigned messages are rejected.
Event ID: `mavaudit-e17e6c4c62ea6061dbd9`

### [HIGH] MAV-006 — MAVLink FTP advertised on an unsigned link

Asset: ardupilot 4.7.2 (type 255) (MAVLink endpoint 1/1).
The vehicle advertises MAV_PROTOCOL_CAPABILITY_FTP and this link accepts unauthenticated peers, so the file-transfer service is reachable without the signing key.
Evidence: 0 signed of 36 observed frames; MAVLink 1 frames 0; FTP advertised: True.
Recommendation: Enable signing; disable or restrict MAVLink FTP in production builds where not needed.
Event ID: `mavaudit-fdfeca7c312a51db907d`

### [INFO] MAV-004 — No link-layer confidentiality

Asset: ardupilot 4.7.2 (type 255) (MAVLink endpoint 1/1).
MAVLink signing provides integrity only; payloads (position, mission, parameters) are sent in clear unless the radio link is encrypted.
Evidence: 0 signed of 36 observed frames; MAVLink 1 frames 0; FTP advertised: True.
Recommendation: Use an encrypted datalink (e.g. AES-capable radio) or a VPN/tunnel for IP links; assess per threat model.
Event ID: `mavaudit-ac875a1cba75cfdb55db`

### [INFO] MAV-007 — Firmware version identified

Asset: ardupilot 4.7.2 (type 255) (MAVLink endpoint 1/1).
ardupilot firmware 4.7.2 (type 255). Track it against vendor advisories and the SBOM.
Evidence: 0 signed of 36 observed frames; MAVLink 1 frames 0; FTP advertised: True.
Recommendation: Keep firmware on a supported release and monitor advisories (NVD, vendor GHSA).
Event ID: `mavaudit-3e0acad043956445b4e4`

## Analyst handling

1. Verify the source report and its SHA-256 before using the export.
2. Confirm asset identity, firmware and observation scope with the operator.
3. Treat this as a configuration/posture finding; assess operational context before opening or severity-ranking an incident.
4. Track remediation and repeat a separately authorized measurement after a change.

This adapter reads files only. It does not connect to a vehicle or SIEM, send MAVLink traffic, change configuration, or perform containment.

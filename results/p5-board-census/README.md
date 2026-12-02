# Board census: where is MAVLink channel 0 on real boards? (paper 5)

No hardware needed: every ArduPilot ChibiOS board is defined by a public `hwdef.dat`,
and ArduPilot's own generator (`chibios_hwdef.py`) turns it into the `hwdef.h` compiled
into that board's firmware. `scripts/p5_board_census.py` runs that generator for every
board definition at `master` `7250f9d` (+ PR #34780, which does not touch the generator)
and records SERIAL_ORDER, the default protocol of each port and therefore which port is
MAVLink channel 0 at defaults, and whether it is a USB (OTG) port — exactly the flag the
PR's `is_usb()` returns (`sdef.is_usb`, the third field of each generated
`HAL_<dev>_CONFIG`, `true` only for OTG entries).

`census.json` (per board) · `summary.json` (counts)

| | Count |
|---|---|
| Board definitions | 469 |
| AP_Periph (CAN peripherals, not vehicles) | 110 |
| No SERIAL_ORDER | 1 |
| IO co-processor definitions, no MAVLink port | 7 |
| **Flight-controller definitions** | **352** |
| channel 0 = USB at defaults (exempt on master and with the PR) | 347 |
| channel 0 = a UART at defaults (exempt on master, not with the PR) | 5 |

The five: `CubeRedSecondary` (UART8, "UART for debug"), `H757I_EVAL` (USART1, evaluation
board), `Here4FC` (USART1, no label in the definition), `skyviper-f412-rev1` (USART2, "USART2 is for debug"),
`skyviper-journey` (USART1, "USART1 is for debug console"). None of them has a USB port
in SERIAL_ORDER, so with the PR they have no exempt port at all.

If a user sets `SERIAL0_PROTOCOL` to anything other than MAVLink on one of the 347
USB boards, channel 0 moves to the next MAVLink port: a UART on 298 boards, the second
USB (OTG2) on 5, nothing on 44. On master that UART becomes exempt (configuration E of
`results/pr34780`); with the PR it does not.

Build check: `skyviper-journey` (UART at SERIAL0) compiled with the PR applied
(`./waf configure --board skyviper-journey && ./waf copter`, arm-none-eabi-gcc 13.2.1);
its generated SERIAL0 config marks the port non-USB (`skyviper-journey-pr-build-serial0.txt`).

Linux boards: the Linux HAL has 27 board subtypes and does not implement `is_usb()`, so
with the PR none of them has an exempt port. Every start-up line in the public
ArduPilot wiki (`ArduPilot/ardupilot_wiki` at `ab8cc33`, 25 Nov 2026) that sets SERIAL0
puts a network or wireless link there: Bebop and Bebop 2 (UDP broadcast, 3 pages),
Qualcomm Snapdragon Flight (UDP broadcast), BeagleBone Blue (UDP; an alternative
example uses a Bluetooth serial bridge), PocketBeagle 2 (UDP), and the generic Linux
init-script page (a commented TCP example).

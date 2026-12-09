# Persistence: the blank-key disable survives a reboot

Script: `scripts/p5_persistence.py`. Builds: master `da4c631` / PR `cbb572e` (the built
master's `GCS_Signing.cpp` is byte-identical to the current `master` source). SITL,
configuration E (channel 0 = SERIAL1). Two runs; every cell is identical between them.

`handle_setup_signing()` writes the key to persistent storage
(`signing_key_save -> _signing_storage.write_block`), and `load_signing_key()` reads it
back during init (`GCS_Common.cpp` calls it at boot). So a blank key saved by the disable
campaign should survive a power cycle. This measures whether it does, which is what
decides the severity of the silent disable: can an operator recover by rebooting, or must
they actively re-provision?

Each sub-case runs on a vehicle whose storage is kept across one restart: the first boot
wipes it (`-w`), the second reloads the `eeprom.bin` left behind.

- CONTROL: install K_o, stop, restart. Signing should still be **enforced** after reboot,
  which shows that a restart preserves the stored state rather than clearing or disabling it.
- ATTACK: install K_o, blank-key disable on channel 0, stop, restart. Is signing still off?

| after reboot (config E) | master | PR #34780 |
|---|---|---|
| CONTROL (K_o installed, not attacked) | signing enforced | signing enforced |
| ATTACK (blank-key disable before reboot) | **signing still OFF** | signing enforced |

The oracle after reboot is an unsigned read on channel 1 with its heartbeats as the E1
liveness control: unsigned refused on a live link = still enforced; unsigned answered =
signing off. The E2 positive control (a correctly signed read is answered) is taken
*before* the reboot — `after_install` shows signing enforced with a working signed path in
every case. It is not repeated after the reboot on purpose: a vehicle reloads its persisted
signing timestamp on boot, which sits ahead of a freshly-connected peer's clock and would
reject that peer's first signed frames. That is a real MAVLink behaviour, unrelated to
whether signing is enforced, so the post-reboot state is read from the unsigned probe on a
link shown to be live, not from a fresh signed read.

Reading: the silent disable is also persistent. On master, after a keyless peer switches
signing off with an unsigned blank-key SETUP_SIGNING on a channel-0 network link, a power
cycle does **not** restore it — the blank key is in storage and is reloaded at boot. The
operator cannot recover by rebooting; they must notice the loss and actively re-provision a
key over channel 0. The control confirms this is a property of the stored blank key, not of
rebooting: a vehicle that was keyed and not attacked comes back up with signing enforced.
On the PR the attack never disables signing on a non-USB channel 0, so there is nothing to
persist and the vehicle reboots enforced.

# RG SP hardware and build notes

## On the RG SP

- The firmware supports `s2idle`. In two tests on December 29, 2026, the battery dropped
  44 percentage points over 8.4 hours and 15 points in about an hour. The second test
  ended with the console off. On battery, `keys.py` sets an RTC alarm and turns the
  console off after 15 minutes asleep.
- The Bluetooth controller has consistently failed its first probe at boot. The next
  probe succeeds. `/usr/sbin/bluetooth` retries when Meet opens.
- In development builds, use `screen /dev/cu.usbmodem*` on a Mac, press Enter and log
  in as `root`. The USB serial console works even when macOS blocks local network access.
- Read `/var/log` before shutting down. It lives in memory. `S99bootlog` also copies
  selected logs and hardware readings to `ART-BOOT/bootlog.txt` about 15 and 60 seconds
  after startup.

## Shared H700 support

The board support comes from TetsuOS. Its original measurements were on an RG35XX SP.
See [patch credits](../board/h700/patches/README.md) and commit `84860ba` for the
upstream history. Check the specific board before assuming it has the same components.

- U-Boot's SPL detects LPDDR4 or LPDDR3 and sets the memory voltage. U-Boot patch
  0002 and Linux patch 0006 preserve that choice. Check the RAM type and voltage in
  `bootlog.txt` when diagnosing a new unit.
- Linux patch 0023 uses the RG35XX SP device tree with the RG34XX-SP panel.
  Patch 0020 handles panel detection. Input device numbers can change as drivers
  register, so look up input devices by name.
- USB host controllers share a PHY with the device controller. Patch 0007 disables
  host mode so the USB network and development serial console work.
- Bluetooth and Wi-Fi share the RTL8821CS. Deep Wi-Fi power saving is disabled in
  `extlinux.conf`. Before suspend, `keys.py` disconnects Wi-Fi to avoid a hang,
  then reconnects after wake.
- Patch 0019 retries SD card identification if the root partition is missing.
  The original cold-start failures were reported on an RG35XX SP with SanDisk
  Ultra cards. Recovery on an affected RG SP remains unverified.

## Building and updating

- Build drivers into the kernel with `=y` in `board/h700/linux.fragment`.
- After changing kernel, U-Boot or BusyBox settings or patches, pass the matching
  target to `docker/build.sh` (`linux-dirclean`, `uboot-dirclean` or `busybox-dirclean`).
  Check patches with Buildroot's `support/scripts/apply-patches.sh`. It rejects fuzz
  that plain `patch` accepts. Removing a package requires a clean build.
- Keep the data partition start at 4 GiB. Rewriting the card image replaces the
  partition table. On the next boot, `/usr/sbin/data-partition` restores the entry.
- U-Boot keeps its boot order and retry counters in `uboot.env` and
  `uboot-redund.env` on `ART-BOOT`. The owner page writes the inactive system slot
  and marks it with `/boot/new-update`. `S95boot-ok` confirms the boot only after
  the same menu process stays up and the owner page is listening.

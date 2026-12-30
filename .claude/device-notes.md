# Device notes

What it took to get Linux running on this hardware, so nobody has to find it out again. These
come from TetsuOS, whose notes were about an RG35XX SP: "this unit" below is that one, not an
RG SP. The rest of its notes, and `docs/features.md` with the measurements, are in the history:

```sh
git show 84860ba:.claude/device-notes.md
git show 84860ba:docs/features.md
```

## On the RG SP

- **Sleep** is `s2idle`, because TF-A has no deep sleep. It used 44% of the battery in
  8.4 hours, and then 15% in a test of about an hour that ended with the console off (both
  2026-12-29; why the second was faster is unknown). So `keys.py` turns it off after 15 minutes.
  An alarm wakes it: `echo +60 > /sys/class/rtc/rtc0/wakealarm`.
- **Logs are in memory.** `/var/log` is lost when the console turns off, so read it first.
- **The serial console** is on the same cable as the network, in a development build:
  `screen /dev/cu.usbmodem*`, Enter, `root`. It works when macOS keeps an app from the network
  (Local Network permission), which looks like "No route to host".
- **The Bluetooth chip** never answers the driver's first try at boot, and always the next
  (`/usr/sbin/bluetooth`).

## Known issues

- Cold starts, mostly the first of a freshly written SanDisk Ultra, sometimes identify
  TF1's card wrongly ("SD032, 30.6 MiB" at address d555, no partitions) and wait for the
  root forever (2026-11-14/15, `docs/features.md`). Patch 0019 identifies the cards again
  when the root is missing; checked with `mmc_reidentify_test`, not yet seen recovering a
  real failing start. The cause is unknown: Linux's reset doesn't take, and only a power
  cycle (the card out and in) is certain. The user saw it only with SanDisk Ultra cards,
  never with a 64 GB SanDisk Extreme, and a reset always starts it: left as it is
- USB host mode is disabled (see the PHY note below), so USB accessories don't work
- Twice (2026-11-09, 2026-11-13), Wi-Fi stayed connected but sent nothing from 53 s and
  312 s after boot, with rtw88 logging `failed to get tx report from firmware`; restarting
  `S42wifi` didn't help, a reboot did. Deep power save is off since 2026-11-13
  (`rtw88_core.disable_lps_deep=Y`); not yet known whether that ends it

## Hardware facts that cost time

- **Don't trust the model name.** This unit has LPDDR3 at 1.2 V; mainline U-Boot and the
  device tree assume LPDDR4 at 1.1 V. Read the working boot0, 8 KiB into the card: `0x38`
  clock, `0x3c` type (7 LPDDR3, 8 LPDDR4), `0x40` DX_ODT, `0x44` DX_DRI, `0x48` CA_DRI,
  `0x4c` ODT_EN, `0xa0` TPR6, `0xa4` TPR10, `0xa8` TPR11, `0xac` TPR12.
- **The SPL detects LPDDR4 or LPDDR3** (U-Boot patch 0001): LPDDR4 at 1.1 V first, then
  LPDDR3 at 1.2 V. U-Boot (patch 0002) and Linux (patch 0006) have a 1.1-1.2 V range for
  `reg_dcdc3`, so they keep the SPL's; a fixed value in either would set it again. Check
  with `devmem 0x047FB000 32` (MSTR: bit 3 LPDDR3, bit 5 LPDDR4) and `vdd-dram`'s
  `microvolts`. A RAM setup failure shows as a 1 Hz green blink.
- **EHCI0 and OHCI0 share PHY 0 with the MUSB device controller** and switch the port to
  host mode, so patch 0007 disables them. Host mode needs that reverted plus a dual-role
  setup like ROCKNIX's `0151` and `0152`, which also drive 5 V on the port: review them
  before use while connected to a PC.
- **The USB controller has 4 IN and 4 OUT endpoints;** serial plus Ethernet use 4 IN and
  2 OUT, so another USB function needs one dropped. `/usr/sbin/usb-gadget` sets the
  gadget up through configfs.
- **MUSB flushes RX packets that arrive before a request is queued** (mainline commit
  3fc137386c46), so mass storage lost commands and the PC reset it every 30 s. Patch 0014
  reads them instead.
- **Plugging in USB power starts the device** (AXP717); REG 0x20 says what started it
  (bit 0 power button, bit 2 USB). Test shutdown with the cable unplugged.
- **Kernel power-off** writes the wrong AXP717 register, but falls through to PSCI, and
  TF-A turns it off.
- **TF2 is `mmc2`** (patch 0018), with a 3.3 V switch on PE4 that must stay on.
  `/usr/sbin/cards` finds each slot's card by its controller, not its number.
- **The vibration motor is on PH2, PWM channel 2** (patch 0015); it adds an input device,
  so `/dev/input/event*` numbers move: find devices by name.
- **X and Y are swapped on this unit** against the shared device tree; patch 0008 swaps them.
- **Modules are off and nothing could load them.** Add drivers to `linux.fragment` as `=y`.
  Don't turn `CONFIG_MODULES` off over a config with `=m` entries: they all become built in.
- **Audio:** `amixer` percentages are raw steps. If the `DAC` switch is off, playback
  fails with error -5. Headphones are silent while the `Speaker` path is on. The driver
  waits 700 ms for the amp when the card opens after about 5 s idle.
- **The GPU needs `CONFIG_SUN50I_H6_PRCM_PPU`,** or Panfrost fails silently.
- **U-Boot A/B:** `bootflow scan` takes no flags without `CONFIG_BOOTSTD_FULL`. The boot
  count is in `uboot.env` and `uboot-redund.env` on ART-BOOT; remove
  them when writing a new U-Boot, as a saved boot command would outlive it.
- **Updates:** art-console's `page/update.py` writes the other slot, points its `extlinux.conf` at
  its own partition, leaves `/boot/new-update` in it, and puts it first in `BOOT_ORDER` with 3 tries.
  `S95boot-ok` takes the file away once the menu and owner page are up, or restarts the console.
- **Wi-Fi addresses:** `wpa_cli -a` runs `/usr/libexec/wifi-event`, which applies each
  network's `id_str` (static IP, DNS); changing rtw88's MAC address while Wi-Fi runs
  stalled the link 2 times in 7, so MAC changes restart Wi-Fi. Several `iw reg set` while
  connected leave cfg80211 at an intersection (country 98); a restart applies one cleanly.
- **Wi-Fi:** without `keep-power-in-suspend` (patch 0013) rtw88 aborts every suspend.
  Sleeping while connected hangs the device for good, so sleep sends `DISCONNECT` first
  and `RECONNECT` after. This `wpa_supplicant` has no syslog (`-s` just prints usage).
- **RAM doesn't survive a reset,** by the reset button or `sysrq b`: pstore's ramoops
  (tried 2026-11-14, 1 MiB at `0x60000000`) found only damaged headers after either, as
  the SPL trains the RAM again at every start. A start that hangs before userspace leaves
  no log anywhere: only the screen could show it.
- **Panels:** the SP has an NV3052C or a second panel. Patch 0020 reads the ID after a reset
  (`30 52 01` on this unit; `40 00 03` once set up) and gives anything else the second panel's
  setup. No second panel has run it: `panel_newvision_nv3052c.panel=v2` forces that path.
- **The linux-sunxi wiki returns 403 to automated fetches.** Use U-Boot's
  `doc/board/allwinner/sunxi.rst`, the ROCKNIX tree and the source instead.
- **The display is `card1`** and Panfrost `card0`.
- **ART-DATA starts at a fixed 4 GiB.** Writing the image replaces the partition table, and
  `/usr/sbin/data-partition` adds ART-DATA back at the next start.
- **Bluetooth** shares the RTL8821CS with Wi-Fi: Wi-Fi fails to probe while the Bluetooth half is
  held in reset, and rtw88's deep power save stalls Wi-Fi while Bluetooth is on, so it's off for
  good. Patch 0017 keeps the driver from sleeping in probe.

## Building

- Kernel, U-Boot and BusyBox settings or patches need `linux-dirclean`, `uboot-dirclean` or
  `busybox-dirclean` first (`docker/build.sh linux-dirclean`).
- Buildroot doesn't remove the files of a package that was turned off, so that needs a clean build.
- Check a patch with Buildroot's `support/scripts/apply-patches.sh`: plain `patch` allows fuzz that
  Buildroot rejects.

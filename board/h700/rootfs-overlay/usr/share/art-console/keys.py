"""The console's buttons, lid, volume and brightness.

The menu, the games and Meet all read a keyboard, so this turns the buttons into one. Volume
changes the volume, and Menu with volume the brightness. Menu with Start closes what's open.
Closing the lid sleeps until it's opened. Sleep still uses 5% of the battery an hour or more,
because the chip's firmware has no deep sleep, so after 15 minutes of it the console turns off.
With the lid open and nobody pressing anything, the screen goes dark and then the console turns
off, but only on battery. It also turns off when the battery is nearly empty.
"""

import fcntl
import math
import os
import select
import signal
import subprocess
import time
from pathlib import Path

from evdev import InputDevice, UInput, list_devices
from evdev import ecodes as e

RUN = Path("/run/art-console")
LEVELS = Path("/userdata/system/levels.txt")
LIGHT = Path("/sys/class/backlight/backlight")
SHOWING = RUN / "showing"  # there while the menu has a work up
UPDATING = RUN / "updating"  # there while the owner page installs an update, which sleep would stop
KEYS = {
    e.BTN_DPAD_UP: e.KEY_UP,
    e.BTN_DPAD_DOWN: e.KEY_DOWN,
    e.BTN_DPAD_LEFT: e.KEY_LEFT,
    e.BTN_DPAD_RIGHT: e.KEY_RIGHT,
    e.BTN_EAST: e.KEY_A,  # by position: A is on the right
    e.BTN_SOUTH: e.KEY_B,
    e.BTN_NORTH: e.KEY_X,
    e.BTN_WEST: e.KEY_Y,
    e.BTN_TL: e.KEY_L,
    e.BTN_TR: e.KEY_R,
    e.BTN_TL2: e.KEY_M,
    e.BTN_TR2: e.KEY_S,
    e.BTN_START: e.KEY_ENTER,
    e.BTN_SELECT: e.KEY_V,
}
VOLUME_CONTROL, LOUDEST = "name=Line Out Playback Volume", 31
STEPS = 10
EVIOCGSW = 0x8008451B  # which switches are on, as 8 bytes
BATTERY = Path("/sys/class/power_supply/axp20x-battery")
ALARM = Path("/sys/class/rtc/rtc0/wakealarm")
# In seconds
OFF_AFTER = 15 * 60  # asleep on battery
DARK_AFTER = 5 * 60  # without a button on battery
DARK_AFTER_ART = 60 * 60  # the same, with a work up, because that's for looking at
OFF_AFTER_DARK = 10 * 60  # then
GIVE_UP = 5 * 60  # when it can't get to sleep on battery
TICK = 10  # between looks at the battery and lid, while awake
STARTING = 60  # after a start, before a lid that was already closed counts
EMPTY_PERCENT, EMPTY_MICROVOLTS = 3, 3_350_000


def write(path, text):
    try:
        Path(path).write_text(text)
        return True
    except OSError as error:
        print(f"{path}: {error}", flush=True)
        return False


class Levels:
    """Volume and brightness, from 0 to 10, kept across restarts."""

    def __init__(self):
        self.volume, self.light, self.save_at = 6, 7, None
        try:
            volume, light = LEVELS.read_text().split()
            self.volume, self.light = min(int(volume), STEPS), min(max(int(light), 1), STEPS)
        except (OSError, ValueError):
            pass
        self.set_volume(0)
        self.set_light(0)
        self.save_at = None

    def set_volume(self, change):
        self.volume = min(max(self.volume + change, 0), STEPS)
        # The bottom two of the chip's levels are silent, so start above them.
        raw = 0 if not self.volume else 2 + round((LOUDEST - 2) * self.volume / STEPS)
        subprocess.run(["amixer", "-q", "cset", VOLUME_CONTROL, str(raw)], check=False, timeout=5)
        self.save_at = time.monotonic() + 2

    def set_light(self, change):
        self.light = min(max(self.light + change, 1), STEPS)
        try:
            most = int((LIGHT / "max_brightness").read_text())
        except (OSError, ValueError):
            return
        # Eyes notice small changes more in the dark.
        write(LIGHT / "brightness", str(max(1, round(most * (self.light / STEPS) ** 2))))
        self.save_at = time.monotonic() + 2

    def save(self):
        self.save_at = None
        part = LEVELS.with_suffix(".part")
        if write(part, f"{self.volume} {self.light}\n"):
            os.replace(part, LEVELS)


def wifi(*words):
    try:
        run = subprocess.run(["wpa_cli", "-i", "wlan0", *words], capture_output=True, text=True, timeout=3, check=False)
        return run.stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def leave_wifi():
    """The console hangs going to sleep if it's still connected."""
    if not Path("/run/wpa_supplicant/wlan0").exists():
        return False
    wifi("disconnect")
    end = time.monotonic() + 3
    while time.monotonic() < end:
        state = next((s[10:] for s in wifi("status").splitlines() if s.startswith("wpa_state=")), "")
        if state not in ("COMPLETED", "ASSOCIATED", "4WAY_HANDSHAKE", "GROUP_HANDSHAKE"):
            break
        time.sleep(0.05)
    time.sleep(0.2)  # for the last of it to be sent
    return True


def since_boot():
    """In seconds, counting sleep, which time.monotonic() doesn't."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def battery(name):
    try:
        return (BATTERY / name).read_text().strip()
    except OSError:
        return ""


def on_battery():
    return battery("status") == "Discharging"


def empty():
    """Nearly empty, twice in a row, because hard work makes the voltage dip for a moment."""
    for again in (True, False):
        percent, volts = battery("capacity"), battery("voltage_now")
        low = percent.isdigit() and int(percent) <= EMPTY_PERCENT
        low = low or (volts.isdigit() and 0 < int(volts) < EMPTY_MICROVOLTS)
        if not low or not on_battery():
            return False
        if again:
            time.sleep(1)
    return True


def set_alarm(seconds):
    """Wakes the console from sleep after this long, or never for None."""
    # A new alarm is refused while there's another
    if write(ALARM, "0") and seconds is not None:
        write(ALARM, f"+{max(1, math.ceil(seconds))}")


def power_off(why):
    print(f"turning off: {why}", flush=True)
    set_alarm(None)
    write(LIGHT / "bl_power", "0")  # for the logo, if the lid is opened meanwhile
    subprocess.run(["/sbin/poweroff"], check=False)
    time.sleep(60)  # the shutdown stops this


def sleep_until_open(lid):
    print(f"sleeping at {battery('capacity')}%", flush=True)
    started = since_boot()
    off_at, failing_since, failures, was_on = started + OFF_AFTER, None, 0, False
    write(LIGHT / "bl_power", "4")
    # Anything can wake it, like the power button in a bag. It sleeps again if it's still closed.
    while closed(lid):
        now = since_boot()
        if not on_battery():
            off_at = now + OFF_AFTER
        elif now >= off_at:
            power_off(f"asleep for {(now - started) / 60:.0f} min")
        elif failing_since is not None and now - failing_since >= GIVE_UP:
            power_off("it can't sleep")
        elif empty():
            power_off("the battery is empty")
        # Every time, because Wi-Fi may have started since the last
        was_on = leave_wifi() or was_on
        set_alarm(max(off_at - since_boot(), 0))
        if not closed(lid):  # opened during the above
            break
        if write("/sys/power/state", "freeze"):
            failing_since = None
        else:
            failures += 1
            if failing_since is None:
                failing_since = since_boot()
            time.sleep(1)
        time.sleep(0.3)
    set_alarm(None)
    if was_on:
        wifi("reconnect")
    write(LIGHT / "bl_power", "0")
    minutes = (since_boot() - started) / 60
    failed = f", {failures} failed tries" if failures else ""
    print(f"awake after {minutes:.1f} min at {battery('capacity')}%{failed}", flush=True)


class Idle:
    """Turns the screen off on battery when nobody has pressed anything for a while, and then the
    console. The button that brings the screen back does nothing else."""

    def __init__(self):
        self.since = time.monotonic()  # the last button, or when it went dark
        self.dark = False
        self.ignored = set()  # buttons that brought the screen back and are still down
        write(LIGHT / "bl_power", "0")  # in case this stopped while it was dark

    def start_over(self):
        self.since = time.monotonic()
        if self.dark:
            self.dark = False
            write(LIGHT / "bl_power", "0")

    def takes(self, code, value):
        """Whether to ignore this button."""
        if value == 1:
            woke = self.dark
            self.start_over()
            if woke:
                self.ignored.add(code)
        elif value == 0 and code in self.ignored:
            self.ignored.discard(code)
            return True
        return code in self.ignored

    def look(self):
        now = time.monotonic()
        if not on_battery() or UPDATING.exists():
            self.since = now
        elif self.dark:
            if now - self.since >= OFF_AFTER_DARK:
                power_off("nobody is using it")
        elif now - self.since >= (DARK_AFTER_ART if SHOWING.exists() else DARK_AFTER):
            self.dark, self.since = True, now
            write(LIGHT / "bl_power", "4")


def closed(lid):
    switches = bytearray(8)
    fcntl.ioctl(lid.fd, EVIOCGSW, switches)
    return bool(switches[e.SW_LID // 8] >> e.SW_LID % 8 & 1)


def close_app():
    try:
        os.kill(int((RUN / "app.pid").read_text()), signal.SIGTERM)
    except (OSError, ValueError):
        pass


def find():
    """The console's own buttons, volume buttons and lid. They can take a moment to appear."""
    end = time.monotonic() + 15
    while True:
        pad = volume = lid = None
        for path in list_devices():
            can = (device := InputDevice(path)).capabilities()
            if e.SW_LID in can.get(e.EV_SW, []):
                lid = device
            if e.BTN_SOUTH in can.get(e.EV_KEY, []) and e.BTN_DPAD_UP in can.get(e.EV_KEY, []):
                pad = pad or device
            elif e.KEY_VOLUMEUP in can.get(e.EV_KEY, []) and e.KEY_A not in can.get(e.EV_KEY, []):
                volume = volume or device
        if (pad and volume and lid) or time.monotonic() > end:
            return pad, volume, lid
        time.sleep(0.2)


def main():
    keyboard = UInput({e.EV_KEY: sorted(set(KEYS.values()))}, name="Art Console Buttons")
    RUN.mkdir(exist_ok=True)
    while not keyboard.device:  # its file can appear a moment later
        time.sleep(0.05)
        keyboard.device = keyboard._find_device(keyboard.fd)
    write(RUN / "keyboard.part", keyboard.device.path)
    os.replace(RUN / "keyboard.part", RUN / "keyboard")
    levels = Levels()
    pad, volume, lid = find()
    print("buttons:", pad, "| volume:", volume, "| lid:", lid, flush=True)
    devices = [d for d in {id(d): d for d in (pad, volume, lid) if d}.values()]
    for device in {d.path: d for d in (pad, volume) if d}.values():
        device.grab()
    menu_held = False
    idle = Idle()
    look_at = time.monotonic() + TICK
    while True:
        wait = min(look_at, levels.save_at or look_at) - time.monotonic()
        ready, _, _ = select.select(devices, [], [], max(0, wait))
        if levels.save_at is not None and time.monotonic() >= levels.save_at:
            levels.save()
        if time.monotonic() >= look_at:
            if empty():
                power_off("the battery is empty")
            # Closed before this started, so there was no event
            if lid and since_boot() > STARTING and closed(lid) and not UPDATING.exists():
                sleep_until_open(lid)
                idle.start_over()
            idle.look()
            look_at = time.monotonic() + TICK
        for device in ready:
            for event in device.read():
                if event.type == e.EV_SW and event.code == e.SW_LID and event.value and closed(lid) and not UPDATING.exists():
                    if levels.save_at is not None:
                        levels.save()
                    sleep_until_open(lid)
                    idle.start_over()
                if event.type != e.EV_KEY or idle.takes(event.code, event.value):
                    continue
                if event.code in (e.KEY_VOLUMEUP, e.KEY_VOLUMEDOWN):
                    if event.value:
                        step = 1 if event.code == e.KEY_VOLUMEUP else -1
                        (levels.set_light if menu_held else levels.set_volume)(step)
                elif event.code == e.BTN_MODE:
                    menu_held = bool(event.value)
                elif event.value == 2:
                    continue
                elif event.code == e.BTN_START and event.value and menu_held:
                    close_app()
                elif event.code in KEYS:
                    keyboard.write(e.EV_KEY, KEYS[event.code], event.value)
                    keyboard.syn()


if __name__ == "__main__":
    main()

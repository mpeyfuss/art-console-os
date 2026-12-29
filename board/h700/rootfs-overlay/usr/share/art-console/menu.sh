#!/bin/sh
# Keeps the menu running. The buttons are a keyboard made by keys.py, which SDL has to be told
# about because there's no udev to list it.
export HOME=/userdata/system SDL_VIDEODRIVER=kmsdrm SDL_AUDIODRIVER=alsa PYGAME_HIDE_SUPPORT_PROMPT=1
export XDG_RUNTIME_DIR=/run/art-console
for _ in $(seq 100); do
	[ -s /run/art-console/keyboard ] && break
	usleep 100000
done
export SDL_EVDEV_DEVICES="2:$(cat /run/art-console/keyboard)" # 2 is a keyboard
while [ ! -e /run/art-console/stopping ]; do
	python3 /usr/share/art-console/menu.py &
	echo $! > /run/art-console/menu.pid
	wait $!
	echo "the menu stopped ($?)"
	sleep 1
done

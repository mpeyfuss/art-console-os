# Art Console OS

The system for the Art Console, an Anbernic RG SP that shows art. It starts straight into our
own menu, with the art, the games, Meet, and the owner page at http://10.10.10.10 over USB.

It's a [Buildroot](https://buildroot.org) system: mainline Linux and U-Boot, and only the
programs we use. The hardware support is from [TetsuOS](https://github.com/iDentitY4/TetsuOS)
v0.2 (MIT), without its launcher, emulators and games, which are still in this repository's
history. Its kernel patches are by the authors named in `board/h700/patches/README.md`.

## Build

On a Mac with Docker, and [art-console](https://github.com/mpeyfuss/art-console) beside this folder:

```sh
docker/build.sh
```

This makes the development image `out/art-console-sdcard.img.gz`. For production, run
`ART_RELEASE=1 docker/build.sh` to make `out/art-console-sdcard-release.img.gz`. Use an 8 GB
or larger card. In art-console, `uv run console` starts in Production mode. Press **M** to
switch modes before building or writing a card.

The first build takes hours and about 25 GB in the Docker volume `art-console-os`; later ones take
minutes. After changing kernel or U-Boot settings or patches, run `docker/build.sh linux-dirclean`
or `docker/build.sh uboot-dirclean`. See [hardware and build notes](docs/hardware.md).

## Layout

- `board/h700/rootfs-overlay/usr/share/art-console/`: our programs. `menu.py` is the menu, `keys.py`
  the buttons, lid, volume and brightness, `boot_ok.py` tells the bootloader a start went well.
- `board/h700/rootfs-overlay/etc/init.d/`: what starts, in order.
- `board/h700/patches/linux/0023-*`: the RG SP.
- `configs/common.config`, `board/h700/buildroot.config`: the programs in it, and every version.
- `licenses/`: the license of every program, made by `docker/licenses.sh`.
- `docker/content.sh`: collects the games, Meet, fonts and owner page from art-console (its `tools/content.sh`). The version is
  art-console's, from its last tag.

## The card

| Partition | Holds |
| --- | --- |
| 1 `ART-BOOT` | `bootlog.txt`, written after each start, and the bootloader's settings |
| 2, 3 | Two copies of the system. The owner page installs an update over the one that isn't running. |
| 4 `ART-DATA` | `/userdata`: the owner's art and saves. Made on the first start. |

Writing the image to a card again keeps what's on `ART-DATA`. For a new installation,
use a blank card. If the data partition cannot be identified and its first MiB is
unreadable or contains data, startup leaves it alone. The menu and owner page require
a mounted data partition. Check `bootlog.txt` on `ART-BOOT` for diagnostics.

## Before selling one

- Build with `ART_RELEASE=1`. Any other build lets root in over USB without a password.
- Keep the key that signs updates (art-console's `tools/release.py`). A console only accepts updates
  signed with a key it was built with.
- After changing a program, its version or its patches, run `docker/licenses.sh`, commit `licenses/`,
  and run `docker/licenses.sh publish`. The owner page shows the licenses, and links to the source,
  which some of them say we have to offer. A release build stops if `licenses/` is out of date.

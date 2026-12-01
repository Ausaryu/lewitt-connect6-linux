# CONNECT 6 Control Center for Linux

An **unofficial** Linux port of *LEWITT CONTROL CENTER* for the **LEWITT CONNECT 6** USB audio
interface: on-board DSP mixer, effects, routing, presets, and named PipeWire outputs/inputs,
just like on Windows and macOS.

![Main window](docs/control-center.png)

<p align="center">
  <img src="docs/equalizer.png" width="58%" alt="4-band equalizer">
  <img src="docs/dynamics.png" width="33%" alt="Compressor, expander, ducker">
</p>

## Why

The CONNECT 6 is *class compliant*, so audio works on Linux without a driver. But everything you
set in *Control Center* (gain, 48 V, the internal Mix A/B mixer, effects, output routing,
loopbacks) was out of reach, and the interface only showed up as an anonymous block of 8 outputs
and 18 inputs. This project fills both gaps.

## Features

| Control Center feature | Status |
|---|---|
| Preamp gain, 48 V, high-pass filter, phase invert (Input 1/2) | ✅ |
| Mix A / Mix B mixer: faders, mutes, A↔B link (8 channels) | ✅ |
| Compressor, expander, 4-band EQ with response curve (Input 1/2) | ✅ |
| Ducker (6 stereo channels) and its trigger sources | ✅ |
| Mix A / Mix B maximizer | ✅ |
| Outputs: source, volume, mute (Speakers, Headphone 1/2, Mobile out, Loopback 1–3) | ✅ |
| USB 1/2 source, hardware master knob mapping, LED brightness, mono mix, Input 1/2 stereo link | ✅ |
| Level meters, live tracking of the big knob and the hardware pots | ✅ |
| `.main.preset` presets (compatible with Control Center) | ✅ |
| Named audio outputs/inputs (PipeWire) + automatic reconnection on replug | ✅ |
| Autosetup (automatic gain/noise setup) | ❌ not decoded yet |
| Firmware update | ❌ deliberately left out (risk of bricking the interface) |
| Sample rate / buffer size | handled by PipeWire/ALSA |

The GUI follows the Control Center layout (two rows: *Hardware inputs*, *Software channels*,
*Master mixes*, *Loopback*, *Outputs*), with a help line at the bottom of the window.
Everything is vector-drawn: no LEWITT image or logo is used.

## Installation

### Dependencies

* Python ≥ 3.10, GTK 4 and libadwaita (PyGObject);
* PipeWire with `pactl` (pipewire-pulse) and `jq` for the audio part.

```sh
# Debian / Ubuntu
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 pipewire-pulse jq
# Fedora
sudo dnf install python3-gobject gtk4 libadwaita pipewire-pulseaudio jq
# Arch
sudo pacman -S python-gobject gtk4 libadwaita pipewire-pulse jq
```

No USB library is needed: the program talks to `usbfs` directly.

### Install

```sh
git clone https://github.com/Ausaryu/lewitt-connect6-linux.git
cd lewitt-connect6-linux
./install.sh
```

`install.sh`:

1. installs a udev rule so the interface can be used without root (asks for `sudo`, only when
   the rule changed);
2. creates the `connect6-control-center`, `connect6-ctl` and `connect6-audio` commands in
   `~/.local/bin`, plus an application menu entry;
3. installs and enables two systemd user services for the audio part (see below).

It is safe to run again: replaced files are backed up to
`~/.config/connect6-linux/backup-<date>/`, and audio is only restarted if its configuration
changed. The commands point into the cloned folder: don't move it without running
`./install.sh` again.

For the audio part, the interface must use the **Pro Audio** profile (`connect6-audio pro-audio`
or in your sound settings).

### Uninstall

```sh
./uninstall.sh
```

Presets and the generated PipeWire configuration are kept.

## Usage

```sh
connect6-control-center
```

or *CONNECT 6 Control (Linux)* from the application menu. Only one program at a time can control
the interface: close the GUI before using `connect6-ctl`.

* **Presets**: copy your Control Center `*.main.preset` files to
  `~/.config/connect6-linux/presets/`; they show up in the *PRESET* menu.
* **Mouse wheel / drag** on knobs and faders, **double-click** to reset to the default value.
* The **A** / **B** buttons under each channel mute it in Mix A / Mix B (red = muted).
* Hover over anything to get a description in the bottom bar.
* Polling the interface stops while the window is minimized, and nothing runs when the app is
  closed.

### Command line

```sh
connect6-ctl info                              # serial number, firmware
connect6-ctl list                              # known parameters and official ranges
connect6-ctl get Main.Input1.Volume
connect6-ctl set Main.Input1.PhantomPower true
connect6-ctl set Main.Speakers.Volume -20
connect6-ctl levels                            # live level meters
connect6-ctl preset-load "My preset.main.preset"
connect6-ctl preset-save backup.main.preset
connect6-ctl dump --raw                        # raw structs (debugging)
CONNECT6_FAKE=1 connect6-control-center        # simulated interface, no hardware needed
```

`connect6-ctl set` rejects values outside the official ranges (`--force` to override).

## Audio: named outputs and inputs (PipeWire)

In the Pro Audio profile, Linux only sees one 8-channel output and one 18-channel input. The
project splits them into named devices, like the Windows driver does:

| Outputs | Inputs |
|---|---|
| Out 1/2, Out 3/4, Out 5/6, Out 7/8 | Mic/Line/Instr 1, 2 and 1/2, Aux in, Mobile in, Loopback 1–3, Mix A, Mix B |

* `connect6-audio generate` writes `~/.config/pipewire/connect6.conf` for the plugged-in
  interface (ALSA name found through PipeWire or udev, no hard-coded serial number);
* `connect6-loopbacks.service` runs that configuration and regenerates it on every start;
* `connect6-watch.service` waits for PipeWire events (no CPU use when idle) and, on replug,
  restarts the named devices, then makes Out 1/2 and Mic/Line/Instr 1 the defaults again;
* `connect6-audio status` lists the devices that are present; the app also shows
  "PipeWire 14/14" at the bottom, and the Linux name of a channel when you hover its title.

These services work independently of the GUI.

## Compatibility

Tested with a CONNECT 6 (`29c2:0005`, `bcdDevice 22.70`, Control Center 5.2.x protocol / API v1)
on Ubuntu 26.04 with PipeWire. Other LEWITT models (CONNECT 2…) use a different protocol and are
not supported.

Feedback is welcome in the *issues*: model, firmware version (`connect6-ctl info`),
distribution, and what works or doesn't.

## How it works

### USB protocol

The interface exposes a vendor interface called *CONNECT 6 CONTROLS*. Settings go through UAC2
class `MEM` requests (bRequest `0x03`) on entity `0x33`:

* read `bmRequestType=0xA1`, write `0x21`;
* `wValue = (1 << 8) | message_id`, `wIndex = 0x33 << 8 | interface`, `wLength = size`.

| id | message | size | access |
|---|---|---|---|
| 0x00 | settings | 128 | R/W |
| 0x01 | status | 64 | R |
| 0x02 | mixer | 128 | R/W |
| 0x0a | version | 128 | R |
| 0x0c | dsp_event | 64 | W |
| 0x0d | dsp_tweaking | 256 | R/W |
| 0x11 | levels | 192 | R |

dB values are 8.8 fixed point (`int16 / 256`). The firmware only accepts whole structs: like the
official software, we read, modify, then write back the struct. Field details are in
[`connect6/layout.py`](connect6/layout.py).

### Parameter ranges

Taken from the official software:

| Block | Parameter | Range |
|---|---|---|
| Input | Gain | -6 … 72 dB |
| Mixer | Mic input faders / stereo channel faders | -60 … 0 dB / -60 … +12 dB |
| Compressor | Threshold · Ratio · Attack · Release · Makeup | -60 … -1 dB · 1 … 20:1 · 1 … 300 ms · 50 … 1000 ms · 0 … 20 dB |
| Expander | Threshold · Ratio · Attack · Release · Range | -60 … -1 dB · 1 … 3:1 · 1 … 200 ms · 1 … 1000 ms · 0 … 60 dB |
| Ducker | Threshold · Gain reduction · Attack · Release | -60 … -1 dB · 1 … 30 dB · 1 … 1000 ms · 10 … 8000 ms |
| Equalizer | Frequency · Band gain · Q · Output gain | 20 … 20000 Hz · -20 … +20 dB · 0.1 … 10 · -20 … +20 dB |
| Mix bus | Maximizer | 0 … 10 |

### Code layout

| File | Role |
|---|---|
| `connect6/protocol.py` | USB access (usbfs ioctl), messages, structs, simulated interface |
| `connect6/layout.py` | field offsets in each struct |
| `connect6/device.py` | parameters named as in the official presets, ranges, presets, maximizer |
| `connect6/app.py` | GTK 4 / libadwaita GUI |
| `connect6/widgets.py` | knobs, faders, level meters, EQ curve (GSK drawing) |
| `connect6/audio.py` | PipeWire config generation, named device status |
| `connect6/cli.py` | `connect6-ctl` |
| `audio/` | systemd user services and the reconnection script |
| `udev/` | USB access rule |

## Disclaimer

Independent project, **not affiliated with or endorsed by LEWITT GmbH**. "LEWITT", "CONNECT 6"
and "Control Center" are trademarks of their respective owners, mentioned only to identify the
supported hardware. The protocol was reverse-engineered solely for interoperability purposes
(EU Directive 2009/24/EC, Art. 6). No LEWITT code, image or file is distributed here.

The software comes with no warranty: it writes to the interface's settings memory (never to its
firmware). If something goes wrong, unplug and replug the interface, then reload a preset.

## License

[GPL-3.0](LICENSE)

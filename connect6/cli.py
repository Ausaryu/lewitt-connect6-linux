"""Command line: connect6-ctl {info,dump,get,set,levels,preset-load,preset-save,list}."""

from __future__ import annotations

import argparse
import json
import sys
import time

from . import protocol as P
from .device import PARAMS, Connect6, param_range


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="connect6-ctl", description="Control the LEWITT CONNECT 6 on Linux")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("info", help="device and firmware info")
    d = sub.add_parser("dump", help="all raw structs, decoded")
    d.add_argument("--raw", action="store_true", help="hexdump of the messages")
    sub.add_parser("list", help="known parameters (Control Center paths) and official ranges")
    g = sub.add_parser("get", help="read one parameter, or all of them (no argument)")
    g.add_argument("path", nargs="?")
    s = sub.add_parser("set", help="write a parameter, e.g. Main.Input1.PhantomPower true")
    s.add_argument("path")
    s.add_argument("value")
    s.add_argument("--force", action="store_true", help="allow a value outside the official range")
    lv = sub.add_parser("levels", help="live level meters")
    lv.add_argument("--once", action="store_true")
    pl = sub.add_parser("preset-load", help="apply a Control Center preset (*.main.preset)")
    pl.add_argument("file")
    ps = sub.add_parser("preset-save", help="export the current state as a Control Center preset")
    ps.add_argument("file")
    ps.add_argument("--name", default="Linux export")
    a = ap.parse_args(argv)

    if a.cmd == "list":
        for k, prm in PARAMS.items():
            rng = param_range(k)
            r = f"[{rng[0]:g} … {rng[1]:g}] {rng[3]}" if rng else ""
            print(f"{k:55s} {prm.struct:8s} {prm.field:32s} {prm.kind:8s} {r}")
        return 0

    try:
        dev = Connect6()
    except (P.DeviceNotFound, P.DeviceAccessError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    with dev.usb:
        if a.cmd == "info":
            i = dev.usb.info
            print(f"Device:   {i.get('product')}  serial {i.get('serial')}  bcdDevice {i.get('bcdDevice')}")
            print(f"USB node: {i['node']}  (control interface in use: {dev.usb.iface})")
            for s_ in dev.version_strings():
                print(f"Version:  {s_}")
        elif a.cmd == "dump":
            for name, st in dev.cur.items():
                print(f"== {name}")
                for k, v in st.as_dict().items():
                    print(f"  {k:36s} {v}")
            for msg in (P.STATUS, P.VERSION, P.LEVELS):
                raw = dev.read_raw(msg)
                print(f"== {msg.name} ({len(raw)} bytes)")
                if a.raw or msg is not P.LEVELS:
                    for off in range(0, len(raw), 16):
                        chunk = raw[off:off + 16]
                        asc = "".join(chr(c) if 32 <= c < 127 else "." for c in chunk)
                        print(f"  {off:04x}  {chunk.hex(' '):47s}  {asc}")
                else:
                    for k, v in P.Levels(raw).as_dict().items():
                        print(f"  {k:24s} {v / 256.0 if not k.startswith('clip') else v}")
        elif a.cmd == "get":
            keys = [a.path] if a.path else list(PARAMS)
            for k in keys:
                print(f"{k} = {dev.get(k)}")
        elif a.cmd == "set":
            prm = PARAMS[a.path]
            v: object = a.value
            if prm.kind in ("bool", "bool_inv"):
                v = a.value.lower() in ("1", "true", "on", "yes")
            elif prm.kind == "q88":
                v = float(a.value)
            else:
                v = int(a.value, 0)
            try:
                dev.set(a.path, v, strict=not a.force)
            except ValueError as e:
                print(f"Error: {e} (use --force to override)", file=sys.stderr)
                return 1
            dev.refresh()
            print(f"{a.path} = {dev.get(a.path)}")
        elif a.cmd == "levels":
            while True:
                lv_ = dev.read_levels().as_dict()
                line = "  ".join(f"{k.split('/', 1)[1] if k.startswith('in/') else k}:{v / 256:6.1f}"
                                 for k, v in lv_.items() if k.startswith("in/"))
                print(line, flush=True)
                if a.once:
                    break
                time.sleep(0.1)
        elif a.cmd == "preset-load":
            skipped = dev.apply_preset(json.load(open(a.file)))
            print("Preset applied." + (f" Ignored: {skipped}" if skipped else ""))
        elif a.cmd == "preset-save":
            json.dump(dev.export_preset(a.name), open(a.file, "w"), indent=2)
            print(f"Wrote {a.file}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

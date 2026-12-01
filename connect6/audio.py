"""Côté audio : périphériques PipeWire nommés pour la CONNECT 6 (comme le pilote Windows).

En profil « Pro Audio », la carte n'apparaît sous Linux que comme une sortie 8 canaux et une
entrée 18 canaux. Ce module génère une configuration PipeWire (modules loopback) qui les
découpe en sorties/entrées nommées : « Out 1/2 (CONNECT 6) », « Mix A (CONNECT 6) »…

  connect6-audio generate   écrit ~/.config/pipewire/connect6.conf pour la carte branchée
  connect6-audio status     liste les périphériques nommés présents / absents
  connect6-audio pro-audio  bascule la carte en profil « Pro Audio »

La config est lancée par connect6-loopbacks.service ; connect6-watch la relance au rebranchement.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys

CONF_PATH = os.path.expanduser("~/.config/pipewire/connect6.conf")

# (clé IHM, nom de nœud, description, canaux ALSA, positions du périphérique virtuel)
OUTPUTS = (
    ("Out12", "connect6.out-1-2", "Out 1/2", ("AUX0", "AUX1")),
    ("Out34", "connect6.out-3-4", "Out 3/4", ("AUX2", "AUX3")),
    ("Out56", "connect6.out-5-6", "Out 5/6", ("AUX4", "AUX5")),
    ("Out78", "connect6.out-7-8", "Out 7/8", ("AUX6", "AUX7")),
)
INPUTS = (
    ("Input1", "connect6.mic-line-instr-1", "Mic/Line/Instr 1", ("AUX0",)),
    ("Input2", "connect6.mic-line-instr-2", "Mic/Line/Instr 2", ("AUX1",)),
    ("Input12", "connect6.mic-line-instr-1-2", "Mic/Line/Instr 1/2", ("AUX0", "AUX1")),
    ("AuxIn", "connect6.aux-in", "Aux in", ("AUX2", "AUX3")),
    ("MobileIn", "connect6.mobile-in", "Mobile in", ("AUX4", "AUX5")),
    ("Loopback", "connect6.loopback-1", "Loopback 1", ("AUX6", "AUX7")),
    ("MixerA", "connect6.mix-a", "Mix A", ("AUX8", "AUX9")),
    ("MixerB", "connect6.mix-b", "Mix B", ("AUX10", "AUX11")),
    ("Loopback2", "connect6.loopback-2", "Loopback 2", ("AUX12", "AUX13")),
    ("Loopback3", "connect6.loopback-3", "Loopback 3", ("AUX14", "AUX15")),
)
DEFAULT_SINK = "connect6.out-1-2"
DEFAULT_SOURCE = "connect6.mic-line-instr-1"


def linux_name(key: str) -> tuple[str, str] | None:
    """(« sortie »|« entrée », nom affiché sous Linux) pour une voie de l'IHM."""
    for k, _n, desc, _c in OUTPUTS:
        if k == key:
            return "sortie", f"{desc} (CONNECT 6)"
    for k, _n, desc, _c in INPUTS:
        if k == key:
            return "entrée", f"{desc} (CONNECT 6)"
    return None


# -- repérage de la carte ------------------------------------------------------------------

def _pactl_json(*args):
    if not shutil.which("pactl"):
        return []
    try:
        out = subprocess.run(["pactl", "-f", "json", *args], capture_output=True, text=True, timeout=5)
        return json.loads(out.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return []


def _udev_base() -> str | None:
    """« usb-Lewitt_GmbH_CONNECT_6_<série>-00 », reconstruit depuis udev (sans PipeWire)."""
    for card in sorted(glob.glob("/sys/class/sound/card*")):
        try:
            props = subprocess.run(["udevadm", "info", "-q", "property", card], capture_output=True,
                                   text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        p = dict(line.split("=", 1) for line in props.splitlines() if "=" in line)
        if p.get("ID_VENDOR") == "Lewitt_GmbH" and p.get("ID_MODEL", "").startswith("CONNECT_6"):
            return f"usb-{p['ID_SERIAL']}-{p.get('ID_USB_INTERFACE_NUM', '00')}"
    return None


def find_alsa_nodes() -> tuple[str | None, str | None]:
    """Noms des nœuds ALSA Pro Audio (sortie 8 canaux, entrée 18 canaux) de la CONNECT 6."""
    out = next((s["name"] for s in _pactl_json("list", "sinks")
                if "Lewitt_GmbH_CONNECT_6" in s.get("name", "") and s["name"].endswith("pro-output-0")), None)
    inp = next((s["name"] for s in _pactl_json("list", "sources")
                if "Lewitt_GmbH_CONNECT_6" in s.get("name", "") and s["name"].endswith("pro-input-0")), None)
    if out and inp:
        return out, inp
    base = _udev_base()
    if base:
        return f"alsa_output.{base}.pro-output-0", f"alsa_input.{base}.pro-input-0"
    return None, None


# -- génération de la config ---------------------------------------------------------------

_HEADER = """\
# CONNECT 6 : sorties/entrees nommees (processus separe, relance a chaque rebranchement)
# Genere par « connect6-audio generate » (projet lewitt-connect6-linux) : ne pas editer a la main.
# Lance par ~/.config/systemd/user/connect6-loopbacks.service
context.properties = {
    log.level = 0
}
context.spa-libs = {
    audio.convert.* = audioconvert/libspa-audioconvert
    support.*       = support/libspa-support
}
context.modules = [
  { name = libpipewire-module-rt args = { } flags = [ ifexists nofail ] }
  { name = libpipewire-module-protocol-native }
  { name = libpipewire-module-client-node }
  { name = libpipewire-module-adapter }
"""


def _pos(ch):
    return "[ " + " ".join(ch) + " ]"


def _virt_pos(ch):
    return "[ MONO ]" if len(ch) == 1 else "[ FL FR ]"


def render_conf(out_node: str, in_node: str) -> str:
    parts = [_HEADER]
    for _k, name, desc, ch in OUTPUTS:
        parts.append(f"""  {{ name = libpipewire-module-loopback
    args = {{
      node.description = "{desc} (CONNECT 6)"
      capture.props = {{
        node.name = "{name}"
        media.class = "Audio/Sink"
        audio.position = {_virt_pos(ch)}
      }}
      playback.props = {{
        node.name = "{name}.out"
        target.object = "{out_node}"
        audio.position = {_pos(ch)}
        stream.dont-remix = true
        node.passive = true
        node.dont-fallback = true
      }}
    }}
  }}
""")
    for _k, name, desc, ch in INPUTS:
        parts.append(f"""  {{ name = libpipewire-module-loopback
    args = {{
      node.description = "{desc} (CONNECT 6)"
      capture.props = {{
        node.name = "{name}.in"
        target.object = "{in_node}"
        audio.position = {_pos(ch)}
        stream.dont-remix = true
        node.passive = true
        node.dont-fallback = true
      }}
      playback.props = {{
        node.name = "{name}"
        media.class = "Audio/Source"
        audio.position = {_virt_pos(ch)}
      }}
    }}
  }}
""")
    parts.append("]\n")
    return "".join(parts)


def generate(path: str = CONF_PATH, quiet: bool = False) -> int:
    """Écrit la config pour la carte détectée. Sans carte, garde la config existante (code 0)."""
    out_node, in_node = find_alsa_nodes()
    if not out_node:
        if os.path.exists(path):
            if not quiet:
                print("CONNECT 6 introuvable : configuration existante conservée.")
            return 0
        print("CONNECT 6 introuvable et aucune configuration existante.", file=sys.stderr)
        return 1
    text = render_conf(out_node, in_node)
    old = open(path).read() if os.path.exists(path) else None
    if old == text:
        if not quiet:
            print(f"{path} déjà à jour.")
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    if not quiet:
        print(f"Écrit {path} (sortie {out_node}, entrée {in_node}).")
    return 0


# -- état ----------------------------------------------------------------------------------

def present_nodes() -> set[str]:
    names = {s.get("name") for s in _pactl_json("list", "sinks")}
    names |= {s.get("name") for s in _pactl_json("list", "sources")}
    return {n for n in names if n and n.startswith("connect6.") and not n.endswith(".monitor")}


def status() -> dict:
    """{nom de nœud: présent ?} pour les 14 périphériques nommés."""
    have = present_nodes()
    return {name: name in have for _k, name, _d, _c in OUTPUTS + INPUTS}


def set_pro_audio() -> int:
    for c in _pactl_json("list", "cards"):
        if "Lewitt_GmbH_CONNECT_6" in c.get("name", ""):
            if c.get("active_profile") == "pro-audio":
                print("Profil Pro Audio déjà actif.")
                return 0
            return subprocess.call(["pactl", "set-card-profile", c["name"], "pro-audio"])
    print("CONNECT 6 introuvable dans PipeWire.", file=sys.stderr)
    return 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="connect6-audio", description="Périphériques PipeWire nommés de la CONNECT 6")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="écrire ~/.config/pipewire/connect6.conf pour la carte branchée")
    g.add_argument("--output", default=CONF_PATH)
    g.add_argument("--quiet", action="store_true")
    g.add_argument("--stdout", action="store_true", help="afficher la config au lieu de l'écrire")
    sub.add_parser("status", help="périphériques nommés présents / absents")
    sub.add_parser("pro-audio", help="basculer la carte en profil Pro Audio")
    a = ap.parse_args(argv)
    if a.cmd == "generate":
        if a.stdout:
            o, i = find_alsa_nodes()
            if not o:
                print("CONNECT 6 introuvable.", file=sys.stderr)
                return 1
            sys.stdout.write(render_conf(o, i))
            return 0
        return generate(a.output, a.quiet)
    if a.cmd == "status":
        st = status()
        for _k, name, desc, _c in OUTPUTS + INPUTS:
            print(f"{'OK ' if st[name] else '-- '} {desc + ' (CONNECT 6)':34s} {name}")
        print(f"{sum(st.values())}/{len(st)} présents")
        return 0 if all(st.values()) else 3
    return set_pro_audio()


if __name__ == "__main__":
    sys.exit(main())

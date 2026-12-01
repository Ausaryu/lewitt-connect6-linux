"""High-level model of the CONNECT 6, modelled on the ``lewitt::tree::buildConnect6Tree`` tree.

Like the official software, each writable struct is kept as a "read" copy (hardware state);
a change is applied to a copy of it and the whole struct is sent back (read-modify-write),
exactly like ``LocalUSBLewittDeviceBackend::write``.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass

from . import protocol as P

# EQ filter types (labels and values extracted from the official GUI)
EQ_TYPES = {3: "Low cut", 0: "Low shelf", 2: "Peak", 5: "Notch", 1: "High shelf", 4: "High cut"}

# Enumerations extracted from the lewitt::co::EnumItem lists of the official GUI
MIXER_SOURCES = {0: "Mix A", 1: "Mix B", 2: "Input 1", 3: "Input 2", 4: "Input 1/2", 5: "Aux in",
                 6: "Mobile in", 7: "Out 1/2", 8: "Out 3/4", 9: "Out 5/6", 10: "Out 7/8"}
INPUT12_SOURCES = {0: "Mic/Line/Instr. 1/2", 1: "Aux in", 2: "Mobile in", 3: "Loopback1", 4: "Mix A", 5: "Mix B"}
MASTER_SLIDER_MAP = {0: "None", 1: "Speakers", 2: "Headphone 1", 4: "Headphone 2"}
LED_BRIGHTNESS = {1: "Low", 0: "Medium", 2: "High"}

# Ranges (scales of the official knobs)
GAIN_RANGE = (-6.0, 72.0)
MAXIMIZER_RANGE = (0.0, 10.0)

# Official parameter ranges, extracted from the Control Center binary (macOS x86_64):
# juce::Slider::setRange arguments passed by the PluginKnobsPanel, PluginInOutMetersPanel,
# DuckerComponent, EqualizerComponent, ResponseGraph (EQ graph bounds) and ControlPoint
# (Q min/max) constructors. Key = parameter path suffix. Value = (min, max, step, unit).
DSP_RANGES = {
    "Compressor.Threshold": (-60.0, -1.0, 0.1, "dB"),
    "Compressor.Ratio": (1.0, 20.0, 0.1, ":1"),
    "Compressor.Attack": (1, 300, 1, "ms"),
    "Compressor.Release": (50, 1000, 1, "ms"),
    "Compressor.Makeup": (0.0, 20.0, 0.1, "dB"),
    "Expander.Threshold": (-60.0, -1.0, 0.1, "dB"),
    "Expander.Ratio": (1, 3, 1, ":1"),
    "Expander.Reduction": (0.0, 60.0, 0.1, "dB"),
    "Expander.Attack": (1, 200, 1, "ms"),
    "Expander.Release": (1, 1000, 1, "ms"),
    "Ducker.Threshold": (-60.0, -1.0, 0.1, "dB"),
    "Ducker.GainReduction": (1.0, 30.0, 0.1, "dB"),
    "Ducker.Attack": (1, 1000, 1, "ms"),
    "Ducker.Release": (10, 8000, 1, "ms"),
    "Equalizer.Gain": (-20.0, 20.0, 0.1, "dB"),
    "Frequency": (20, 20000, 1, "Hz"),
    "Channel.Gain": (-20.0, 20.0, 0.1, "dB"),
    "Q": (0.1, 10.0, 0.01, ""),
    "Gain": (*GAIN_RANGE, 0.5, "dB"),
}
# Mix faders: VertSlider(-60, max); max = 0 dB on the mic inputs, +12 dB elsewhere
FADER_RANGE_INPUT = (-60.0, 0.0)
FADER_RANGE_STEREO = (-60.0, 12.0)


def param_range(path: str):
    """Official (min, max, step, unit) of a parameter, or None if it is unbounded."""
    parts = path.split(".")
    if parts[-1] in ("FaderMixA", "FaderMixB"):
        lo, hi = FADER_RANGE_INPUT if parts[1] in INPUTS else FADER_RANGE_STEREO
        return (lo, hi, 0.5, "dB")
    if len(parts) >= 2 and parts[-2].startswith("Channel"):
        return DSP_RANGES.get("Channel.Gain" if parts[-1] == "Gain" else parts[-1])
    if len(parts) >= 3 and parts[-2] in ("Compressor", "Expander", "Ducker", "Equalizer"):
        return DSP_RANGES.get(f"{parts[-2]}.{parts[-1]}")
    if len(parts) == 3 and parts[1] in INPUTS and parts[2] == "Volume":
        return DSP_RANGES["Gain"]
    return None

INPUTS = ("Input1", "Input2")
# Stereo mixer channels, in the order of the official tree (ducker indices 0..5)
STEREO_CHANNELS = ("AuxIn", "MobileIn", "Out12", "Out34", "Out56", "Out78")
CHANNEL_LABELS = {
    "Input1": "Input 1", "Input2": "Input 2", "AuxIn": "Aux in", "MobileIn": "Mobile in",
    "Out12": "Out 1/2", "Out34": "Out 3/4", "Out56": "Out 5/6", "Out78": "Out 7/8",
}

# Physical / virtual outputs: (name, volume field, mute field, mixer_mapping index)
OUTPUTS = (
    ("Speakers", "gen/out_volumes/0", "gen/out_mutes/0", 0),
    ("Headphone1", "gen/out_volumes/1", "gen/out_mutes/1", 1),
    ("Headphone2", "gen/out_volumes/3", "gen/out_mutes/3", 3),
    ("MobileOut", "gen/out_volumes/4", "gen/out_mutes/4", 4),
)
LOOPBACKS = (
    ("Loopback", "gen/in_volumes/4", None, 5),
    ("Loopback2", "ex/loopback_volumes/0", "ex/loopback_mutes/0", 6),
    ("Loopback3", "ex/loopback_volumes/1", "ex/loopback_mutes/1", 7),
)
OUTPUT_LABELS = {
    "Speakers": "Speakers", "Headphone1": "Headphone 1", "Headphone2": "Headphone 2",
    "MobileOut": "Mobile out", "Loopback": "Loopback 1", "Loopback2": "Loopback 2",
    "Loopback3": "Loopback 3",
}


def _fader_fields(channel: str) -> dict[str, str]:
    """Mixer fields (fader A/B, mute A/B, link) of a channel."""
    if channel == "Out78":
        return {"a": "MIXA_out78_fader", "b": "MIXB_out78_fader",
                "ma": "MIXA_out78_mute", "mb": "MIXB_out78_mute", "unlink": "out78_faders_unlinked"}
    idx = (INPUTS + STEREO_CHANNELS).index(channel)
    return {"a": f"MIXA_faders/{idx}", "b": f"MIXB_faders/{idx}",
            "ma": f"MIXA_mutes/{idx}", "mb": f"MIXB_mutes/{idx}", "unlink": f"faders_unlinked/{idx}"}


@dataclass
class Param:
    """Named parameter: which struct, which field, which conversion."""
    struct: str      # "settings" | "mixer" | "dsp"
    field: str
    kind: str        # "q88" (dB*256), "int", "bool", "bool_inv"

    def decode(self, raw: int):
        if self.kind == "q88":
            return raw / 256.0
        if self.kind == "bool":
            return raw > 0
        if self.kind == "bool_inv":
            return raw == 0
        return raw

    def encode(self, value) -> int:
        if self.kind == "q88":
            return int(float(value) * 256.0)
        if self.kind == "bool":
            return 1 if value else 0
        if self.kind == "bool_inv":
            return 0 if value else 1
        return int(value)


def build_params() -> dict[str, Param]:
    """Build the "Control Center path" -> struct field table."""
    p: dict[str, Param] = {}
    S, M, D = "settings", "mixer", "dsp"
    p["Main.Input12StereoLinked"] = Param(M, "in12_stereolink_enabled", "bool")
    p["Main.Input12MonoMix"] = Param(M, "in12_monomix_enabled", "bool")
    p["Main.FadersRelLinked"] = Param(M, "faders_rel_linked", "bool")
    p["Main.MasterSliderMap"] = Param(S, "gen/master_slider_map", "int")
    p["Main.LEDBrightness"] = Param(S, "ex/led_brightness", "int")
    p["Main.Input12Source"] = Param(M, "in12_mapping", "int")
    for i, ch in enumerate(INPUTS):
        b = f"Main.{ch}"
        f = _fader_fields(ch)
        p[f"{b}.Volume"] = Param(S, f"gen/in_volumes/{i}", "q88")
        p[f"{b}.Mute"] = Param(S, f"gen/in_mutes/{i}", "bool")
        p[f"{b}.PhantomPower"] = Param(S, f"gen/phantom_power/{i}", "bool")
        p[f"{b}.HighPassFilter"] = Param(S, f"dsp/in_filters/{i}", "bool")
        p[f"{b}.PhaseFlip"] = Param(S, f"dsp/in_invert/{i}", "bool")
        p[f"{b}.Limiter"] = Param(S, f"dsp/in_limiter/{i}", "bool")
        p[f"{b}.FaderMixA"] = Param(M, f["a"], "q88")
        p[f"{b}.FaderMixB"] = Param(M, f["b"], "q88")
        p[f"{b}.MixAMute"] = Param(M, f["ma"], "bool")
        p[f"{b}.MixBMute"] = Param(M, f["mb"], "bool")
        p[f"{b}.MixABLinked"] = Param(M, f["unlink"], "bool_inv")
        c = f"{b}.Compressor"
        p[f"{c}.Active"] = Param(S, f"dsp/in_compressor/{i}", "bool")
        p[f"{c}.Threshold"] = Param(D, f"ctweak/{i}/thrdb", "q88")
        p[f"{c}.Ratio"] = Param(D, f"ctweak/{i}/ratio", "q88")
        p[f"{c}.Makeup"] = Param(D, f"ctweak/{i}/makeupdb", "q88")
        p[f"{c}.Attack"] = Param(D, f"ctweak/{i}/attack_ms", "int")
        p[f"{c}.Release"] = Param(D, f"ctweak/{i}/release_ms", "int")
        e = f"{b}.Expander"
        p[f"{e}.Active"] = Param(S, f"dsp/in_expander/{i}", "bool")
        p[f"{e}.Threshold"] = Param(D, f"etweak/{i}/thrdb/0", "q88")
        p[f"{e}.Ratio"] = Param(D, f"etweak/{i}/ratio/0", "int")
        p[f"{e}.Reduction"] = Param(D, f"etweak/{i}/max_attenuation_db", "q88")
        p[f"{e}.Attack"] = Param(D, f"etweak/{i}/attack_ms", "int")
        p[f"{e}.Release"] = Param(D, f"etweak/{i}/release_ms", "int")
        q = f"{b}.Equalizer"
        p[f"{q}.Active"] = Param(S, f"dsp/in_equalizer/{i}", "bool")
        p[f"{q}.Gain"] = Param(D, f"eqtweak/{i}/gain", "q88")
        for band in range(4):
            k = f"{q}.Channel{band + 1}"
            p[f"{k}.Enabled"] = Param(D, f"eqtweak/{i}/eq/{band}/enable", "bool")
            p[f"{k}.Type"] = Param(D, f"eqtweak/{i}/eq/{band}/type", "int")
            p[f"{k}.Frequency"] = Param(D, f"eqtweak/{i}/eq/{band}/freq_hz", "int")
            p[f"{k}.Gain"] = Param(D, f"eqtweak/{i}/eq/{band}/gain_db", "q88")
            p[f"{k}.Q"] = Param(D, f"eqtweak/{i}/eq/{band}/Q", "q88")
    for d, ch in enumerate(STEREO_CHANNELS):
        b = f"Main.{ch}"
        f = _fader_fields(ch)
        p[f"{b}.FaderMixA"] = Param(M, f["a"], "q88")
        p[f"{b}.FaderMixB"] = Param(M, f["b"], "q88")
        p[f"{b}.MixAMute"] = Param(M, f["ma"], "bool")
        p[f"{b}.MixBMute"] = Param(M, f["mb"], "bool")
        p[f"{b}.MixABLinked"] = Param(M, f["unlink"], "bool_inv")
        k = f"{b}.Ducker"
        p[f"{b}.DuckerActive"] = Param(S, f"dsp/ducker/{d}", "bool")
        p[f"{k}.Active"] = Param(S, f"dsp/ducker/{d}", "bool")
        p[f"{k}.DuckerButtons"] = Param(D, f"dtweak/{d}/key_mapping", "int")
        p[f"{k}.Threshold"] = Param(D, f"dtweak/{d}/thrdb", "q88")
        p[f"{k}.GainReduction"] = Param(D, f"dtweak/{d}/max_attenuation_db", "q88")
        p[f"{k}.Attack"] = Param(D, f"dtweak/{d}/attack_ms", "int")
        p[f"{k}.Release"] = Param(D, f"dtweak/{d}/release_ms", "int")
    for name, vol, mute, mapidx in OUTPUTS + LOOPBACKS:
        b = f"Main.{name}"
        p[f"{b}.Volume"] = Param(S, vol, "q88")
        if mute:
            p[f"{b}.Mute"] = Param(S, mute, "bool")
        p[f"{b}.Source"] = Param(M, f"mixer_mapping/{mapidx}", "int")
    for mix, lo in (("MixerA", "mixA"), ("MixerB", "mixB")):
        b = f"Main.{mix}.Maximizer"
        p[f"{b}.Enabled"] = Param(S, f"dsp/{lo}_maximizer", "bool")
        p[f"Main.{mix}.Enabled"] = Param(S, f"dsp/{lo}_maximizer", "bool")
        p[f"{b}.Threshold"] = Param(D, f"{lo}_mtweak/thrdb", "q88")
        p[f"{b}.Target"] = Param(D, f"{lo}_mtweak/targetdb", "q88")
    return p


PARAMS = build_params()

# Bits of the ducker "key" mask (DuckerBitInput1, DuckerBitInput2, DuckerBitAuxIn, DuckerBitMobileIn)
DUCKER_KEY_BITS = (("Input1", 0), ("Input2", 1), ("AuxIn", 2), ("MobileIn", 3))


class Connect6:
    """CONNECT 6: state reading, parameter writing, level meters."""

    STRUCTS = {"settings": P.Settings, "mixer": P.Mixer, "dsp": P.DspTweaking}

    def __init__(self, node: str | None = None):
        import os
        if os.environ.get("CONNECT6_FAKE"):
            self.usb = P.FakeUSB()
            self.cur = {n: c(self.usb.read(c.MSG)) for n, c in self.STRUCTS.items()}
            self.lock = threading.RLock()
            import json, glob
            presets = glob.glob(os.path.join(os.path.dirname(__file__), "..", "presets", "*default.main.preset"))
            if presets:
                self.apply_preset(json.load(open(presets[0])))
            return
        self.usb = P.Connect6USB(node)
        self.lock = threading.RLock()
        self.cur: dict[str, P.PackedStruct] = {}
        self.refresh()

    def close(self):
        self.usb.close()

    # -- reading ------------------------------------------------------------------------
    def refresh(self) -> None:
        with self.lock:
            for name, cls in self.STRUCTS.items():
                self.cur[name] = cls(self.usb.read(cls.MSG))

    def refresh_struct(self, name: str) -> bool:
        """Re-read a single struct; True if its content changed."""
        with self.lock:
            cls = self.STRUCTS[name]
            new = cls(self.usb.read(cls.MSG))
            changed = bytes(new.raw) != bytes(self.cur[name].raw)
            self.cur[name] = new
            return changed

    def read_levels(self) -> P.Levels:
        with self.lock:
            return P.Levels(self.usb.read(P.LEVELS))

    def read_raw(self, msg: P.MessageDef) -> bytes:
        with self.lock:
            return self.usb.read(msg)

    def version_strings(self) -> list[str]:
        raw = self.read_raw(P.VERSION)
        parts = [s.decode("ascii", "replace") for s in raw.split(b"\0") if len(s) >= 3]
        out: list[str] = []
        for s in parts:
            if s.isprintable() and s not in out:
                out.append(s)
        return out

    # -- parameters --------------------------------------------------------------------
    def get(self, path: str):
        prm = PARAMS[path]
        return prm.decode(self.cur[prm.struct][prm.field])

    def set(self, path: str, value, strict: bool = False) -> None:
        if strict:
            rng = param_range(path)
            if rng and not rng[0] <= float(value) <= rng[1]:
                raise ValueError(f"{path}: {value} outside the official range [{rng[0]}, {rng[1]}] {rng[3]}")
        self.set_many({path: value})

    def set_many(self, values: dict) -> None:
        """Apply several parameters; one USB write per affected struct."""
        with self.lock:
            pending: dict[str, P.PackedStruct] = {}
            for path, value in values.items():
                prm = PARAMS[path]
                st = pending.setdefault(prm.struct, self.cur[prm.struct].copy())
                st[prm.field] = prm.encode(value)
            for name, st in pending.items():
                self.usb.write(st.MSG, bytes(st.raw))
                self.cur[name] = st

    # -- Maximizer knob (0..10), same logic as the official GUI ------------------------------
    def get_maximizer(self, mix: str) -> float:
        lo = "mixA" if mix == "MixerA" else "mixB"
        d = self.cur["dsp"]
        if not self.cur["settings"][f"dsp/{lo}_maximizer"]:
            return 0.0
        diff = (d[f"{lo}_mtweak/targetdb"] - d[f"{lo}_mtweak/thrdb"]) / 256.0
        return min(20.0, max(0.0, diff)) * 10.0 / 20.0

    def set_maximizer(self, mix: str, knob: float) -> None:
        lo = "mixA" if mix == "MixerA" else "mixB"
        knob = min(10.0, max(0.0, float(knob)))
        target = self.cur["dsp"][f"{lo}_mtweak/targetdb"]
        thr = target - int(knob * 20.0 / 10.0 * 256.0)
        self.set_many({
            f"Main.{mix}.Maximizer.Enabled": knob > 0,
            f"Main.{mix}.Maximizer.Threshold": thr / 256.0,
        })

    # -- presets in the official format (*.main.preset, presetVersion 2) ----------------------
    def apply_preset(self, preset: dict) -> list[str]:
        """Apply a Control Center JSON preset. Return the ignored keys."""
        payload = preset.get("payload", preset)
        values: dict[str, object] = {}
        skipped: list[str] = []

        def walk(node, prefix):
            for k, v in node.items():
                path = f"{prefix}.{k}"
                if isinstance(v, dict):
                    walk(v, path)
                elif v is None:
                    continue
                elif path in PARAMS or path in ("Main.MixerA.Volume", "Main.MixerB.Volume"):
                    values[path] = v
                else:
                    skipped.append(path)

        walk(payload, "Main")
        # "MixerX.Volume" = Maximizer knob 0..10 (not stored as such in the hardware)
        maxi = {m: values.pop(f"Main.{m}.Volume") for m in ("MixerA", "MixerB")
                if f"Main.{m}.Volume" in values}
        skipped = [k for k in skipped if not k.endswith(("Calibration",)) and k not in
                   ("Main.MixerA.Volume", "Main.MixerB.Volume")]
        self.set_many(values)
        for m, knob in maxi.items():
            self.set_maximizer(m, knob)
        return skipped

    def export_preset(self, name: str) -> dict:
        root: dict = {}
        for path in PARAMS:
            parts = path.split(".")[1:]
            node = root
            for p_ in parts[:-1]:
                node = node.setdefault(p_, {})
            node[parts[-1]] = self.get(path)
        return {"name": name, "presetVersion": 2, "payload": root}

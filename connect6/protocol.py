"""Transport USB et messages du protocole LEWITT CONNECT 6 (API v1).

Rétro-ingénierie de LEWITT CONTROL CENTER 5.2.2 (backend ``LewittDeviceThesyconMacBackend``) :

* chaque « interface » du firmware est une structure C packée de taille fixe ;
* lecture  : requête de classe UAC2 ``MEM`` (bRequest=0x03), bmRequestType=0xA1 ;
* écriture : même requête, bmRequestType=0x21 ;
* ``wValue  = (version_majeure_API << 8) | id_message``
* ``wIndex  = (0x33 << 8) | numéro_interface`` (entité 0x33 du firmware) ;
* ``wLength = taille de la structure``.

Aucune dépendance : on parle directement à usbfs (/dev/bus/usb) par ioctl, comme le fait libusb.
L'interface DFU (mise à jour firmware) n'est JAMAIS utilisée par ce module.
"""

from __future__ import annotations

import ctypes
import errno
import fcntl
import glob
import os
import struct
from dataclasses import dataclass

from . import layout

VENDOR_ID = 0x29C2
PRODUCT_ID_CONNECT6 = 0x0005

API_MAJOR = 1
ENTITY_ID = 0x33
UAC2_MEM = 0x03
REQ_IN = 0xA1   # classe | interface | device->host
REQ_OUT = 0x21  # classe | interface | host->device


@dataclass(frozen=True)
class MessageDef:
    name: str
    msg_id: int
    size: int
    readable: bool
    writable: bool


# Table extraite des méthodes PackedStructMessage<iface_*>::{messageId,size,isReadable,isWritable}
SETTINGS = MessageDef("settings", 0x00, 0x80, True, True)
STATUS = MessageDef("status", 0x01, 0x40, True, False)
MIXER = MessageDef("mixer", 0x02, 0x80, True, True)
VERSION = MessageDef("version", 0x0A, 0x80, True, False)
DSP_EVENT = MessageDef("dsp_event", 0x0C, 0x40, False, True)
DSP_TWEAKING = MessageDef("dsp_tweaking", 0x0D, 0x100, True, True)
LEVELS = MessageDef("levels", 0x11, 0xC0, True, False)

ALL_MESSAGES = (SETTINGS, STATUS, MIXER, VERSION, DSP_EVENT, DSP_TWEAKING, LEVELS)


# --------------------------------------------------------------------------------------------
# usbfs
# --------------------------------------------------------------------------------------------

class _CtrlTransfer(ctypes.Structure):
    _fields_ = [
        ("bRequestType", ctypes.c_uint8),
        ("bRequest", ctypes.c_uint8),
        ("wValue", ctypes.c_uint16),
        ("wIndex", ctypes.c_uint16),
        ("wLength", ctypes.c_uint16),
        ("timeout", ctypes.c_uint32),
        ("data", ctypes.c_void_p),
    ]


def _IOWR(t: str, nr: int, size: int) -> int:
    return (3 << 30) | (size << 16) | (ord(t) << 8) | nr


USBDEVFS_CONTROL = _IOWR("U", 0, ctypes.sizeof(_CtrlTransfer))


class DeviceNotFound(RuntimeError):
    pass


class DeviceAccessError(RuntimeError):
    pass


class DeviceBusy(DeviceAccessError):
    """L'interface de contrôle est déjà utilisée par un autre programme."""


def find_devices(product_id: int = PRODUCT_ID_CONNECT6) -> list[dict]:
    """Liste les CONNECT 6 branchées via sysfs."""
    found = []
    for d in glob.glob("/sys/bus/usb/devices/*"):
        try:
            vid = int(open(os.path.join(d, "idVendor")).read(), 16)
            pid = int(open(os.path.join(d, "idProduct")).read(), 16)
        except (OSError, ValueError):
            continue
        if vid != VENDOR_ID or pid != product_id:
            continue
        bus = int(open(os.path.join(d, "busnum")).read())
        dev = int(open(os.path.join(d, "devnum")).read())

        def _rd(name: str) -> str:
            try:
                return open(os.path.join(d, name)).read().strip()
            except OSError:
                return ""

        found.append({
            "sysfs": d,
            "node": f"/dev/bus/usb/{bus:03d}/{dev:03d}",
            "serial": _rd("serial"),
            "product": _rd("product"),
            "bcdDevice": _rd("bcdDevice"),
        })
    return found


def _find_controls_interface(sysfs: str) -> int:
    """Numéro de l'interface « CONNECT 6 CONTROLS » (classe vendeur 0xFF/0xF0)."""
    for d in glob.glob(os.path.join(sysfs, "*:*")):
        try:
            cls = int(open(os.path.join(d, "bInterfaceClass")).read(), 16)
            sub = int(open(os.path.join(d, "bInterfaceSubClass")).read(), 16)
            num = int(open(os.path.join(d, "bInterfaceNumber")).read(), 16)
        except (OSError, ValueError):
            continue
        if cls == 0xFF and sub == 0xF0:
            return num
    return 3


class Connect6USB:
    """Accès bas niveau : lecture/écriture de messages bruts."""

    def __init__(self, node: str | None = None, timeout_ms: int = 500):
        devs = find_devices()
        if node is None:
            if not devs:
                raise DeviceNotFound("Aucune LEWITT CONNECT 6 détectée (USB 29c2:0005).")
            info = devs[0]
        else:
            info = next((d for d in devs if d["node"] == node), {"node": node, "sysfs": "", "serial": ""})
        self.info = info
        self.timeout_ms = timeout_ms
        try:
            self.fd = os.open(info["node"], os.O_RDWR)
        except PermissionError as e:
            raise DeviceAccessError(
                f"Accès refusé à {info['node']}. Installez la règle udev "
                "(udev/70-lewitt-connect.rules) puis rebranchez la carte."
            ) from e
        # L'interface audio-control (0) appartient à snd-usb-audio : le noyau refuse les requêtes
        # qui lui sont adressées. Le firmware accepte aussi l'interface CONTROLS (libre) : on
        # essaie d'abord celle-ci, puis 0 en secours.
        ctl = _find_controls_interface(info.get("sysfs", "")) if info.get("sysfs") else 3
        self._iface_candidates = [ctl, 0]
        self.iface = None

    def close(self) -> None:
        if getattr(self, "fd", None) is not None:
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- bas niveau -----------------------------------------------------------------------
    def _ctrl(self, req_type: int, w_value: int, w_index: int, buf: bytearray) -> int:
        cbuf = (ctypes.c_uint8 * max(1, len(buf))).from_buffer(buf) if buf else (ctypes.c_uint8 * 1)()
        xfer = _CtrlTransfer(req_type, UAC2_MEM, w_value, w_index, len(buf), self.timeout_ms,
                             ctypes.addressof(cbuf))
        return fcntl.ioctl(self.fd, USBDEVFS_CONTROL, xfer)

    def _transfer(self, req_type: int, msg: MessageDef, buf: bytearray) -> int:
        w_value = (API_MAJOR << 8) | msg.msg_id
        candidates = [self.iface] if self.iface is not None else self._iface_candidates
        last: Exception | None = None
        for iface in candidates:
            try:
                n = self._ctrl(req_type, w_value, (ENTITY_ID << 8) | iface, buf)
                self.iface = iface
                return n
            except OSError as e:
                last = e
                if e.errno in (errno.EPIPE, errno.EBUSY, errno.EPERM, errno.EACCES) and self.iface is None:
                    continue
                raise
        assert last is not None
        if isinstance(last, OSError) and last.errno == errno.EBUSY:
            raise DeviceBusy("La CONNECT 6 est déjà utilisée par un autre programme "
                             "(Control Center Linux déjà ouvert ?). Fermez-le puis réessayez.") from last
        raise last

    # -- messages -------------------------------------------------------------------------
    def read(self, msg: MessageDef) -> bytes:
        if not msg.readable:
            raise ValueError(f"Le message {msg.name} n'est pas lisible")
        buf = bytearray(msg.size)
        n = self._transfer(REQ_IN, msg, buf)
        return bytes(buf[:n])

    def write(self, msg: MessageDef, data: bytes) -> int:
        if not msg.writable:
            raise ValueError(f"Le message {msg.name} n'est pas inscriptible")
        if len(data) != msg.size:
            raise ValueError(f"{msg.name} : taille {len(data)} != {msg.size}")
        return self._transfer(REQ_OUT, msg, bytearray(data))


# --------------------------------------------------------------------------------------------
# Structures packées
# --------------------------------------------------------------------------------------------

class PackedStruct:
    """Vue nommée sur une structure packée (champs extraits de Meta<iface_*>::info)."""

    FIELDS: list[tuple[str, int, str]] = []
    MSG: MessageDef

    def __init__(self, raw: bytes | None = None):
        self.raw = bytearray(raw if raw is not None else bytes(self.MSG.size))
        if len(self.raw) < self.MSG.size:
            self.raw.extend(bytes(self.MSG.size - len(self.raw)))
        self._index = {n: (o, f) for n, o, f in self.FIELDS}

    def __getitem__(self, name: str) -> int:
        off, fmt = self._index[name]
        return struct.unpack_from("<" + fmt, self.raw, off)[0]

    def __setitem__(self, name: str, value: int) -> None:
        off, fmt = self._index[name]
        struct.pack_into("<" + fmt, self.raw, off, int(value))

    def __contains__(self, name: str) -> bool:
        return name in self._index

    def names(self) -> list[str]:
        return [n for n, _, _ in self.FIELDS]

    def as_dict(self) -> dict[str, int]:
        return {n: self[n] for n in self.names()}

    def copy(self):
        return type(self)(bytes(self.raw))


class Settings(PackedStruct):
    FIELDS = layout.SETTINGS_FIELDS
    MSG = SETTINGS


class Mixer(PackedStruct):
    FIELDS = layout.MIXER_FIELDS
    MSG = MIXER


class DspTweaking(PackedStruct):
    FIELDS = layout.DSP_TWEAKING_FIELDS
    MSG = DSP_TWEAKING


def _levels_fields() -> list[tuple[str, int, str]]:
    """Disposition de iface_levels_t, reconstituée depuis les getters de buildConnect6Tree.

    (offsets dans l'objet Connect6Device - 0x710 ; valeurs int16 en dB * 256)
    """
    f: list[tuple[str, int, str]] = []

    def lv(name: str, off: int):
        f.append((name, off, "h"))

    lv("out/speakers/L", 0x0C); lv("out/speakers/R", 0x0E)
    lv("out/headphone1/L", 0x10); lv("out/headphone1/R", 0x12)
    lv("out/headphone2/L", 0x18); lv("out/headphone2/R", 0x1A)
    lv("out/mobile/L", 0x1C); lv("out/mobile/R", 0x1E)
    for ch, base in ((0, 0x20), (1, 0x24)):
        lv(f"expander/{ch}/in", base); lv(f"expander/{ch}/gain", base + 2)
    for ch, base in ((0, 0x28), (1, 0x2C)):
        lv(f"compressor/{ch}/in", base); lv(f"compressor/{ch}/gain", base + 2)
    for d in range(6):
        lv(f"ducker/{d}/in", 0x30 + 4 * d); lv(f"ducker/{d}/gain", 0x32 + 4 * d)
    lv("maximizer/A/in", 0x48); lv("maximizer/A/gain", 0x4A)
    lv("maximizer/B/in", 0x4C); lv("maximizer/B/gain", 0x4E)
    lv("equalizer/0/in", 0x50); lv("equalizer/0/out", 0x52)
    lv("equalizer/1/in", 0x54); lv("equalizer/1/out", 0x56)
    lv("in/input1", 0x58); lv("in/input2", 0x5A)
    lv("in/aux/L", 0x5C); lv("in/aux/R", 0x5E)
    lv("in/mobile/L", 0x60); lv("in/mobile/R", 0x62)
    lv("loopback/1/L", 0x64); lv("loopback/1/R", 0x66)
    lv("in/out12/L", 0x70); lv("in/out12/R", 0x72)
    lv("in/out34/L", 0x74); lv("in/out34/R", 0x76)
    lv("in/out56/L", 0x78); lv("in/out56/R", 0x7A)
    lv("in/out78/L", 0x7C); lv("in/out78/R", 0x7E)
    f.append(("clip/input1", 0x84, "I"))
    f.append(("clip/input2", 0x88, "I"))
    lv("loopback/2/L", 0x8C); lv("loopback/2/R", 0x8E)
    lv("loopback/3/L", 0x90); lv("loopback/3/R", 0x92)
    return f


class Levels(PackedStruct):
    FIELDS = _levels_fields()
    MSG = LEVELS


class FakeUSB:
    """Carte simulée (CONNECT6_FAKE=1) pour développer/tester l'IHM sans matériel."""

    def __init__(self):
        import math, time
        self._m, self._t = math, time
        self.info = {"node": "fake", "serial": "SIMULATION", "product": "CONNECT 6", "bcdDevice": "22.70"}
        self.iface = 3
        self.mem = {m.msg_id: bytearray(m.size) for m in ALL_MESSAGES}
        self.mem[VERSION.msg_id][:16] = b"FW 2.2.7\0\0\0\0\0\0\0\0"

    def read(self, msg: MessageDef) -> bytes:
        if msg is LEVELS:
            lv = Levels()
            t = self._t.time()
            for i, (n, _o, f) in enumerate(lv.FIELDS):
                if f == "h":
                    lv[n] = int((-30 + 25 * self._m.sin(t * 3 + i)) * 256)
            return bytes(lv.raw)
        return bytes(self.mem[msg.msg_id])

    def write(self, msg: MessageDef, data: bytes) -> int:
        self.mem[msg.msg_id][:] = data
        return len(data)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


def q88_to_float(v: int) -> float:
    return v / 256.0


def float_to_q88(x: float) -> int:
    return int(x * 256.0)

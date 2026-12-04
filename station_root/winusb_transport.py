# SPDX-License-Identifier: MIT
"""Targeted Windows USB transport; no global USB enumeration or driver changes."""

from __future__ import annotations

import ctypes as C
import time
import uuid
from ctypes import wintypes as W

from .usb_transport import Transport

D = C.c_uint32
P = C.c_void_p
H = W.HANDLE
INVALID = C.c_void_p(-1).value
TARGET = "vid_1b8e&pid_c003"
PIPE_TRANSFER_TIMEOUT = 3


class GUID(C.Structure):
    _fields_ = [("data", C.c_ubyte * 16)]


class Interface(C.Structure):
    _fields_ = [("cbSize", D), ("guid", GUID), ("flags", D), ("reserved", C.c_size_t)]


class Setup(C.Structure):
    _pack_ = 1
    _fields_ = [
        ("request_type", C.c_ubyte),
        ("request", C.c_ubyte),
        ("value", C.c_ushort),
        ("index", C.c_ushort),
        ("length", C.c_ushort),
    ]


class PipeInfo(C.Structure):
    _fields_ = [
        ("pipe_type", D),
        ("pipe_id", C.c_ubyte),
        ("max_packet", C.c_ushort),
        ("interval", C.c_ubyte),
    ]


class NativeUSBError(OSError):
    def __init__(self, stage, code):
        self.stage, self.code = stage, code
        super().__init__(code, f"{stage}: Win32 error {code}")


def check(ok, stage):
    if not ok:
        raise NativeUSBError(stage, C.get_last_error())


def registered_guids():
    """Read actual libwdi/WinUSB interface GUIDs, not host-specific constants."""
    import winreg

    result = set()
    root = r"SYSTEM\CurrentControlSet\Enum\USB\VID_1B8E&PID_C003"
    try:
        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root)
    except FileNotFoundError:
        return []
    with key:
        for i in range(winreg.QueryInfoKey(key)[0]):
            try:
                instance = winreg.EnumKey(key, i)
                with winreg.OpenKey(key, instance + r"\Device Parameters") as parameters:
                    values, _ = winreg.QueryValueEx(parameters, "DeviceInterfaceGUIDs")
            except FileNotFoundError:
                continue
            for value in [values] if isinstance(values, str) else values:
                try:
                    result.add(uuid.UUID(value))
                except (ValueError, TypeError):
                    continue
    return sorted(result, key=str)


def prototype(dll, name, result, args):
    function = getattr(dll, name)
    function.restype = result
    function.argtypes = args
    return function


class API:
    def __init__(self):
        kernel = C.WinDLL("kernel32", use_last_error=True)
        setup = C.WinDLL("setupapi", use_last_error=True)
        winusb = C.WinDLL("winusb", use_last_error=True)
        b = W.BOOL
        self.getdev = prototype(setup, "SetupDiGetClassDevsW", H, [C.POINTER(GUID), W.LPCWSTR, H, D])
        self.enum = prototype(setup, "SetupDiEnumDeviceInterfaces", b, [H, P, C.POINTER(GUID), D, C.POINTER(Interface)])
        self.detail = prototype(
            setup, "SetupDiGetDeviceInterfaceDetailW", b, [H, C.POINTER(Interface), P, D, C.POINTER(D), P]
        )
        self.destroy = prototype(setup, "SetupDiDestroyDeviceInfoList", b, [H])
        self.open = prototype(kernel, "CreateFileW", H, [W.LPCWSTR, D, D, P, D, D, H])
        self.close = prototype(kernel, "CloseHandle", b, [H])
        self.init = prototype(winusb, "WinUsb_Initialize", b, [H, C.POINTER(H)])
        self.free = prototype(winusb, "WinUsb_Free", b, [H])
        self.control = prototype(winusb, "WinUsb_ControlTransfer", b, [H, Setup, P, D, C.POINTER(D), P])
        self.read = prototype(winusb, "WinUsb_ReadPipe", b, [H, C.c_ubyte, P, D, C.POINTER(D), P])
        self.write = prototype(winusb, "WinUsb_WritePipe", b, [H, C.c_ubyte, P, D, C.POINTER(D), P])
        self.policy = prototype(winusb, "WinUsb_SetPipePolicy", b, [H, C.c_ubyte, D, D, P])
        self.settings = prototype(winusb, "WinUsb_QueryInterfaceSettings", b, [H, C.c_ubyte, P])
        self.pipe = prototype(winusb, "WinUsb_QueryPipe", b, [H, C.c_ubyte, C.c_ubyte, C.POINTER(PipeInfo)])

    def interfaces(self, guid):
        g = GUID.from_buffer_copy(guid.bytes_le)
        handle = self.getdev(C.byref(g), None, None, 0x12)  # PRESENT | DEVICEINTERFACE
        if handle == INVALID:
            check(False, "SetupDiGetClassDevsW")
        try:
            index = 0
            while True:
                data = Interface()
                data.cbSize = C.sizeof(data)
                if not self.enum(handle, None, C.byref(g), index, C.byref(data)):
                    if C.get_last_error() == 259:
                        break
                    check(False, "SetupDiEnumDeviceInterfaces")
                size = D()
                self.detail(handle, C.byref(data), None, 0, C.byref(size), None)
                if not size.value:
                    check(False, "SetupDiGetDeviceInterfaceDetail size")
                buffer = C.create_string_buffer(size.value)
                C.cast(buffer, C.POINTER(D))[0] = 8 if C.sizeof(P) == 8 else 6
                check(self.detail(handle, C.byref(data), buffer, size, None, None), "SetupDiGetDeviceInterfaceDetail")
                path = C.wstring_at(C.addressof(buffer) + 4)
                if TARGET in path.casefold():
                    yield path
                index += 1
        finally:
            self.destroy(handle)


def device_groups(api, guids):
    """Deduplicate multiple interface GUIDs for the same physical instance."""
    groups = {}
    for guid in guids:
        for path in api.interfaces(guid):
            key = path.rsplit("#", 1)[0].casefold()
            groups.setdefault(key, set()).add(path)
    return [sorted(paths) for paths in groups.values()]


class Endpoint:
    def __init__(self, device, address):
        self.device, self.address = device, address

    def read(self, length, timeout=1000):
        return self.device.read(self.address, length, timeout)

    def write(self, data, timeout=1000):
        return self.device.write(self.address, data, timeout)


class NativeDevice:
    def __init__(self, api, path):
        self.api = api
        self.file = None
        self.usb = H()
        self.timeouts = {}
        handle = api.open(path, 0xC0000000, 3, None, 3, 0x40000000, None)
        if handle == INVALID:
            check(False, "CreateFileW")
        self.file = handle
        try:
            check(api.init(self.file, C.byref(self.usb)), "WinUsb_Initialize")
        except BaseException:
            self.close()
            raise

    def set_timeout(self, endpoint, timeout):
        if self.timeouts.get(endpoint) != timeout:
            value = D(timeout)
            check(self.api.policy(self.usb, endpoint, PIPE_TRANSFER_TIMEOUT, 4, C.byref(value)), "WinUsb_SetPipePolicy")
            self.timeouts[endpoint] = timeout

    def ctrl_transfer(self, typ, req, val, idx, data, timeout=1000):
        incoming = bool(typ & 0x80)
        length = data if incoming else len(data)
        if not isinstance(length, int) or not 0 <= length <= 65535:
            raise ValueError("Invalid USB control-transfer length")
        buffer = C.create_string_buffer(length) if incoming else C.create_string_buffer(data, length)
        done = D()
        self.set_timeout(0, timeout)
        check(
            self.api.control(self.usb, Setup(typ, req, val, idx, length), buffer, length, C.byref(done), None),
            "WinUsb_ControlTransfer",
        )
        if done.value > length or (not incoming and done.value != length):
            raise RuntimeError("Invalid USB control-transfer byte count")
        return buffer.raw[: done.value] if incoming else done.value

    def read(self, endpoint, length, timeout=1000):
        self.set_timeout(endpoint, timeout)
        buffer, done = C.create_string_buffer(length), D()
        check(self.api.read(self.usb, endpoint, buffer, length, C.byref(done), None), "WinUsb_ReadPipe")
        if done.value > length:
            raise RuntimeError("Invalid USB bulk-read byte count")
        return buffer.raw[: done.value]

    def write(self, endpoint, data, timeout=1000):
        self.set_timeout(endpoint, timeout)
        buffer, done = C.create_string_buffer(data, len(data)), D()
        check(self.api.write(self.usb, endpoint, buffer, len(data), C.byref(done), None), "WinUsb_WritePipe")
        return done.value

    def endpoints(self):
        descriptor = (C.c_ubyte * 9)()
        check(self.api.settings(self.usb, 0, descriptor), "WinUsb_QueryInterfaceSettings")
        incoming, outgoing = [], []
        for i in range(descriptor[4]):
            pipe = PipeInfo()
            check(self.api.pipe(self.usb, 0, i, C.byref(pipe)), "WinUsb_QueryPipe")
            if pipe.pipe_type == 2:  # UsbdPipeTypeBulk
                (incoming if pipe.pipe_id & 0x80 else outgoing).append(pipe.pipe_id)
        if incoming != [0x81] or len(outgoing) != 1:
            raise RuntimeError("Unexpected WorldCup bulk endpoint layout")
        return Endpoint(self, incoming[0]), Endpoint(self, outgoing[0])

    def close(self):
        if self.usb.value:
            self.api.free(self.usb)
            self.usb = H()
        if self.file is not None:
            self.api.close(self.file)
            self.file = None


def open_group(api, paths):
    last_error = None
    for path in paths:
        try:
            return NativeDevice(api, path)
        except NativeUSBError as exc:
            last_error = exc
    raise last_error


class NativeTransport(Transport):
    """Reuse the upstream protocol and image validation; replace only USB I/O."""

    @classmethod
    def wait(cls, cancel, log=print, seconds=120):
        api = API()
        deadline = time.monotonic() + seconds
        last_error = None
        guids, refresh = [], 0
        log("Native WinUSB: waiting for 1B8E:C003. Connect the speaker now.")
        while time.monotonic() < deadline:
            if cancel.is_set():
                raise InterruptedError("USB wait cancelled")
            if time.monotonic() >= refresh:
                guids = registered_guids()
                refresh = time.monotonic() + 0.1
            groups = device_groups(api, guids)
            if len(groups) > 1:
                raise RuntimeError("Connect only one Station Mini in WorldCup mode")
            if groups:
                try:
                    return cls.capture_group(api, groups[0], log)
                except NativeUSBError as exc:
                    if str(exc) != last_error:
                        log(str(exc))
                    last_error = str(exc)
            cancel.wait(0.005)
        raise TimeoutError(f"Native WinUSB capture timed out after {seconds}s: {last_error or 'no interface'}")

    @classmethod
    def capture_group(cls, api, paths, log):
        transport = cls(open_group(api, paths))
        try:
            ident = transport.identify()
            transport.validate_identify(ident)
            transport.command("    low_power", timeout=1000)
            log(f"Native WinUSB TPL captured: {ident.hex(' ')}")
            return transport
        except BaseException:
            transport.close()
            raise

    def endpoints(self):
        if self._epin is None:
            self._epin, self._epout = self.device.endpoints()
        return self._epin, self._epout

    def close(self):
        self.device.close()

    def reboot(self):
        try:
            self.device.ctrl_transfer(0x40, 0x34, 0, 2, b"reset\0", timeout=1000)
        except NativeUSBError as exc:
            # Only explicit disconnected/no-such-device codes are expected on reset.
            if exc.code not in (433, 1167):
                raise

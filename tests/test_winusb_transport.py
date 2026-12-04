"""Native transport tests: no physical device or Windows DLLs required."""

import ctypes as C
import threading
import unittest
import uuid
from unittest.mock import Mock, patch

from station_root.winusb_transport import NativeDevice, NativeTransport, device_groups

IDENT = bytes.fromhex("0007001000000000")
PATH = r"\\?\usb#vid_1b8e&pid_c003#station#{guid}"


class NativeTests(unittest.TestCase):
    def make_device(self):
        api = Mock()
        api.open.return_value = 123

        def initialize(handle, out):
            out._obj.value = 456
            return 1

        api.init.side_effect = initialize
        return api, NativeDevice(api, PATH)

    def test_device_groups_deduplicate_guid_aliases(self):
        api = Mock()
        guids = [uuid.uuid4(), uuid.uuid4()]
        api.interfaces.side_effect = [[PATH], [PATH.replace("{guid}", "{other}")]]
        groups = device_groups(api, guids)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]), 2)

    def test_device_groups_keep_distinct_physical_devices(self):
        api = Mock()
        api.interfaces.return_value = [PATH, PATH.replace("#station#", "#second#")]
        self.assertEqual(len(device_groups(api, [uuid.uuid4()])), 2)

    def test_control_transfer_payload_and_length(self):
        api, device = self.make_device()

        def ctrl(handle, setup, buffer, length, done, overlapped):
            if setup.request_type == 0xC0:
                C.memmove(buffer, IDENT, len(IDENT))
            else:
                self.assertEqual(buffer.raw, b"    low_power\0")
            done._obj.value = length
            return 1

        api.control.side_effect = ctrl
        self.assertEqual(device.ctrl_transfer(0xC0, 0x20, 0, 0, 8), IDENT)
        self.assertEqual(device.ctrl_transfer(0x40, 0x34, 0, 2, b"    low_power\0"), 14)
        # Repeated control I/O with identical timeout must not reconfigure the pipe.
        api.policy.assert_called_once()
        device.close()
        device.close()
        api.free.assert_called_once()
        api.close.assert_called_once_with(123)

    def test_short_control_write_is_rejected(self):
        api, device = self.make_device()
        api.control.return_value = 1  # leaves returned length zero
        with self.assertRaises(RuntimeError):
            device.ctrl_transfer(0x40, 0x34, 0, 2, b"test")
        device.close()

    def test_bulk_endpoints_and_variable_timeouts(self):
        api, device = self.make_device()

        def settings(handle, alt, descriptor):
            descriptor[4] = 2
            return 1

        def pipe(handle, alt, index, info):
            info._obj.pipe_type = 2
            info._obj.pipe_id = (0x81, 0x02)[index]
            return 1

        def read(handle, endpoint, buffer, length, done, overlapped):
            self.assertEqual(endpoint, 0x81)
            C.memmove(buffer, b"ok", 2)
            done._obj.value = 2
            return 1

        def write(handle, endpoint, buffer, length, done, overlapped):
            self.assertEqual(endpoint, 0x02)
            self.assertEqual(buffer.raw, b"data")
            done._obj.value = length
            return 1

        api.settings.side_effect = settings
        api.pipe.side_effect = pipe
        api.read.side_effect = read
        api.write.side_effect = write
        epin, epout = device.endpoints()
        self.assertEqual(epin.read(16, 5000), b"ok")
        self.assertEqual(epin.read(16, 60000), b"ok")
        self.assertEqual(epout.write(b"data", 15000), 4)
        self.assertEqual(api.policy.call_count, 3)
        device.close()

    def test_locked_tpl_is_rejected_before_anchor(self):
        device = Mock()
        device.ctrl_transfer.return_value = bytes.fromhex("0007001001000000")
        with (
            patch("station_root.winusb_transport.API"),
            patch("station_root.winusb_transport.registered_guids", return_value=[uuid.uuid4()]),
            patch("station_root.winusb_transport.device_groups", return_value=[[PATH]]),
            patch("station_root.winusb_transport.open_group", return_value=device),
            self.assertRaises(RuntimeError),
        ):
            NativeTransport.wait(threading.Event(), log=lambda _: None, seconds=1)
        device.ctrl_transfer.assert_called_once_with(0xC0, 0x20, 0, 0, 8, timeout=1000)
        device.close.assert_called_once()
        device.read.assert_not_called()

    def test_capture_uses_same_protocol_and_returns_transport(self):
        device = Mock()
        device.ctrl_transfer.side_effect = [IDENT, 14]
        device.read.return_value = b"success\0"
        with (
            patch("station_root.winusb_transport.API"),
            patch("station_root.winusb_transport.registered_guids", return_value=[uuid.uuid4()]),
            patch("station_root.winusb_transport.device_groups", return_value=[[PATH]]),
            patch("station_root.winusb_transport.open_group", return_value=device),
        ):
            transport = NativeTransport.wait(threading.Event(), log=lambda _: None, seconds=1)
        self.assertIs(transport.device, device)
        self.assertEqual(device.ctrl_transfer.call_args_list[1].args[4], b"    low_power\0")
        device.read.assert_called_once_with(0x81, 512, timeout=1000)
        transport.close()

    def test_cancel_before_access(self):
        cancel = threading.Event()
        cancel.set()
        with (
            patch("station_root.winusb_transport.API"),
            patch("station_root.winusb_transport.registered_guids") as registry,
            self.assertRaises(InterruptedError),
        ):
            NativeTransport.wait(cancel, log=lambda _: None)
        registry.assert_not_called()


if __name__ == "__main__":
    unittest.main()

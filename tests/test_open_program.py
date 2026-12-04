"""
Testy open_program() i find_existing_program_window() z atrapami:
żaden program nie jest uruchamiany, żadne okno nie jest aktywowane.
"""
import os
import sys
import types
import unittest
from unittest.mock import MagicMock

from tests.haly_test_support import load_haly


class FakeWindow:
    def __init__(self, title, hwnd):
        self.title = title
        self._hWnd = hwnd


class FakePsutilError(Exception):
    pass


def make_psutil(pid_to_name):
    fake = MagicMock()
    fake.Error = FakePsutilError

    def process(pid):
        if pid not in pid_to_name:
            raise FakePsutilError(pid)
        proc = MagicMock()
        proc.name.return_value = pid_to_name[pid]
        return proc

    fake.Process.side_effect = process
    return fake


class FindExistingWindowTests(unittest.TestCase):
    def setUp(self):
        # hwnd == pid w atrapie win32process
        fake_win32 = types.ModuleType("win32process")
        fake_win32.GetWindowThreadProcessId = lambda hwnd: (0, hwnd)
        self._saved = sys.modules.get("win32process")
        sys.modules["win32process"] = fake_win32
        self.addCleanup(self.restore)

    def restore(self):
        if self._saved is None:
            sys.modules.pop("win32process", None)
        else:
            sys.modules["win32process"] = self._saved

    def find(self, windows, pid_to_name, executable):
        gw = MagicMock()
        gw.getAllWindows.return_value = windows
        ns = load_haly({"find_existing_program_window"}, constant_names=set(),
                       extra_namespace={"gw": gw, "psutil": make_psutil(pid_to_name), "os": os})
        return ns["find_existing_program_window"](executable)

    def test_matches_by_process_not_title(self):
        windows = [FakeWindow("paint.py - HALY - Visual Studio Code", 1),
                   FakeWindow("Bez tytułu - Paint", 2)]
        found = self.find(windows, {1: "Code.exe", 2: "mspaint.exe"}, "mspaint.exe")
        self.assertIs(found, windows[1])

    def test_title_alone_is_not_enough(self):
        windows = [FakeWindow("notatnik.txt - Visual Studio Code", 1)]
        self.assertIsNone(self.find(windows, {1: "Code.exe"}, "notepad.exe"))

    def test_case_insensitive_process_name(self):
        windows = [FakeWindow("Bez tytułu - Notatnik", 5)]
        self.assertIs(self.find(windows, {5: "Notepad.exe"}, "notepad.exe"), windows[0])

    def test_skips_untitled_and_vanished_processes(self):
        windows = [FakeWindow("", 1), FakeWindow("Ghost", 99), FakeWindow("Notatnik", 3)]
        found = self.find(windows, {1: "notepad.exe", 3: "notepad.exe"}, "notepad.exe")
        self.assertIs(found, windows[2])

    def test_lookup_error_returns_none(self):
        gw = MagicMock()
        gw.getAllWindows.side_effect = RuntimeError("no desktop")
        ns = load_haly({"find_existing_program_window"}, constant_names=set(),
                       extra_namespace={"gw": gw, "psutil": make_psutil({}), "os": os})
        self.assertIsNone(ns["find_existing_program_window"]("notepad.exe"))


class OpenProgramTests(unittest.TestCase):
    def load(self, existing_window, activate_ok=True):
        self.subprocess = MagicMock()
        self.subprocess.Popen.return_value.pid = 1234
        ns = load_haly(
            {"open_program", "classify_task_step_result"},
            constant_names={"PROGRAMS"},
            extra_namespace={
                "subprocess": self.subprocess,
                "time": MagicMock(),
                "find_existing_program_window": MagicMock(return_value=existing_window),
                "activate_window": MagicMock(return_value=activate_ok),
                "find_program_path": MagicMock(return_value=r"C:\Windows\notepad.exe"),
                "find_window_by_name": MagicMock(return_value=None),
                "last_program": None,
                "last_pid": None,
            },
        )
        return ns

    def test_already_open_activates_instead_of_launching(self):
        ns = self.load(existing_window=FakeWindow("Notatnik", 1))
        result = ns["open_program"]("notepad")
        self.assertEqual(result, "Aktywowałem notepad (był już otwarty).")
        self.subprocess.Popen.assert_not_called()
        self.assertEqual(ns["last_program"], "notepad")
        status, _ = ns["classify_task_step_result"]("OPEN_PROGRAM:notepad", result)
        self.assertEqual(status, "success")

    def test_not_open_launches_new_process(self):
        ns = self.load(existing_window=None)
        result = ns["open_program"]("notepad")
        self.assertTrue(result.startswith("Uruchomiłem"), result)
        self.subprocess.Popen.assert_called_once()
        self.assertEqual(ns["last_pid"], 1234)

    def test_activation_failure_falls_back_to_launch(self):
        ns = self.load(existing_window=FakeWindow("Notatnik", 1), activate_ok=False)
        result = ns["open_program"]("notepad")
        self.assertTrue(result.startswith("Uruchomiłem"), result)
        self.subprocess.Popen.assert_called_once()

    def test_unknown_program_unchanged(self):
        ns = self.load(existing_window=None)
        self.assertEqual(ns["open_program"]("xyz"), "Nie znam programu: xyz")
        self.subprocess.Popen.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)

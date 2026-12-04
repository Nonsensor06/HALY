"""
Testy routera execute_command(). Wszystkie funkcje desktopowe są zastąpione
atrapami - żadne kliknięcie, klawisz ani program nie jest uruchamiany.
"""
import unittest
from unittest.mock import Mock

from tests.haly_test_support import load_haly

DESKTOP_FUNCTIONS = (
    "click_target", "open_program", "open_website", "focus_window",
    "type_text", "click_mouse", "press_key", "analyze_screen",
)


class CommandRouterTests(unittest.TestCase):
    def setUp(self):
        self.stubs = {name: Mock(return_value=f"<{name}>") for name in DESKTOP_FUNCTIONS}
        self.execute_command = load_haly(
            {"execute_command"}, extra_namespace=self.stubs
        )["execute_command"]

    def routed(self, command):
        """Zwraca (nazwa_funkcji, argumenty) wywołanej atrapy albo None."""
        result = self.execute_command(command)
        called = [(name, stub.call_args.args) for name, stub in self.stubs.items() if stub.called]
        self.assertLessEqual(len(called), 1, f"Wywołano więcej niż jedną akcję: {called}")
        if result is None:
            self.assertEqual(called, [])
            return None
        return called[0] if called else ("<no action>", ())

    def test_each_command_routes_to_its_function(self):
        cases = [
            ("OPEN_PROGRAM:notepad", ("open_program", ("notepad",))),
            ("OPEN_WEBSITE:https://example.com", ("open_website", ("https://example.com",))),
            ("FOCUS_WINDOW:discord", ("focus_window", ("discord",))),
            ("TYPE_TEXT:HALY działa", ("type_text", ("HALY działa",))),
            ("CLICK:10,20", ("click_mouse", ("10", "20"))),
            ("PRESS_KEY:enter", ("press_key", ("enter",))),
            ("CLICK_TARGET:przycisk OK", ("click_target", ("przycisk OK",))),
            ("SCREENSHOT_ANALYZE", ("analyze_screen", ())),
            ("kliknij na ikonę", ("click_target", ("ikonę",))),
        ]
        for command, expected in cases:
            with self.subTest(command=command):
                self.setUp()
                self.assertEqual(self.routed(command), expected)

    def test_command_name_inside_type_text_is_typed_not_executed(self):
        # Regresja B1: wcześniej re.search uruchamiał komendę z wnętrza tekstu.
        for text in (
            "Zobacz OPEN_WEBSITE:https://example.com",
            "instrukcja: open_program: steam",
            "a FOCUS_WINDOW:discord",
            "naciśnij PRESS_KEY:enter",
        ):
            with self.subTest(text=text):
                self.setUp()
                self.assertEqual(self.routed(f"TYPE_TEXT:{text}"), ("type_text", (text,)))

    def test_command_name_mid_sentence_is_not_a_direct_command(self):
        for sentence in (
            "jak działa komenda OPEN_PROGRAM: notepad?",
            "Napisz mi coś o TYPE_TEXT: i jak to działa",
            "co robi CLICK:10,20 w HALY",
        ):
            with self.subTest(sentence=sentence):
                self.setUp()
                self.assertIsNone(self.routed(sentence))

    def test_trailing_garbage_after_strict_commands_is_rejected(self):
        for command in ("OPEN_WEBSITE:https://a.pl extra", "CLICK:1,2 x"):
            with self.subTest(command=command):
                self.setUp()
                self.assertIsNone(self.routed(command))

    def test_case_whitespace_and_code_fences_are_tolerated(self):
        for command in ("  open_program : notepad", "```OPEN_PROGRAM:notepad```"):
            with self.subTest(command=command):
                self.setUp()
                self.assertEqual(self.routed(command), ("open_program", ("notepad",)))

    def test_plain_text_returns_none(self):
        self.assertIsNone(self.routed("cześć, jak się masz?"))


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""
Testy kolejkowania poleceń w jednej linii ("a; b; c") i wykrywania
nieudanych komend bezpośrednich (Fail Fast dla kolejki).
"""
import unittest

from tests.haly_test_support import load_haly

NS = load_haly(
    {"split_queued_input", "direct_command_failed", "classify_task_step_result"},
    constant_names={"COMMAND_PATTERN_BODY", "ALLOWED_KEYS", "QUEUE_SEPARATOR"},
)
split_queued_input = NS["split_queued_input"]
direct_command_failed = NS["direct_command_failed"]


class SplitQueuedInputTests(unittest.TestCase):
    def test_single_command_stays_single(self):
        self.assertEqual(split_queued_input("otwórz notatnik"), ["otwórz notatnik"])

    def test_semicolon_splits_in_order(self):
        self.assertEqual(
            split_queued_input("otwórz notatnik; kliknij menu Plik ;co to jest przycisk Start?"),
            ["otwórz notatnik", "kliknij menu Plik", "co to jest przycisk Start?"],
        )

    def test_comma_does_not_split(self):
        line = "wpisz Ala, ma kota, i psa"
        self.assertEqual(split_queued_input(line), [line])

    def test_empty_parts_are_dropped(self):
        self.assertEqual(split_queued_input(" ; a ;; ; b ; "), ["a", "b"])

    def test_empty_or_invalid_input(self):
        for value in ("", "   ", ";;", None, 5):
            with self.subTest(value=value):
                self.assertEqual(split_queued_input(value), [])


class DirectCommandFailedTests(unittest.TestCase):
    def test_successful_direct_commands(self):
        cases = [
            ("OPEN_PROGRAM:notepad", "Uruchomiłem notepad."),
            ("  press_key:enter", "Nacisnąłem enter."),
            ("CLICK_TARGET:menu Plik", "Kliknąłem cel „menu Plik” w punkcie (1, 2)."),
            ("kliknij menu Plik", "Kliknąłem cel „menu Plik” w punkcie (1, 2)."),
            ("Kliknij na ikonę", "Kliknąłem cel „ikonę” w punkcie (1, 2)."),
        ]
        for user_input, result in cases:
            with self.subTest(user_input=user_input):
                self.assertFalse(direct_command_failed(user_input, result))

    def test_failed_direct_commands(self):
        cases = [
            ("OPEN_PROGRAM:xyz", "Nie znam programu: xyz"),
            ("PRESS_KEY:f4", "Klawisz f4 nie jest dostępny."),
            ("kliknij menu Plik", "Nie klikam: etap 1 nie zwrócił poprawnego bbox_2d."),
            ("kliknij", "Podaj opis celu do kliknięcia."),
            ("TYPE_TEXT:abc", None),
        ]
        for user_input, result in cases:
            with self.subTest(user_input=user_input):
                self.assertTrue(direct_command_failed(user_input, result))


if __name__ == "__main__":
    unittest.main(verbosity=2)

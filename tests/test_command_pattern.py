import unittest

from tests.haly_test_support import load_haly


extract_task_plan = load_haly({"extract_task_plan"})["extract_task_plan"]


class CommandPatternTests(unittest.TestCase):
    def check_case(self, answer, expected):
        self.assertEqual(
            [step["command"] for step in extract_task_plan(answer)],
            expected,
        )

    def test_single_command(self):
        self.check_case("OPEN_PROGRAM:chrome", ["OPEN_PROGRAM:chrome"])

    def test_multiple_commands_preserve_order(self):
        self.check_case(
            "OPEN_PROGRAM:chrome\nPRESS_KEY:enter\nTYPE_TEXT:gotowe",
            ["OPEN_PROGRAM:chrome", "PRESS_KEY:enter", "TYPE_TEXT:gotowe"],
        )

    def test_click_target(self):
        self.check_case("CLICK_TARGET:ikona Discord", ["CLICK_TARGET:ikona Discord"])

    def test_plain_text_has_no_commands(self):
        self.check_case("Zwykła odpowiedź bez komend.", [])

    def test_type_text_preserves_polish_and_colon(self):
        command = "TYPE_TEXT: Zażółć gęślą jaźń: już teraz"
        self.check_case(command, [command])

    def test_empty_input_has_no_commands(self):
        self.check_case("", [])

    def test_conditional_command_is_extracted_without_condition_prefix(self):
        steps = extract_task_plan(
            "IF_STEP_1_STATUS=success :: TYPE_TEXT:HALY działa"
        )
        self.assertEqual(steps[0]["command"], "TYPE_TEXT:HALY działa")
        self.assertEqual(steps[0]["condition"], {"step": 1, "status": "success"})


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""
Testy bramki potwierdzenia dla planów zawierających kliknięcia.
"""
import unittest

from tests.haly_test_support import load_haly

NS = load_haly(
    {"plan_requires_confirmation", "is_explicit_approval", "describe_plan_step",
     "classify_confirmation_answer", "extract_task_plan"},
    constant_names={"COMMAND_PATTERN_BODY", "ALLOWED_KEYS", "CONFIRM_REQUIRED_COMMANDS"},
)
plan_requires_confirmation = NS["plan_requires_confirmation"]
is_explicit_approval = NS["is_explicit_approval"]
describe_plan_step = NS["describe_plan_step"]
extract_task_plan = NS["extract_task_plan"]
classify_confirmation_answer = NS["classify_confirmation_answer"]


class PlanConfirmationTests(unittest.TestCase):
    def test_plans_with_clicks_require_confirmation(self):
        for answer in (
            "CLICK_TARGET:menu Plik",
            "click_target : przycisk Start",
            "CLICK:10,20",
            "OPEN_PROGRAM:notepad\nIF_STEP_1_STATUS=success :: CLICK_TARGET:menu Edytuj",
        ):
            with self.subTest(answer=answer):
                plan = extract_task_plan(answer)
                self.assertTrue(plan)
                self.assertTrue(plan_requires_confirmation(plan))

    def test_plans_without_clicks_do_not_require_confirmation(self):
        plan = extract_task_plan(
            "OPEN_PROGRAM:notepad\nTYPE_TEXT:kliknij przycisk OK\nPRESS_KEY:enter"
        )
        self.assertEqual(len(plan), 3)
        self.assertFalse(plan_requires_confirmation(plan))

    def test_empty_plan_does_not_require_confirmation(self):
        self.assertFalse(plan_requires_confirmation([]))

    def test_malformed_step_requires_confirmation(self):
        for step in ({"command": None}, {"no_command": 1}, 42, None):
            with self.subTest(step=step):
                self.assertTrue(plan_requires_confirmation([step]))

    def test_only_exact_tak_is_approval(self):
        for answer in ("tak", "TAK", "  Tak  "):
            with self.subTest(answer=answer):
                self.assertTrue(is_explicit_approval(answer))

    def test_everything_else_is_refusal(self):
        for answer in ("", "   ", "t", "y", "yes", "ok", "tak!", "tak, ale", "nie wiem",
                       "nie", "takk", None, 1, True):
            with self.subTest(answer=answer):
                self.assertFalse(is_explicit_approval(answer))

    def test_confirmation_answer_classification(self):
        cases = {
            "approve": ("tak", " TAK "),
            "reject": ("", "   ", "nie", "NIE", "anuluj", None, 1),
            "new_input": ("co to jest przycisk Start?", "t", "ok", "tak!", "takk",
                          "otwórz kalkulator"),
        }
        for expected, answers in cases.items():
            for answer in answers:
                with self.subTest(answer=answer):
                    self.assertEqual(classify_confirmation_answer(answer), expected)

    def test_describe_step_shows_condition(self):
        plan = extract_task_plan(
            "OPEN_PROGRAM:notepad\nIF_STEP_1_STATUS=success :: CLICK_TARGET:menu Edytuj"
        )
        self.assertEqual(describe_plan_step(plan[0]), "OPEN_PROGRAM:notepad")
        self.assertEqual(
            describe_plan_step(plan[1]),
            "(jeśli krok 1 się udał) CLICK_TARGET:menu Edytuj",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

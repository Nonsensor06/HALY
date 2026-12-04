"""
Testy v4.3 - generowanie planu naprawczego. Model jest atrapą;
żadna komenda nie jest wykonywana.
"""
import copy
import json
import unittest
from unittest.mock import Mock

from tests.haly_test_support import load_haly

NS = load_haly(
    {"parse_recovery_response", "generate_recovery_plan", "build_recovery_messages",
     "describe_recovery_plan", "describe_plan_step", "summarize_report_for_model",
     "diagnose_task_failure", "build_recovery_diagnosis", "validate_recovery_plan",
     "is_user_provided_text"},
    constant_names={"COMMAND_PATTERN_BODY", "ALLOWED_KEYS", "RECOVERY_PROMPT",
                    "MAX_RECOVERY_STEPS", "LLM_OPTIONS", "MODEL", "PROGRAMS"},
)
parse = NS["parse_recovery_response"]
generate = NS["generate_recovery_plan"]


def failed_report(command="OPEN_PROGRAM:discord",
                  message="Nie znalazłem pliku wykonywalnego programu: discord"):
    return {"status": "failed", "steps": [
        {"step": 1, "command": "PRESS_KEY:enter", "status": "success",
         "result": "Nacisnąłem enter.", "message": "Nacisnąłem enter."},
        {"step": 2, "command": command, "status": "failed",
         "result": message, "message": message},
        {"step": 3, "command": "TYPE_TEXT:cześć", "status": "skipped",
         "result": None, "message": "Pominięto z powodu wcześniejszego błędu."},
    ]}


def fake_chat(content):
    return Mock(return_value={"message": {"content": content}})


def steps_json(*steps):
    return json.dumps({"steps": [
        {"command": c, "condition": cond, "purpose": "cel"} for c, cond in steps
    ]})


class ParseRecoveryResponseTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(len(parse(steps_json(("OPEN_WEBSITE:https://discord.com/app", None)))), 1)

    def test_code_fence_is_tolerated(self):
        text = "```json\n" + steps_json(("SCREENSHOT_ANALYZE", None)) + "\n```"
        self.assertEqual(len(parse(text)), 1)

    def test_empty_steps(self):
        self.assertEqual(parse('{"steps": []}'), [])

    def test_rejects_malformed(self):
        for text in ("", "nie wiem", "[]", '{"steps": "x"}', '{"steps": [], "run": true}',
                     '{"plan": []}', None, 5,
                     json.dumps({"steps": [{"command": "PRESS_KEY:tab"}] * 6})):
            with self.subTest(text=text):
                self.assertIsNone(parse(text))


class GenerateRecoveryPlanTests(unittest.TestCase):
    def test_valid_proposal(self):
        chat = fake_chat(steps_json(
            ("OPEN_WEBSITE:https://discord.com/app", None),
            ("TYPE_TEXT:cześć", {"step": 1, "status": "success"}),
        ))
        result = generate("napisz na discordzie cześć", failed_report(), "[STAN]", chat)
        self.assertEqual(result["status"], "proposed", result["errors"])
        self.assertEqual(result["plan"]["source_failure_step"], 2)
        self.assertEqual(result["plan"]["diagnosis"]["category"], "program_not_found")
        self.assertEqual(len(result["plan"]["steps"]), 2)
        kwargs = chat.call_args.kwargs
        self.assertEqual(kwargs["format"], "json")
        self.assertIn("napisz na discordzie cześć", kwargs["messages"][1]["content"])

    def test_not_recoverable_does_not_call_model(self):
        chat = fake_chat("{}")
        report = failed_report(message="Wyjątek podczas wykonania: RuntimeError: x")
        result = generate("x", report, "[STAN]", chat)
        self.assertEqual(result["status"], "not_recoverable")
        chat.assert_not_called()

    def test_no_idea(self):
        result = generate("x", failed_report(), "[STAN]", fake_chat('{"steps": []}'))
        self.assertEqual(result["status"], "no_idea")
        self.assertIsNone(result["plan"])

    def test_invalid_json(self):
        result = generate("x", failed_report(), "[STAN]", fake_chat("Spróbuj otworzyć stronę."))
        self.assertEqual(result["status"], "invalid")
        self.assertIsNone(result["plan"])

    def test_validator_rejections(self):
        cases = {
            "repeat_failed": steps_json(("open_program: Discord", None)),
            "repeat_success": steps_json(("PRESS_KEY:enter", None)),
            "unsupported": steps_json(("RUN_SHELL:del *", None)),
            "bad_key": steps_json(("PRESS_KEY:f4", None)),
            "future_condition": steps_json(("OPEN_WEBSITE:https://discord.com", {"step": 2, "status": "success"}),
                                           ("SCREENSHOT_ANALYZE", None)),
        }
        for name, content in cases.items():
            with self.subTest(case=name):
                result = generate("x", failed_report(), "[STAN]", fake_chat(content))
                self.assertEqual(result["status"], "invalid")
                self.assertIsNone(result["plan"])
                self.assertTrue(result["errors"])

    def test_unknown_program_is_rejected(self):
        result = generate("otwórz worda", failed_report(), "[STAN]",
                          fake_chat(steps_json(("OPEN_PROGRAM:winword", None))))
        self.assertEqual(result["status"], "invalid")
        self.assertIn("winword", result["errors"][0])

    def test_known_program_is_accepted(self):
        result = generate("x", failed_report(), "[STAN]",
                          fake_chat(steps_json(("OPEN_PROGRAM: Edge", None))))
        self.assertEqual(result["status"], "proposed", result["errors"])

    def test_skipped_step_may_be_proposed_again(self):
        content = steps_json(("OPEN_WEBSITE:https://discord.com/app", None),
                             ("TYPE_TEXT:cześć", {"step": 1, "status": "success"}))
        self.assertEqual(generate("x", failed_report(), "[STAN]", fake_chat(content))["status"], "proposed")

    def test_retry_of_failed_type_text_after_opening_notepad(self):
        report = {"status": "failed", "steps": [
            {"step": 1, "command": "TYPE_TEXT:ala ma kota", "status": "failed",
             "result": "Nie znalazłem okna do pisania.",
             "message": "Nie znalazłem okna do pisania."},
        ]}
        content = steps_json(("OPEN_PROGRAM:notepad", None),
                             ("TYPE_TEXT:ala ma kota", {"step": 1, "status": "success"}))
        diagnosis = NS["diagnose_task_failure"](report)
        result = generate("wpisz ala ma kota", report, "[STAN]", fake_chat(content))
        if diagnosis["recoverable"]:
            self.assertEqual(result["status"], "proposed", result["errors"])
        else:
            self.assertEqual(result["status"], "not_recoverable")

    def test_invented_text_is_rejected(self):
        content = steps_json(("OPEN_WEBSITE:https://discord.com/app", None),
                             ("TYPE_TEXT:otwórz plik", {"step": 1, "status": "success"}))
        result = generate("napisz na discordzie cześć", failed_report(), "[STAN]", fake_chat(content))
        self.assertEqual(result["status"], "invalid")
        self.assertIsNone(result["plan"])
        self.assertIn("otwórz plik", result["errors"][0])

    def test_text_from_user_request_is_accepted(self):
        content = steps_json(("OPEN_WEBSITE:https://discord.com/app", None),
                             ("TYPE_TEXT:Dzień  Dobry", {"step": 1, "status": "success"}))
        result = generate("napisz na discordzie dzień dobry", failed_report(), "[STAN]",
                          fake_chat(content))
        self.assertEqual(result["status"], "proposed", result["errors"])

    def test_is_user_provided_text(self):
        check = NS["is_user_provided_text"]
        report = failed_report()
        self.assertTrue(check("OPEN_PROGRAM:notepad", "x", report))
        self.assertTrue(check("TYPE_TEXT: CZEŚĆ ", "x", report))
        self.assertTrue(check("type_text:ala ma", "wpisz ala ma kota", report))
        self.assertFalse(check("TYPE_TEXT:hasło123", "wpisz ala ma kota", report))
        self.assertFalse(check("TYPE_TEXT:   ", "x", report))
        self.assertFalse(check("TYPE_TEXT:abc", "x", {"steps": "bad"}))

    def test_model_error(self):
        chat = Mock(side_effect=ConnectionError("ollama down"))
        result = generate("x", failed_report(), "[STAN]", chat)
        self.assertEqual(result["status"], "error")
        self.assertIn("ollama down", result["errors"][0])

    def test_never_executes_and_does_not_modify_report(self):
        report = failed_report()
        original = copy.deepcopy(report)
        execute = Mock()
        NS["execute_command"] = execute
        NS["execute_task_plan"] = execute
        try:
            generate("x", report, "[STAN]", fake_chat(steps_json(("SCREENSHOT_ANALYZE", None))))
        finally:
            del NS["execute_command"], NS["execute_task_plan"]
        execute.assert_not_called()
        self.assertEqual(report, original)

    def test_describe_plan(self):
        result = generate("x", failed_report(), "[STAN]", fake_chat(steps_json(
            ("OPEN_WEBSITE:https://discord.com/app", None),
            ("TYPE_TEXT:cześć", {"step": 1, "status": "success"}),
        )))
        lines = NS["describe_recovery_plan"](result["plan"])
        self.assertEqual(lines[0], "   1. OPEN_WEBSITE:https://discord.com/app  - cel")
        self.assertIn("(jeśli krok 1 się udał) TYPE_TEXT:cześć", lines[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)

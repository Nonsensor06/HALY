import copy
import unittest
from unittest.mock import Mock, patch

from tests.haly_test_support import load_haly


PLANNER = load_haly({
    "extract_task_plan",
    "classify_task_step_result",
    "execute_task_plan",
    "diagnose_task_failure",
    "build_recovery_diagnosis",
    "validate_recovery_plan",
})
extract_task_plan = PLANNER["extract_task_plan"]
execute_task_plan = PLANNER["execute_task_plan"]
diagnose_task_failure = PLANNER["diagnose_task_failure"]
build_recovery_diagnosis = PLANNER["build_recovery_diagnosis"]
validate_recovery_plan = PLANNER["validate_recovery_plan"]


def success_result(command):
    if command.startswith("OPEN_PROGRAM"):
        return "Uruchomiłem Chrome."
    if command.startswith("OPEN_WEBSITE"):
        return "Otworzyłem stronę."
    if command.startswith("FOCUS_WINDOW"):
        return "Aktywowałem Chrome."
    if command.startswith("TYPE_TEXT"):
        return "Tekst został wpisany."
    if command.startswith("CLICK_TARGET"):
        return "Kliknąłem cel „ikona”."
    if command.startswith("CLICK"):
        return "Kliknąłem w punkt (1, 2)."
    if command.startswith("PRESS_KEY"):
        return "Nacisnąłem enter."
    return "Analiza ekranu zakończona."


class TaskPlannerTests(unittest.TestCase):
    def run_plan(self, commands, side_effect, progress_callback=None):
        mock_execute = Mock(side_effect=side_effect)
        with patch.dict(PLANNER, {"execute_command": mock_execute}):
            report = execute_task_plan(commands, progress_callback)
        return report, mock_execute

    def make_recovery_plan(self):
        return {
            "version": 1,
            "source_failure_step": 2,
            "diagnosis": {
                "category": "window_not_found",
                "recoverable": True,
                "confidence": 0.95,
                "original_result": "Nie znalazłem otwartego okna Discord.",
                "message": "Okno Discord nie jest dostępne.",
            },
            "steps": [
                {
                    "command": "OPEN_PROGRAM:discord",
                    "condition": None,
                    "purpose": "Uruchomienie aplikacji.",
                },
                {
                    "command": "CLICK_TARGET:ikona ustawień",
                    "condition": {"step": 1, "status": "success"},
                    "purpose": "Odnalezienie ustawień.",
                },
            ],
        }

    def make_source_report(self):
        return {
            "status": "failed",
            "steps": [
                {"step": 1, "command": "PRESS_KEY:enter", "status": "success",
                 "result": "Nacisnąłem enter.", "message": "Nacisnąłem enter."},
                {"step": 2, "command": "FOCUS_WINDOW:discord", "status": "failed",
                 "result": "Nie znalazłem otwartego okna Discord.",
                 "message": "Nie znalazłem otwartego okna Discord."},
            ],
        }

    def validate_recovery(self, plan, report):
        execute_mock = Mock()
        plan_mock = Mock()
        with patch.dict(PLANNER, {
            "execute_command": execute_mock,
            "execute_task_plan": plan_mock,
        }):
            result = validate_recovery_plan(plan, report)
        execute_mock.assert_not_called()
        plan_mock.assert_not_called()
        return result

    def test_extracts_one_ordinary_command(self):
        self.assertEqual(
            extract_task_plan("OPEN_PROGRAM:chrome"),
            [{"command": "OPEN_PROGRAM:chrome", "condition": None, "valid": True}],
        )

    def test_extracts_multiple_ordinary_commands_in_order(self):
        plan = extract_task_plan(
            "OPEN_PROGRAM:chrome\nPRESS_KEY:enter\nTYPE_TEXT:gotowe"
        )
        self.assertEqual(
            [step["command"] for step in plan],
            ["OPEN_PROGRAM:chrome", "PRESS_KEY:enter", "TYPE_TEXT:gotowe"],
        )
        self.assertTrue(all(step["condition"] is None for step in plan))

    def test_parses_conditional_command(self):
        plan = extract_task_plan(
            "IF_STEP_1_STATUS=success :: TYPE_TEXT:HALY działa"
        )
        self.assertEqual(plan, [{
            "command": "TYPE_TEXT:HALY działa",
            "condition": {"step": 1, "status": "success"},
            "valid": True,
        }])

    def test_satisfied_condition_executes_clean_command(self):
        commands = extract_task_plan(
            "OPEN_PROGRAM:chrome\n"
            "IF_STEP_1_STATUS=success :: TYPE_TEXT:HALY działa"
        )
        report, mock = self.run_plan(
            commands,
            [success_result("OPEN_PROGRAM:chrome"), "Tekst został wpisany."],
        )
        self.assertEqual([step["status"] for step in report["steps"]], ["success", "success"])
        self.assertEqual(
            [call.args[0] for call in mock.call_args_list],
            ["OPEN_PROGRAM:chrome", "TYPE_TEXT:HALY działa"],
        )

    def test_unsatisfied_condition_skips_without_fail_fast(self):
        commands = extract_task_plan(
            "OPEN_PROGRAM:chrome\n"
            "IF_STEP_0_STATUS=success :: TYPE_TEXT:warunkowo\n"
            "PRESS_KEY:enter"
        )
        report, mock = self.run_plan(
            commands,
            [success_result("OPEN_PROGRAM:chrome"), success_result("PRESS_KEY:enter")],
        )
        self.assertEqual(
            [step["status"] for step in report["steps"]],
            ["success", "skipped", "success"],
        )
        self.assertEqual(report["steps"][1]["skip_reason"], "condition_not_met")
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(report["status"], "success")

    def test_nonexistent_prior_reference_is_condition_not_met(self):
        commands = extract_task_plan("IF_STEP_0_STATUS=success :: PRESS_KEY:enter")
        report, mock = self.run_plan(commands, [])
        self.assertEqual(report["steps"][0]["status"], "skipped")
        self.assertEqual(report["steps"][0]["skip_reason"], "condition_not_met")
        mock.assert_not_called()

    def test_reference_to_unexecuted_prior_step_is_condition_not_met(self):
        commands = extract_task_plan(
            "IF_STEP_0_STATUS=success :: TYPE_TEXT:first\n"
            "IF_STEP_1_STATUS=success :: TYPE_TEXT:second\n"
            "PRESS_KEY:enter"
        )
        report, mock = self.run_plan(commands, [success_result("PRESS_KEY:enter")])
        self.assertEqual(
            [step["status"] for step in report["steps"]],
            ["skipped", "skipped", "success"],
        )
        self.assertEqual(report["steps"][1]["skip_reason"], "condition_not_met")
        self.assertEqual(mock.call_count, 1)

    def test_future_reference_is_invalid_condition(self):
        commands = extract_task_plan(
            "OPEN_PROGRAM:chrome\n"
            "IF_STEP_2_STATUS=success :: PRESS_KEY:enter\n"
            "TYPE_TEXT:later"
        )
        report, mock = self.run_plan(commands, [success_result("OPEN_PROGRAM:chrome")])
        self.assertEqual(report["steps"][1]["status"], "failed")
        self.assertEqual(report["steps"][1]["skip_reason"], "invalid_condition")
        self.assertEqual(report["steps"][2]["skip_reason"], "fail_fast")
        self.assertEqual(mock.call_count, 1)

    def test_invalid_condition_syntax_never_executes_command(self):
        commands = extract_task_plan(
            "IF_STEP_1_STATUS=failure :: PRESS_KEY:enter"
        )
        report, mock = self.run_plan(commands, [])
        self.assertEqual(report["steps"][0]["status"], "failed")
        self.assertEqual(report["steps"][0]["skip_reason"], "invalid_condition")
        mock.assert_not_called()

    def test_fail_fast_skips_remaining_steps(self):
        commands = extract_task_plan(
            "OPEN_PROGRAM:missing\nPRESS_KEY:enter\nTYPE_TEXT:later"
        )
        report, mock = self.run_plan(commands, ["Nie znam programu: missing"])
        self.assertEqual([step["status"] for step in report["steps"]], ["failed", "skipped", "skipped"])
        self.assertEqual([step["skip_reason"] for step in report["steps"][1:]], ["fail_fast", "fail_fast"])
        self.assertEqual(mock.call_count, 1)

    def test_invalid_step_is_never_executed(self):
        report, mock = self.run_plan(["NOT_A_COMMAND"], [])
        self.assertEqual(report["steps"][0]["status"], "failed")
        mock.assert_not_called()

    def test_empty_plan_has_zero_counts(self):
        report, mock = self.run_plan([], [])
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["total_steps"], 0)
        self.assertEqual(report["executed_steps"], 0)
        self.assertEqual(report["successful_steps"], 0)
        self.assertEqual(report["failed_steps"], 0)
        self.assertEqual(report["skipped_steps"], 0)
        mock.assert_not_called()

    def test_counters_include_conditional_skip(self):
        commands = extract_task_plan(
            "OPEN_PROGRAM:chrome\n"
            "IF_STEP_0_STATUS=success :: TYPE_TEXT:conditional\n"
            "PRESS_KEY:enter"
        )
        report, mock = self.run_plan(
            commands,
            [success_result("OPEN_PROGRAM:chrome"), success_result("PRESS_KEY:enter")],
        )
        self.assertEqual(report["total_steps"], 3)
        self.assertEqual(report["executed_steps"], 2)
        self.assertEqual(report["successful_steps"], 2)
        self.assertEqual(report["failed_steps"], 0)
        self.assertEqual(report["skipped_steps"], 1)
        self.assertEqual(mock.call_count, 2)

    def test_plain_text_returns_empty_plan(self):
        self.assertEqual(extract_task_plan("Zwykła odpowiedź."), [])

    def test_type_text_preserves_polish_and_colon(self):
        command = "TYPE_TEXT: Zażółć gęślą jaźń: już teraz"
        plan = extract_task_plan(command)
        self.assertEqual(plan[0]["command"], command)

    def test_started_callback_exception_does_not_stop_execution(self):
        command = "PRESS_KEY:enter"

        def callback(step, event):
            if event == "started":
                raise RuntimeError("callback failed")

        report, mock = self.run_plan([command], [success_result(command)], callback)
        self.assertEqual(report["steps"][0]["status"], "success")
        self.assertEqual(mock.call_count, 1)

    def test_completed_callback_exception_still_returns_report(self):
        command = "PRESS_KEY:enter"

        def callback(step, event):
            if event == "completed":
                raise RuntimeError("callback failed")

        report, _ = self.run_plan([command], [success_result(command)], callback)
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["steps"][0]["status"], "success")

    def test_callback_exception_does_not_change_counters_or_fail_fast(self):
        commands = ["OPEN_PROGRAM:missing", "PRESS_KEY:enter", "TYPE_TEXT:later"]

        def callback(step, event):
            raise RuntimeError("callback failed")

        report, mock = self.run_plan(commands, ["Nie znam programu: missing"], callback)
        self.assertEqual(report["executed_steps"], 1)
        self.assertEqual(report["failed_steps"], 1)
        self.assertEqual(report["skipped_steps"], 2)
        self.assertEqual(mock.call_count, 1)

    def test_diagnoses_each_known_category(self):
        cases = [
            ("Nie znam programu: Discord", "program_not_found", True),
            ("Nie udało się uruchomić Discord: denied", "program_launch_error", True),
            ("Nie znalazłem otwartego okna Discord.", "window_not_found", True),
            ("Nieprawidłowy adres strony.", "invalid_argument", True),
            ("Błąd kliknięcia: target unavailable", "ui_interaction_error", True),
            ("Wyjątek podczas wykonania: RuntimeError: device", "execution_exception", False),
        ]
        for message, expected_category, expected_recoverable in cases:
            with self.subTest(category=expected_category):
                result = diagnose_task_failure({
                    "steps": [{
                        "step": 2,
                        "status": "failed",
                        "result": message,
                        "message": message,
                    }]
                })
                self.assertEqual(result["category"], expected_category)
                self.assertIs(result["recoverable"], expected_recoverable)
                self.assertEqual(result["failed_step"], 2)

    def test_unknown_error_is_not_recoverable(self):
        result = diagnose_task_failure({
            "steps": [{"step": 1, "status": "failed", "result": "opaque", "message": "opaque"}]
        })
        self.assertEqual(result["category"], "unknown_error")
        self.assertFalse(result["recoverable"])

    def test_report_without_failed_step_is_unknown(self):
        for report in (
            {"steps": [{"step": 1, "status": "success", "result": "ok", "message": "ok"}]},
            {"steps": []},
        ):
            with self.subTest(report=report):
                result = diagnose_task_failure(report)
                self.assertEqual(result["category"], "unknown_error")
                self.assertIsNone(result["failed_step"])

    def test_invalid_report_format_is_unknown(self):
        for report in (None, [], {}, {"steps": "invalid"}, {"steps": [None]}):
            with self.subTest(report=report):
                result = diagnose_task_failure(report)
                self.assertEqual(result["category"], "unknown_error")
                self.assertFalse(result["recoverable"])

    def test_preserves_original_result_and_message(self):
        original_result = "Nie znalazłem otwartego okna Discord."
        original_message = "Nie znalazłem otwartego okna Discord."
        report = {"steps": [{
            "step": 3,
            "status": "failed",
            "result": original_result,
            "message": original_message,
        }]}
        diagnosis = diagnose_task_failure(report)
        self.assertEqual(diagnosis["original_result"], original_result)
        self.assertEqual(diagnosis["original_message"], original_message)

    def test_diagnosis_does_not_modify_report(self):
        import copy

        report = {"steps": [{
            "step": 1,
            "status": "failed",
            "result": "Błąd kliknięcia: target unavailable",
            "message": "Błąd kliknięcia: target unavailable",
        }]}
        original = copy.deepcopy(report)
        diagnose_task_failure(report)
        self.assertEqual(report, original)

    def test_blad_prefix_for_press_key_is_execution_exception(self):
        result_text = "Błąd: urządzenie wejściowe niedostępne"
        message_text = "Błąd: urządzenie wejściowe niedostępne"
        diagnosis = diagnose_task_failure({"steps": [{
            "step": 1,
            "command": "PRESS_KEY:enter",
            "status": "failed",
            "result": result_text,
            "message": message_text,
        }]})
        self.assertEqual(diagnosis["category"], "execution_exception")
        self.assertFalse(diagnosis["recoverable"])
        self.assertGreater(diagnosis["confidence"], 0.0)
        self.assertEqual(diagnosis["original_result"], result_text)
        self.assertEqual(diagnosis["original_message"], message_text)

    def test_blad_prefix_for_open_website_is_execution_exception(self):
        error_text = "Błąd: błąd otwierania"
        diagnosis = diagnose_task_failure({"steps": [{
            "step": 2,
            "command": "OPEN_WEBSITE:https://example.com",
            "status": "failed",
            "result": error_text,
            "message": error_text,
        }]})
        self.assertEqual(diagnosis["category"], "execution_exception")
        self.assertFalse(diagnosis["recoverable"])
        self.assertEqual(diagnosis["original_result"], error_text)
        self.assertEqual(diagnosis["original_message"], error_text)

    def test_blad_prefix_for_unknown_command_stays_unknown(self):
        error_text = "Błąd: nieznana przyczyna"
        diagnosis = diagnose_task_failure({"steps": [{
            "step": 1,
            "command": "UNKNOWN_ACTION:run",
            "status": "failed",
            "result": error_text,
            "message": error_text,
        }]})
        self.assertEqual(diagnosis["category"], "unknown_error")
        self.assertFalse(diagnosis["recoverable"])

    def test_validates_recovery_plan(self):
        plan = self.make_recovery_plan()
        report = self.make_source_report()
        result = self.validate_recovery(plan, report)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(result["validated_plan"], plan)
        self.assertIsNot(result["validated_plan"], plan)

    def test_rejects_unsupported_version(self):
        plan = self.make_recovery_plan()
        plan["version"] = 2
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])
        self.assertIsNone(result["validated_plan"])

    def test_rejects_missing_required_fields(self):
        plan = self.make_recovery_plan()
        del plan["diagnosis"]["message"]
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])
        self.assertIsNone(result["validated_plan"])

    def test_rejects_invalid_field_types_and_boolean_step_numbers(self):
        plan = self.make_recovery_plan()
        plan["source_failure_step"] = True
        plan["steps"][1]["condition"]["step"] = True
        plan["steps"][0]["purpose"] = 4
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])
        self.assertIsNone(result["validated_plan"])

    def test_rejects_unhashable_category_and_report_status_types(self):
        plan = self.make_recovery_plan()
        plan["diagnosis"]["category"] = ["window_not_found"]
        report = self.make_source_report()
        report["steps"][0]["status"] = ["success"]
        result = self.validate_recovery(plan, report)
        self.assertFalse(result["valid"])
        self.assertIsNone(result["validated_plan"])

    def test_rejects_unsupported_command(self):
        plan = self.make_recovery_plan()
        plan["steps"][0]["command"] = "RUN_SHELL:echo hi"
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])

    def test_rejects_invalid_command_argument(self):
        plan = self.make_recovery_plan()
        plan["steps"][0]["command"] = "CLICK:one,2"
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])

    def test_rejects_invalid_condition_shape_or_status(self):
        for condition in (
            {"step": 1},
            {"step": 1, "status": "failed"},
            {"step": "1", "status": "success"},
        ):
            with self.subTest(condition=condition):
                plan = self.make_recovery_plan()
                plan["steps"][1]["condition"] = condition
                self.assertFalse(self.validate_recovery(plan, self.make_source_report())["valid"])

    def test_rejects_future_step_reference(self):
        plan = self.make_recovery_plan()
        plan["steps"][0]["condition"] = {"step": 2, "status": "success"}
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])

    def test_rejects_boolean_condition_reference(self):
        plan = self.make_recovery_plan()
        plan["steps"][1]["condition"]["step"] = True
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])

    def test_rejects_repetition_of_successful_source_command(self):
        plan = self.make_recovery_plan()
        plan["steps"][0]["command"] = " press_key : ENTER "
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])
        self.assertTrue(any("powtarza komendę" in error for error in result["errors"]))

    def test_rejects_repetition_of_failed_source_command(self):
        plan = self.make_recovery_plan()
        plan["steps"][0]["command"] = "focus_window:  Discord"
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])
        self.assertTrue(any("powtarza komendę" in error for error in result["errors"]))

    def test_allows_conditioned_retry_of_failed_command(self):
        plan = self.make_recovery_plan()
        plan["steps"] = [
            {"command": "OPEN_PROGRAM:discord", "condition": None, "purpose": "otwórz"},
            {"command": "focus_window: Discord", "condition": {"step": 1, "status": "success"},
             "purpose": "ponów"},
        ]
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertTrue(result["valid"], result["errors"])

    def test_rejects_unsafe_retries_of_failed_command(self):
        new_step = {"command": "OPEN_PROGRAM:discord", "condition": None, "purpose": "otwórz"}

        def retry(condition):
            return {"command": "FOCUS_WINDOW:discord", "condition": condition, "purpose": "ponów"}

        cases = {
            "unconditioned_after_new_step": [new_step, retry(None)],
            "conditioned_on_retry": [new_step, retry({"step": 1, "status": "success"}),
                                     retry({"step": 2, "status": "success"})],
            "second_retry": [new_step, retry({"step": 1, "status": "success"}),
                             retry({"step": 1, "status": "success"})],
        }
        for name, steps in cases.items():
            with self.subTest(case=name):
                plan = self.make_recovery_plan()
                plan["steps"] = steps
                result = self.validate_recovery(plan, self.make_source_report())
                self.assertFalse(result["valid"])
                self.assertTrue(any("powtarza komendę" in e for e in result["errors"]))

    def test_conditioned_repeat_of_successful_command_still_rejected(self):
        plan = self.make_recovery_plan()
        plan["steps"] = [
            {"command": "OPEN_PROGRAM:discord", "condition": None, "purpose": "otwórz"},
            {"command": "PRESS_KEY:enter", "condition": {"step": 1, "status": "success"},
             "purpose": "ponów"},
        ]
        self.assertFalse(self.validate_recovery(plan, self.make_source_report())["valid"])

    def test_rejects_empty_recovery_steps(self):
        plan = self.make_recovery_plan()
        plan["steps"] = []
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])

    def test_rejects_invalid_source_report(self):
        result = self.validate_recovery(self.make_recovery_plan(), {"steps": "bad"})
        self.assertFalse(result["valid"])

    def test_validator_does_not_modify_input_plan_or_report(self):
        plan = self.make_recovery_plan()
        report = self.make_source_report()
        original_plan = copy.deepcopy(plan)
        original_report = copy.deepcopy(report)
        result = self.validate_recovery(plan, report)
        self.assertTrue(result["valid"], result["errors"])
        self.assertEqual(plan, original_plan)
        self.assertEqual(report, original_report)

    # ---- v4.2.1 ----

    def test_executor_rejects_boolean_condition_step(self):
        commands = [
            "PRESS_KEY:enter",
            {"command": "PRESS_KEY:tab", "condition": {"step": True, "status": "success"}},
        ]
        report, mock = self.run_plan(commands, [success_result("PRESS_KEY:enter")])
        self.assertEqual(report["steps"][1]["status"], "failed")
        self.assertEqual(report["steps"][1]["skip_reason"], "invalid_condition")
        self.assertEqual(mock.call_count, 1)

    def test_rejects_non_recoverable_diagnosis(self):
        report = {"steps": [{
            "step": 1, "command": "OPEN_PROGRAM:x", "status": "failed",
            "result": "opaque", "message": "opaque",
        }]}
        diagnosis = build_recovery_diagnosis(diagnose_task_failure(report))
        self.assertFalse(diagnosis["recoverable"])
        plan = self.make_recovery_plan()
        plan["source_failure_step"] = 1
        plan["diagnosis"] = diagnosis
        result = self.validate_recovery(plan, report)
        self.assertFalse(result["valid"])
        self.assertTrue(any("recoverable" in e for e in result["errors"]))

    def test_rejects_diagnosis_inconsistent_with_report(self):
        for field, value in (
            ("category", "program_not_found"),
            ("original_result", "Coś zupełnie innego."),
            ("confidence", 0.5),
        ):
            with self.subTest(field=field):
                plan = self.make_recovery_plan()
                plan["diagnosis"][field] = value
                result = self.validate_recovery(plan, self.make_source_report())
                self.assertFalse(result["valid"])
                self.assertTrue(any(f"diagnosis.{field}" in e for e in result["errors"]))

    def test_rejects_source_failure_step_pointing_at_successful_step(self):
        plan = self.make_recovery_plan()
        plan["source_failure_step"] = 1
        self.assertFalse(self.validate_recovery(plan, self.make_source_report())["valid"])

    def test_rejects_disallowed_press_key(self):
        plan = self.make_recovery_plan()
        plan["steps"][0]["command"] = "PRESS_KEY:f4"
        result = self.validate_recovery(plan, self.make_source_report())
        self.assertFalse(result["valid"])
        self.assertTrue(any("klawisz" in e for e in result["errors"]))

    def test_rejects_empty_command_argument(self):
        for command in ("TYPE_TEXT:", "TYPE_TEXT:   ", "OPEN_PROGRAM: "):
            with self.subTest(command=command):
                plan = self.make_recovery_plan()
                plan["steps"][0]["command"] = command
                self.assertFalse(self.validate_recovery(plan, self.make_source_report())["valid"])

    def test_rejects_extra_keys_in_plan_and_step(self):
        plan = self.make_recovery_plan()
        plan["auto_execute"] = True
        self.assertFalse(self.validate_recovery(plan, self.make_source_report())["valid"])
        plan = self.make_recovery_plan()
        plan["steps"][0]["retry"] = 3
        self.assertFalse(self.validate_recovery(plan, self.make_source_report())["valid"])

    def test_rejects_control_characters_in_command(self):
        for command in (
            "TYPE_TEXT:abc\x00def",
            "TYPE_TEXT:abc\x1bdef",
            # Każdy separator, na którym dzieli str.splitlines():
            "TYPE_TEXT:abc\x0bOPEN_PROGRAM:steam",
            "TYPE_TEXT:abc\x0cOPEN_PROGRAM:steam",
            "TYPE_TEXT:abc\x1cOPEN_PROGRAM:steam",
            "TYPE_TEXT:abc\x85OPEN_PROGRAM:steam",
            "TYPE_TEXT:abc OPEN_PROGRAM:steam",
            "TYPE_TEXT:abc OPEN_PROGRAM:steam",
        ):
            with self.subTest(command=repr(command)):
                plan = self.make_recovery_plan()
                plan["steps"][0]["command"] = command
                self.assertFalse(self.validate_recovery(plan, self.make_source_report())["valid"])

    def test_duplicate_click_ignores_comma_spacing(self):
        report = {"steps": [
            {"step": 1, "command": "CLICK:10,20", "status": "success",
             "result": "Kliknąłem w punkt (10, 20).", "message": "Kliknąłem w punkt (10, 20)."},
            {"step": 2, "command": "FOCUS_WINDOW:discord", "status": "failed",
             "result": "Nie znalazłem otwartego okna Discord.",
             "message": "Nie znalazłem otwartego okna Discord."},
        ]}
        plan = self.make_recovery_plan()
        plan["steps"][0]["command"] = "CLICK: 10 , 20"
        result = self.validate_recovery(plan, report)
        self.assertFalse(result["valid"])
        self.assertTrue(any("powtarza komendę" in e for e in result["errors"]))

    def test_end_to_end_real_report_diagnosis_and_validation(self):
        report, _ = self.run_plan(
            ["PRESS_KEY:enter", "FOCUS_WINDOW:discord", "TYPE_TEXT:hej"],
            ["Nacisnąłem enter.", "Nie znalazłem otwartego okna discord."],
        )
        diagnosis = diagnose_task_failure(report)
        plan = {
            "version": 1,
            "source_failure_step": diagnosis["failed_step"],
            "diagnosis": build_recovery_diagnosis(diagnosis),
            "steps": [
                {"command": "OPEN_PROGRAM:discord", "condition": None,
                 "purpose": "Uruchomienie aplikacji."},
                {"command": "TYPE_TEXT:hej", "condition": {"step": 1, "status": "success"},
                 "purpose": "Dokończenie pominiętego kroku."},
            ],
        }
        result = self.validate_recovery(plan, report)
        self.assertTrue(result["valid"], result["errors"])

    def test_build_recovery_diagnosis_rejects_bad_input(self):
        for value in (None, [], {}, {"category": "x"}):
            with self.subTest(value=value):
                self.assertIsNone(build_recovery_diagnosis(value))


if __name__ == "__main__":
    unittest.main(verbosity=2)

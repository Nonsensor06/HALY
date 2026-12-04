"""
Testy etapu 0: rejestr umiejętności (skills/), autowykrywanie,
umiejętność czasu i dopięcie do haly.py. Nic nie jest klikane ani otwierane;
pliki testowych umiejętności powstają w folderze tymczasowym.
"""
import logging
import tempfile
import textwrap
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

from tests.haly_test_support import PROJECT_DIR, load_haly
from skills._base import Skill, SkillCommand, SkillResult, fail, ok
from skills._registry import SkillRegistry

SKILLS_DIR = PROJECT_DIR / "skills"
CORE = {"OPEN_PROGRAM", "TYPE_TEXT", "CLICK", "PRESS_KEY"}

# Ostrzeżenia rejestru (zepsute pliki testowe) nie zaśmiecają wyniku testów.
logging.getLogger("haly.skills").addHandler(logging.NullHandler())
logging.getLogger("haly.skills").propagate = False


def make_skill(*commands, handler=None):
    class TestSkill(Skill):
        name = "Test"

        def execute(self, command_name, argument):
            return handler(command_name, argument) if handler else ok(f"{command_name}:{argument}")

    TestSkill.commands = list(commands)
    return TestSkill()


def write_plugins(directory, files):
    for name, content in files.items():
        (Path(directory) / name).write_text(textwrap.dedent(content), encoding="utf-8")


VALID_PLUGIN = """
    from skills._base import Skill, SkillCommand, ok

    class EchoSkill(Skill):
        name = "Echo"
        commands = [SkillCommand("ECHO_TEXT", "powtarza tekst", argument="tekst")]

        def execute(self, command_name, argument):
            return ok(argument)
"""


class RegisterTests(unittest.TestCase):
    def test_valid_skill(self):
        registry = SkillRegistry(CORE)
        self.assertTrue(registry.register(make_skill(SkillCommand("GET_TIME", "godzina"))))
        self.assertIn("GET_TIME", registry.commands)
        self.assertEqual(registry.errors, [])

    def test_rejects_bad_names(self):
        for name in ("time", "TIME", "get_time", "GET-TIME", "_GET", "GET_", "1_GET", ""):
            with self.subTest(name=name):
                registry = SkillRegistry(CORE)
                self.assertFalse(registry.register(make_skill(SkillCommand(name, "x"))))
                self.assertEqual(registry.commands, {})
                self.assertTrue(registry.errors)

    def test_rejects_reserved_and_duplicate_names(self):
        registry = SkillRegistry(CORE)
        self.assertFalse(registry.register(make_skill(SkillCommand("OPEN_PROGRAM", "x"))))
        self.assertFalse(registry.register(make_skill(SkillCommand("IF_STEP_1", "x"))))
        self.assertTrue(registry.register(make_skill(SkillCommand("GET_TIME", "x"))))
        self.assertFalse(registry.register(make_skill(SkillCommand("GET_TIME", "x"))))
        self.assertFalse(registry.register(make_skill(
            SkillCommand("GET_A", "x"), SkillCommand("GET_A", "y"))))

    def test_rejected_skill_adds_no_commands(self):
        registry = SkillRegistry(CORE)
        registry.register(make_skill(SkillCommand("GET_OK", "x"), SkillCommand("bad", "y")))
        self.assertEqual(registry.commands, {})

    def test_rejects_missing_description_or_commands(self):
        registry = SkillRegistry(CORE)
        self.assertFalse(registry.register(make_skill(SkillCommand("GET_X", "  "))))
        self.assertFalse(registry.register(make_skill()))
        self.assertFalse(registry.register(make_skill("GET_X")))


class MatchAndExecuteTests(unittest.TestCase):
    def setUp(self):
        self.handler = Mock(side_effect=lambda name, arg: ok(f"{name}:{arg}"))
        self.registry = SkillRegistry(CORE)
        self.registry.register(make_skill(
            SkillCommand("GET_TIME", "godzina"),
            SkillCommand("SET_VOLUME", "głośność", argument="liczba"),
            SkillCommand("SHUTDOWN_PC", "wyłącza", requires_confirmation=True),
            handler=self.handler,
        ))

    def test_match(self):
        cases = {
            "GET_TIME": ("GET_TIME", None),
            "  get_time ": ("GET_TIME", None),
            "SET_VOLUME: 30 ": ("SET_VOLUME", "30"),
            "GET_TIME:x": None,          # bez argumentu
            "SET_VOLUME": None,          # argument wymagany
            "SET_VOLUME:   ": None,
            "SET_VOLUME:1\nOPEN_PROGRAM:steam": None,
            "UNKNOWN_CMD": None,
            "która GET_TIME": None,
            None: None,
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(self.registry.match(command), expected)

    def test_execute_ok(self):
        result = self.registry.execute("SET_VOLUME:30")
        self.assertIsInstance(result, SkillResult)
        self.assertTrue(result.ok)
        self.assertEqual(result, "SET_VOLUME:30")
        self.handler.assert_called_once_with("SET_VOLUME", "30")

    def test_execute_unknown_returns_none_without_calling(self):
        self.assertIsNone(self.registry.execute("cześć"))
        self.handler.assert_not_called()

    def test_exception_and_bad_result_become_failures(self):
        for side_effect in (RuntimeError("bum"), lambda n, a: "zwykły tekst",
                            lambda n, a: ok("   "), lambda n, a: None):
            with self.subTest(side_effect=side_effect):
                self.handler.side_effect = side_effect
                result = self.registry.execute("GET_TIME")
                self.assertFalse(result.ok)
                self.assertIn("Błąd umiejętności Test", result)

    def test_requires_confirmation(self):
        self.assertTrue(self.registry.requires_confirmation("shutdown_pc"))
        self.assertFalse(self.registry.requires_confirmation("GET_TIME"))
        self.assertFalse(self.registry.requires_confirmation("tekst"))
        self.assertEqual(self.registry.confirmation_command_names(), {"SHUTDOWN_PC"})

    def test_prompt_section(self):
        text = self.registry.prompt_section()
        self.assertIn("UMIEJĘTNOŚCI", text)
        self.assertIn("SET_VOLUME:liczba", text)
        self.assertIn("wyłącza (wymaga potwierdzenia użytkownika)", text)
        self.assertEqual(SkillRegistry(CORE).prompt_section(), "")


class DiscoverTests(unittest.TestCase):
    def test_discovers_valid_and_survives_broken_plugins(self):
        with tempfile.TemporaryDirectory() as directory:
            write_plugins(directory, {
                "echo.py": VALID_PLUGIN,
                "broken.py": "def oops(:\n",
                "crash.py": "raise RuntimeError('import nie działa')\n",
                "empty.py": "X = 1\n",
                "_helper.py": "raise RuntimeError('nie powinien być ładowany')\n",
            })
            registry = SkillRegistry(CORE)
            registry.discover(directory)
        self.assertEqual(list(registry.commands), ["ECHO_TEXT"])
        self.assertEqual(registry.execute("ECHO_TEXT:hej"), "hej")
        errors = " | ".join(registry.errors)
        self.assertIn("broken.py", errors)
        self.assertIn("crash.py", errors)
        self.assertIn("empty.py", errors)
        self.assertNotIn("_helper.py", errors)

    def test_missing_directory(self):
        registry = SkillRegistry(CORE)
        registry.discover(Path(tempfile.gettempdir()) / "haly_brak_folderu_xyz")
        self.assertTrue(registry.errors)

    def test_real_skills_folder_loads_without_errors(self):
        registry = SkillRegistry(CORE)
        registry.discover(SKILLS_DIR)
        self.assertEqual(registry.errors, [])
        self.assertIn("GET_TIME", registry.commands)
        self.assertIn("GET_DATE", registry.commands)


class TimeSkillTests(unittest.TestCase):
    def test_time_and_date(self):
        from haly_skill_time_skill import TimeSkill  # załadowany przez discover
        skill = TimeSkill(now=lambda: datetime(2026, 12, 4, 9, 5))
        self.assertEqual(skill.execute("GET_TIME", None), "Jest 09:05.")
        self.assertEqual(skill.execute("GET_DATE", None), "Dziś jest piątek, 4 grudnia 2026.")
        self.assertTrue(skill.execute("GET_TIME", None).ok)

    @classmethod
    def setUpClass(cls):
        SkillRegistry(CORE).discover(SKILLS_DIR)


class HalyIntegrationTests(unittest.TestCase):
    """init_skills() + extract/execute/classify z haly.py, z atrapą umiejętności."""

    def setUp(self):
        self.handler = Mock(return_value=ok("Jest 12:00."))
        self.ns = load_haly(
            {"init_skills", "extract_task_plan", "execute_task_plan", "execute_command",
             "classify_task_step_result", "plan_requires_confirmation"},
            constant_names={"COMMAND_PATTERN_BODY", "ALLOWED_KEYS", "SKILL_REGISTRY",
                            "CORE_COMMAND_NAMES", "CONFIRM_REQUIRED_COMMANDS"},
            extra_namespace={"SkillRegistry": SkillRegistry, "SYSTEM_PROMPT": "BAZA",
                             "SKILLS_DIR": None, "click_target": Mock(), "open_program": Mock()},
        )
        registry = SkillRegistry(self.ns["CORE_COMMAND_NAMES"])
        registry.register(make_skill(
            SkillCommand("GET_TIME", "godzina"),
            SkillCommand("SHUTDOWN_PC", "wyłącza", requires_confirmation=True),
            handler=self.handler,
        ))
        self.ns["init_skills"](registry=registry)

    def test_skill_command_runs_through_task_planner(self):
        commands = self.ns["extract_task_plan"]("GET_TIME")
        self.assertEqual([c["command"] for c in commands], ["GET_TIME"])
        report = self.ns["execute_task_plan"](commands)
        self.assertEqual(report["status"], "success")
        self.assertEqual(report["steps"][0]["message"], "Jest 12:00.")
        self.handler.assert_called_once_with("GET_TIME", None)

    def test_failed_skill_stops_plan(self):
        self.handler.return_value = fail("Nie mogę.")
        report = self.ns["execute_task_plan"](["GET_TIME", "OPEN_PROGRAM:notepad"])
        self.assertEqual(report["steps"][0]["status"], "failed")
        self.assertEqual(report["steps"][1]["status"], "skipped")
        self.ns["open_program"].assert_not_called()

    def test_prompt_and_confirmation_are_extended(self):
        self.assertTrue(self.ns["SYSTEM_PROMPT"].startswith("BAZA"))
        self.assertIn("GET_TIME", self.ns["SYSTEM_PROMPT"])
        self.assertTrue(self.ns["plan_requires_confirmation"](["SHUTDOWN_PC"]))
        self.assertFalse(self.ns["plan_requires_confirmation"](["GET_TIME"]))
        self.assertTrue(self.ns["plan_requires_confirmation"](["CLICK:1,2"]))

    def test_plain_text_is_still_not_a_command(self):
        self.assertIsNone(self.ns["execute_command"]("która godzina?"))
        self.assertEqual(self.ns["extract_task_plan"]("Jest późno, get time później."), [])

    def test_core_commands_still_route(self):
        self.ns["execute_command"]("OPEN_PROGRAM:notepad")
        self.ns["open_program"].assert_called_once_with("notepad")
        self.handler.assert_not_called()

    def test_classify_plain_strings_unchanged(self):
        classify = self.ns["classify_task_step_result"]
        self.assertEqual(classify("PRESS_KEY:enter", "Nacisnąłem enter.")[0], "success")
        self.assertEqual(classify("GET_TIME", "Jest 12:00.")[0], "failed")  # zwykły str
        self.assertEqual(classify("GET_TIME", ok("Jest 12:00."))[0], "success")
        self.assertEqual(classify("GET_TIME", fail("Nie."))[0], "failed")


if __name__ == "__main__":
    unittest.main(verbosity=2)

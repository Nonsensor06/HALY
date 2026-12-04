"""
Rejestr umiejętności: wykrywa pliki w skills/, sprawdza ich komendy
i uruchamia je. Zepsuta umiejętność nie zatrzymuje HALY - trafia
do listy błędów i do logu.
"""
import importlib.util
import inspect
import logging
import re
import sys
from pathlib import Path

from skills._base import Skill, SkillCommand, SkillResult, fail

log = logging.getLogger("haly.skills")

# WIELKIE_LITERY z co najmniej jednym "_": zwykłe słowo w odpowiedzi
# modelu ("OK", "tak") nigdy nie zostanie uznane za komendę.
COMMAND_NAME_PATTERN = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+")


class SkillRegistry:
    def __init__(self, reserved_names=()):
        # Nazwy komend wbudowanych w haly.py - umiejętność nie może ich przejąć.
        self.reserved_names = {name.upper() for name in reserved_names}
        self.skills = []
        self.commands = {}  # nazwa -> (skill, SkillCommand)
        self.errors = []

    # ---------------------------------------------------- rejestracja

    def _error(self, message):
        self.errors.append(message)
        log.warning(message)

    def register(self, skill):
        """Dodaje umiejętność. Przy jakimkolwiek błędzie nie dodaje żadnej jej komendy."""
        skill_name = getattr(skill, "name", type(skill).__name__)
        commands = getattr(skill, "commands", None)
        if not isinstance(commands, (list, tuple)) or not commands:
            self._error(f"Umiejętność {skill_name}: brak listy komend.")
            return False

        new_names = set()
        for command in commands:
            if not isinstance(command, SkillCommand):
                self._error(f"Umiejętność {skill_name}: komenda musi być typu SkillCommand.")
                return False
            name = command.name
            if not isinstance(name, str) or not COMMAND_NAME_PATTERN.fullmatch(name):
                self._error(
                    f"Umiejętność {skill_name}: niepoprawna nazwa komendy {name!r} "
                    "(wymagane WIELKIE_LITERY z co najmniej jednym '_')."
                )
                return False
            if name in self.reserved_names or name.startswith("IF_STEP"):
                self._error(f"Umiejętność {skill_name}: nazwa {name} jest zarezerwowana przez HALY.")
                return False
            if name in self.commands or name in new_names:
                self._error(f"Umiejętność {skill_name}: komenda {name} już istnieje.")
                return False
            if not isinstance(command.description, str) or not command.description.strip():
                self._error(f"Umiejętność {skill_name}: komenda {name} nie ma opisu.")
                return False
            if command.argument is not None and (
                not isinstance(command.argument, str) or not command.argument.strip()
            ):
                self._error(f"Umiejętność {skill_name}: komenda {name} ma niepoprawny opis argumentu.")
                return False
            new_names.add(name)

        self.skills.append(skill)
        for command in commands:
            self.commands[command.name] = (skill, command)
        log.info("Załadowano umiejętność %s: %s", skill_name, ", ".join(sorted(new_names)))
        return True

    def discover(self, skills_dir):
        """
        Ładuje każdy plik *.py z folderu (poza zaczynającymi się od "_")
        i rejestruje wszystkie zdefiniowane w nim podklasy Skill.
        """
        skills_dir = Path(skills_dir)
        if not skills_dir.is_dir():
            self._error(f"Brak folderu umiejętności: {skills_dir}")
            return
        for path in sorted(skills_dir.glob("*.py")):
            if path.name.startswith("_"):
                continue
            module_name = f"haly_skill_{path.stem}"
            try:
                spec = importlib.util.spec_from_file_location(module_name, path)
                module = importlib.util.module_from_spec(spec)
                sys.modules[module_name] = module
                spec.loader.exec_module(module)
            except Exception as error:
                sys.modules.pop(module_name, None)
                self._error(f"Nie udało się wczytać {path.name}: {type(error).__name__}: {error}")
                continue

            classes = [
                obj for _, obj in inspect.getmembers(module, inspect.isclass)
                if issubclass(obj, Skill) and obj is not Skill and obj.__module__ == module_name
            ]
            if not classes:
                self._error(f"Plik {path.name} nie zawiera klasy umiejętności (podklasy Skill).")
            for skill_class in classes:
                try:
                    skill = skill_class()
                except Exception as error:
                    self._error(f"Nie udało się utworzyć {skill_class.__name__}: {type(error).__name__}: {error}")
                    continue
                self.register(skill)

    # ---------------------------------------------------- dla haly.py

    def command_pattern_alternatives(self):
        """Fragment wyrażenia regularnego z komendami umiejętności (albo "")."""
        parts = []
        for name, (_, command) in sorted(self.commands.items()):
            if command.argument is None:
                parts.append(re.escape(name))
            else:
                parts.append(re.escape(name) + r"\s*:\s*[^\r\n]+")
        return "|".join(parts)

    def match(self, command):
        """(nazwa, argument) dla komendy umiejętności albo None."""
        if not isinstance(command, str):
            return None
        match = re.fullmatch(r"\s*([A-Za-z0-9_]+)\s*(?::\s*(.*?))?\s*", command, re.DOTALL)
        if not match:
            return None
        name = match.group(1).upper()
        if name not in self.commands:
            return None
        _, spec = self.commands[name]
        argument = match.group(2)
        if spec.argument is None:
            # Komenda bez argumentu: "GET_TIME" tak, "GET_TIME:x" nie.
            return (name, None) if argument is None else None
        if not argument or not argument.strip() or "\n" in argument or "\r" in argument:
            return None
        return name, argument.strip()

    def requires_confirmation(self, command):
        matched = self.match(command)
        return bool(matched) and self.commands[matched[0]][1].requires_confirmation

    def confirmation_command_names(self):
        return frozenset(
            name for name, (_, command) in self.commands.items() if command.requires_confirmation
        )

    def execute(self, command):
        """
        Wykonuje komendę umiejętności. None, jeśli to nie jest komenda
        żadnej umiejętności. Wyjątek lub zły typ wyniku = fail(...).
        """
        matched = self.match(command)
        if matched is None:
            return None
        name, argument = matched
        skill, _ = self.commands[name]
        skill_name = getattr(skill, "name", type(skill).__name__)
        try:
            result = skill.execute(name, argument)
        except Exception as error:
            log.exception("Błąd umiejętności %s przy %s", skill_name, name)
            return fail(f"Błąd umiejętności {skill_name}: {type(error).__name__}: {error}")
        if not isinstance(result, SkillResult) or not result.strip():
            return fail(f"Błąd umiejętności {skill_name}: niepoprawny wynik komendy {name}.")
        return result

    def prompt_section(self):
        """Opis komend umiejętności dla system promptu (albo "")."""
        if not self.commands:
            return ""
        lines = [
            "",
            "============================================================",
            "UMIEJĘTNOŚCI",
            "============================================================",
            "",
            "Dodatkowe komendy (ta sama zasada: sama komenda w osobnej linii).",
            "Komendy zwracające informacje (np. godzinę) używaj także wtedy,",
            "gdy użytkownik o nie pyta - nigdy nie zgaduj takich danych.",
            "",
        ]
        for name, (_, command) in sorted(self.commands.items()):
            syntax = name if command.argument is None else f"{name}:{command.argument}"
            note = " (wymaga potwierdzenia użytkownika)" if command.requires_confirmation else ""
            lines.append(f"{syntax}")
            lines.append(f"    {command.description}{note}")
        return "\n".join(lines) + "\n"

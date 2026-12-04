"""
Klasa bazowa umiejętności HALY.

Nowa umiejętność = nowy plik w folderze skills/ (nazwa NIE może zaczynać
się od "_") z klasą dziedziczącą po Skill. HALY wykryje ją sam przy starcie.

Przykład:

    from skills._base import Skill, SkillCommand, ok, fail

    class PowitanieSkill(Skill):
        name = "Powitanie"
        commands = [
            SkillCommand("SAY_HELLO", "wita użytkownika", argument="imię"),
        ]

        def execute(self, command_name, argument):
            return ok(f"Cześć, {argument}!")
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class SkillCommand:
    """
    Jedna komenda umiejętności.

    name        - WIELKIE_LITERY z co najmniej jednym "_" (np. GET_TIME),
                  żeby zwykłe słowo w odpowiedzi modelu nie było komendą.
    description - krótki opis dla modelu (trafia do system promptu).
    argument    - None: komenda bez argumentu (GET_TIME);
                  tekst: opis wymaganego argumentu (SET_VOLUME:liczba).
    requires_confirmation - True dla akcji niebezpiecznych (usuwanie,
                  zamykanie, wyłączanie, wysyłanie). HALY zapyta o "tak".
    """
    name: str
    description: str
    argument: str = None
    requires_confirmation: bool = False


class SkillResult(str):
    """
    Wynik komendy umiejętności: zwykły tekst dla użytkownika
    plus flaga ok (True = sukces, False = błąd).
    Dziedziczy po str, więc reszta HALY może go wypisać jak każdy wynik.
    """

    def __new__(cls, message, ok):
        result = super().__new__(cls, message)
        result.ok = bool(ok)
        return result


def ok(message):
    """Wynik udanej akcji."""
    return SkillResult(message, True)


def fail(message):
    """Wynik nieudanej akcji."""
    return SkillResult(message, False)


class Skill:
    """Klasa bazowa. Nadpisz name, commands i execute()."""

    name = "Bez nazwy"
    commands = []

    def execute(self, command_name, argument):
        """
        command_name - nazwa komendy (WIELKIMI literami),
        argument     - tekst argumentu albo None.
        Musi zwrócić ok(...) albo fail(...).
        """
        raise NotImplementedError

"""
Umiejętność: aktualna godzina i data. Działa offline.
Nazwy dni i miesięcy są wpisane na stałe - wynik nie zależy
od ustawień regionalnych Windowsa.
"""
from datetime import datetime

from skills._base import Skill, SkillCommand, ok

WEEKDAYS = ("poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela")
MONTHS = (
    "stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
    "lipca", "sierpnia", "września", "października", "listopada", "grudnia",
)


class TimeSkill(Skill):
    name = "Czas"
    commands = [
        SkillCommand("GET_TIME", "podaje aktualną godzinę"),
        SkillCommand("GET_DATE", "podaje dzisiejszą datę i dzień tygodnia"),
    ]

    def __init__(self, now=datetime.now):
        # now można podmienić w testach na stały zegar.
        self.now = now

    def execute(self, command_name, argument):
        current = self.now()
        if command_name == "GET_TIME":
            return ok(f"Jest {current:%H:%M}.")
        return ok(
            f"Dziś jest {WEEKDAYS[current.weekday()]}, "
            f"{current.day} {MONTHS[current.month - 1]} {current.year}."
        )

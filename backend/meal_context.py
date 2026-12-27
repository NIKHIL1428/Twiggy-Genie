"""Read-only meal suggestions for the catalogue's Indian service cities."""
from datetime import datetime, timedelta, timezone
import re

IST = timezone(timedelta(hours=5, minutes=30))
MEAL_PICKS = {
    "breakfast": ("idli", "dosa", "upma", "paratha", "vada", "sprouts"),
    "lunch": ("thali", "biryani", "rice", "khichdi", "salad", "bowl"),
    "evening snack": ("bhel", "dabeli", "pani puri", "vada pav", "roll", "pav bhaji", "sprouts"),
    "dinner": ("khichdi", "thali", "dal", "paneer", "rice", "chicken", "noodles"),
    "late-night snack": ("khichdi", "salad", "idli", "fruit custard", "upma", "roll"),
}


def current_meal(now: datetime | None = None) -> str:
    hour = (now or datetime.now(IST)).astimezone(IST).hour
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "evening snack"
    if 19 <= hour < 23:
        return "dinner"
    return "late-night snack"


def requested_meal(text: str) -> str | None:
    # Opt-in recommendation only; do not reinterpret an ordering command.
    if re.search(r"\b(?:order|add|buy|place|checkout|cancel|swap|get me)\b", text):
        return None
    if not re.match(r"^(?:suggest|recommend|show|find|what should i eat)\b", text):
        return None
    for period in ("late-night snack", "evening snack", "breakfast", "lunch", "dinner"):
        if re.search(r"\b" + re.escape(period) + r"\b", text):
            return period
    if re.search(r"\b(?:right now|time of day|this time|eat now|food for now)\b", text):
        return "now"
    return None


def meal_rank(name: str, period: str) -> int:
    # Rank only actual catalogue names. No availability, nutrition or weather claims.
    return next((i for i, key in enumerate(MEAL_PICKS[period]) if key in name.casefold()), 99)

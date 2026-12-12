"""Решает, нужно ли запускать выпуск сейчас (расписание в киевском времени) и когда его публиковать."""
import os
import random
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

try:
    KYIV = ZoneInfo("Europe/Kyiv")
except Exception:
    KYIV = ZoneInfo("Europe/Kiev")

# (день недели Пн=0, час публикации по Киеву, тип, жанр)
SLOTS = [
    (0, 18, "short", "funny"),    # Пн  — смешная история
    (1, 18, "long", "funny"),     # Вт  — длинная смешная история
    (2, 18, "short", "horror"),   # Ср  — хоррор с юмором
    (4, 18, "short", "whatif"),   # Пт  — «что если»
    (5, 14, "long", "horror"),    # Сб  — длинный хоррор с неожиданным финалом
]
BUILD_BEFORE_H = 3  # сборка стартует за ~2,5-3 часа до публикации


def next_slot(kind, now):
    best = None
    for wd, hh, k, g in SLOTS:
        if k != kind:
            continue
        for add in range(0, 8):
            d = (now + timedelta(days=add)).replace(hour=hh, minute=0, second=0, microsecond=0)
            if d.weekday() == wd and d > now + timedelta(minutes=10):
                if best is None or d < best[0]:
                    best = (d, g)
                break
    return best


def out(**kw):
    line = "\n".join(f"{k}={v}" for k, v in kw.items())
    print(line)
    p = os.environ.get("GITHUB_OUTPUT")
    if p:
        with open(p, "a") as f:
            f.write(line + "\n")


def main():
    now = datetime.now(timezone.utc).astimezone(KYIV)
    event = os.environ.get("EVENT_NAME", "")
    print("Сейчас в Киеве:", now.isoformat())
    if event == "workflow_dispatch":
        kind = os.environ.get("INPUT_KIND", "short")
        genre = os.environ.get("INPUT_GENRE", "auto")
        if os.environ.get("INPUT_PUBLISH_NOW", "true") == "true":
            return out(run="true", kind=kind, genre="" if genre == "auto" else genre, publish_at="")
        slot, sg = next_slot(kind, now)
        genre = sg if genre == "auto" else genre
    else:
        hit = [(wd, hh, k, g) for wd, hh, k, g in SLOTS if wd == now.weekday() and now.hour == hh - BUILD_BEFORE_H]
        if not hit:
            print("Не наше время (двойной cron для летнего/зимнего времени) — выходим.")
            return out(run="false", kind="", genre="", publish_at="")
        wd, hh, kind, genre = hit[0]
        slot = now.replace(hour=hh, minute=0, second=0, microsecond=0)
    pa = slot.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    out(run="true", kind=kind, genre=genre, publish_at=pa)


if __name__ == "__main__":
    main()

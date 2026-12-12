"""Sender warm-up ("heating up" the address).

A brand-new sending domain that suddenly mails hundreds of people looks like a spammer.
So the daily cap ramps up gradually, one step per day that you actually send:

    day: 1   2   3   4   5    6    7    8    9    10   11   12   13+
    cap: 20  30  40  50  75   100  125  150  200  250  300  350  400   (never above DAILY_LIMIT)

If you pause for more than 7 days, the ramp steps back a little so reputation isn't shocked."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from shared import config

STATE_PATH = Path(__file__).parent.parent / "data" / "warmup_state.json"
DEFAULT_SCHEDULE = [20, 30, 40, 50, 75, 100, 125, 150, 200, 250, 300, 350, 400]


def enabled() -> bool:
    return config.get("WARMUP_ENABLED", "true").lower() not in ("0", "false", "no")


def schedule() -> list[int]:
    raw = config.get("WARMUP_SCHEDULE")
    if raw:
        try:
            vals = [int(x) for x in raw.split(",") if x.strip()]
            if vals:
                return vals
        except ValueError:
            pass
    return DEFAULT_SCHEDULE


def _load() -> dict:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _effective_step(today: date) -> int:
    st = _load()
    if st.get("day") == today.isoformat():
        return int(st.get("step", 0))
    step = int(st.get("next_step", 0))
    last = st.get("last_send_day")
    if last:
        try:
            if (today - date.fromisoformat(last)).days > 7:
                step = max(0, step - 3)
        except ValueError:
            pass
    return step


def cap_for_today(limit: int, today: date | None = None) -> int:
    if not enabled():
        return limit
    today = today or date.today()
    sched = schedule()
    return min(limit, sched[min(_effective_step(today), len(sched) - 1)])


def record_send_day(today: date | None = None) -> None:
    """Call after the first successful send of a day; locks today's step and arms tomorrow's."""
    today = today or date.today()
    st = _load()
    if st.get("day") == today.isoformat():
        return
    step = _effective_step(today)
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(
        json.dumps({"day": today.isoformat(), "step": step, "next_step": step + 1, "last_send_day": today.isoformat()}),
        encoding="utf-8",
    )


def status(limit: int, today: date | None = None) -> dict:
    today = today or date.today()
    if not enabled():
        return {"enabled": False, "day": None, "cap": limit, "days_to_full": 0}
    sched = schedule()
    step = _effective_step(today)
    full_step = next((i for i, v in enumerate(sched) if v >= limit), len(sched) - 1)
    return {
        "enabled": True,
        "day": step + 1,
        "cap": min(limit, sched[min(step, len(sched) - 1)]),
        "days_to_full": max(0, full_step - step),
    }

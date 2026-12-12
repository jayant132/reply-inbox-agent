"""Run once a day (Task Scheduler / cron). Sends today's batch through every safety gate.

Same engine as the dashboard's "Send now" button, so caps, warm-up and unsubscribe
checks can't be bypassed from the command line."""

import sys

from dotenv import load_dotenv

load_dotenv()

from sender import engine  # noqa: E402


def run() -> int:
    summary = engine.run_batch()
    return 1 if summary.get("stopped") and not summary.get("sent") else 0


if __name__ == "__main__":
    sys.exit(run())

"""Command-line entry point: python -m retail_pipeline.run [--steps extract bronze ...]"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone

from .bronze import build_bronze
from .config import load_settings, get_logger
from .export import export_for_powerbi
from .extract import extract
from .gold import build_gold
from .silver import build_silver
from .validate import run_checks

log = get_logger("retail_pipeline.run")

STEPS = {
    "extract": extract,
    "bronze": build_bronze,
    "silver": build_silver,
    "gold": build_gold,
    "validate": run_checks,
    "export": export_for_powerbi,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steps", nargs="+", choices=list(STEPS), default=list(STEPS))
    args = parser.parse_args(argv)

    settings = load_settings()
    timings = {}
    for name in args.steps:
        started = time.perf_counter()
        log.info("step %s started", name)
        STEPS[name](settings)
        timings[name] = round(time.perf_counter() - started, 2)
        log.info("step %s finished in %.1fs", name, timings[name])

    run_log = settings.path("reports") / "last_run.json"
    run_log.write_text(json.dumps({
        "finished_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "steps_seconds": timings,
    }, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

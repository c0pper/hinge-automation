"""CLI entry point: python3 -m hinge_auto [--dry-run|--inspect-profile] [--max N] --config PATH."""

from __future__ import annotations

import argparse
import contextlib
import sys
import time
from typing import Any, Callable

from hinge_auto import dnd, runner, states, ui


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m hinge_auto",
        description=(
            "Automate a Hinge Discover run: qualify profiles by current "
            "Campania residence cues, send one like with a model-generated "
            "opener comment, and stop at the free-like or subscription "
            "boundary."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "scroll the current profile read-only, report location "
            "qualification verdict/cues/source and the generated opener "
            "without tapping, typing, keys, or sending"
        ),
    )
    parser.add_argument(
        "--inspect-profile",
        action="store_true",
        help=(
            "scroll the current profile read-only and print all prompts, "
            "photo prompts with screenshots, vitals, location verdict, "
            "cues/evidence, and qualification (using model adjudication for "
            "ambiguous profiles)"
        ),
    )
    parser.add_argument(
        "--max",
        type=int,
        default=None,
        metavar="N",
        help="maximum likes to send this run (overrides config.max_likes)",
    )
    parser.add_argument(
        "--config",
        default="config.json",
        metavar="PATH",
        help="path to config.json (default: config.json)",
    )
    return parser


def _default_driver_factory() -> ui.AdbDriver:
    return ui.AdbDriver(ui.resolve_serial())


def _dnd_session(driver: Any, config: runner.Config) -> Any:
    if not config.enable_dnd:
        return contextlib.nullcontext()
    return dnd.DndGuard(driver)


def main(
    argv: list[str] | None = None,
    *,
    driver_factory: Callable[[], Any] | None = None,
    sleep: Callable[[float], None] | None = None,
    clock: Callable[[], float] | None = None,
    ranker_factory: Callable[[runner.Config], Any] | None = None,
    qualifier_factory: Callable[[runner.Config], Any] | None = None,
) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2

    if args.max is not None and args.max < 0:
        print("error: --max must be >= 0", file=sys.stderr)
        return 2

    try:
        config = runner.load_config(args.config)
    except runner.ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    max_likes = args.max if args.max is not None else config.max_likes

    factory = driver_factory or _default_driver_factory
    try:
        driver = factory()
        nodes = runner.preflight(driver, config)
    except (ui.DeviceError, ui.AdbError, runner.PreflightError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.inspect_profile:
        active_qualifier = (
            qualifier_factory(config)
            if qualifier_factory is not None
            else runner.default_qualifier(config)
        )
        try:
            with _dnd_session(driver, config):
                report = runner.inspect_profile(
                    driver, config, nodes=nodes, qualifier=active_qualifier
                )
        except (ui.AdbError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        try:
            print(report.format())
        finally:
            report.cleanup()
        return (
            0
            if report.screen_state == states.DISCOVER_PROFILE
            and report.stop_reason is None
            else 1
        )

    if args.dry_run:
        active_ranker = (
            ranker_factory(config)
            if ranker_factory is not None
            else runner.default_ranker(config)
        )
        active_qualifier = (
            qualifier_factory(config)
            if qualifier_factory is not None
            else runner.default_qualifier(config)
        )
        try:
            with _dnd_session(driver, config):
                report = runner.dry_run(
                    driver,
                    config,
                    nodes=nodes,
                    ranker=active_ranker,
                    qualifier=active_qualifier,
                )
        except (ui.AdbError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(report.format())
        return 0 if report.stop_reason is None else 1

    active_ranker = (
        ranker_factory(config)
        if ranker_factory is not None
        else runner.default_ranker(config)
    )
    active_qualifier = (
        qualifier_factory(config)
        if qualifier_factory is not None
        else runner.default_qualifier(config)
    )
    try:
        with _dnd_session(driver, config):
            result = runner.run(
                driver,
                config,
                max_likes=max_likes,
                sleep=sleep or time.sleep,
                clock=clock or time.monotonic,
                ranker=active_ranker,
                qualifier=active_qualifier,
            )
    except (ui.AdbError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(result.format_summary())
    return 0 if result.stop_reason in runner.CLEAN_STOP_REASONS else 1

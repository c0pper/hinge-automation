"""CLI entry point: python3 -m hinge_auto [--dry-run|--inspect-profile] [--max N] --config PATH.

Also supports the ``migrate-artifacts`` and ``replay-openers`` subcommands.
"""

from __future__ import annotations

import argparse
import contextlib
import sys
import time
from typing import Any, Callable

from hinge_auto import db as db_mod
from hinge_auto import (
    debug_trace,
    dnd,
    importer,
    ntfy,
    progress as progress_mod,
    replay as replay_mod,
    runner,
    states,
    ui,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m hinge_auto",
        description=(
            "Automate a Hinge Discover run: qualify profiles by current "
            "Campania residence cues, evaluate profile compatibility, send "
            "one like with a model-generated opener comment, and stop at the "
            "free-like or subscription boundary."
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
        "--debug",
        action="store_true",
        help=(
            "save extra diagnostic screenshots, UI node snapshots, "
            "and an event log under artifacts_dir/debug/<timestamp>/"
        ),
    )
    parser.add_argument(
        "--max",
        type=int,
        default=None,
        metavar="N",
        help="optional maximum likes to send this run (overrides config.max_likes; default: no cap)",
    )
    parser.add_argument(
        "--config",
        default="config.json",
        metavar="PATH",
        help="path to config.json (default: config.json)",
    )
    return parser




def build_replay_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m hinge_auto replay-openers",
        description=(
            "Read a local artifact snapshot in read-only mode, generate fresh "
            "challenger openers for recent confirmed-sent profiles, and write "
            "blind historical-versus-challenger pairs for manual review. "
            "Never contacts adb or modifies the source snapshot."
        ),
    )
    parser.add_argument(
        "--config",
        default="config.json",
        metavar="PATH",
        help="path to config.json (default: config.json)",
    )
    parser.add_argument(
        "--db-path",
        required=True,
        metavar="PATH",
        help="local read-only artifact database snapshot path (required)",
    )
    parser.add_argument(
        "--count",
        type=int,
        default=replay_mod.DEFAULT_REPLAY_COUNT,
        metavar="N",
        help=(
            "maximum eligible confirmed-sent profiles to select "
            f"(default: {replay_mod.DEFAULT_REPLAY_COUNT})"
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        metavar="DIR",
        help=(
            "local review output directory inside artifacts_dir "
            "(default: <artifacts_dir>/opener-replay/<timestamp>)"
        ),
    )
    return parser


def _replay_openers(argv: list[str]) -> int:
    parser = build_replay_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2
    if args.count < 1:
        print("error: --count must be at least 1", file=sys.stderr)
        return 2
    try:
        config = runner.load_config(args.config)
    except runner.ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        result = replay_mod.run_replay(
            args.db_path,
            config,
            count=args.count,
            output_dir=args.output_dir,
        )
    except (replay_mod.ReplayError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(
        "Replay: selected "
        f"{result.selected_count} of requested {result.requested_count} "
        "eligible sent profiles"
    )
    if result.shortfall:
        print(f"Replay shortfall: {result.shortfall} fewer eligible profiles")
    print(f"Review: {result.review_path}")
    print(f"Answer key: {result.key_path}")
    print("No likes were sent; review files contain personal data.")
    return 0


def build_migrate_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m hinge_auto migrate-artifacts",
        description=(
            "Import legacy run-*.jsonl audit logs and model-cache JSON files "
            "into the SQLite artifact database without modifying source files."
        ),
    )
    parser.add_argument(
        "--config",
        default="config.json",
        metavar="PATH",
        help="path to config.json for default artifacts_dir (default: config.json)",
    )
    parser.add_argument(
        "--artifacts-dir",
        default=None,
        metavar="DIR",
        help="artifacts directory (overrides config.artifacts_dir)",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        metavar="PATH",
        help="artifact database path (default: HINGE_DB_PATH or <artifacts_dir>/hinge.db)",
    )
    return parser


def _migrate_artifacts(argv: list[str]) -> int:
    parser = build_migrate_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2
    artifacts_dir = args.artifacts_dir
    if artifacts_dir is None:
        try:
            config = runner.load_config(args.config)
        except runner.ConfigError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        artifacts_dir = config.artifacts_dir
    try:
        report = importer.import_artifacts(
            artifacts_dir, db_path=args.db_path
        )
    except (db_mod.DatabaseError, db_mod.SchemaVersionError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for warning in report.warnings:
        print(warning, file=sys.stderr)
    print(report.format_summary())
    print(
        "Database: "
        + str(db_mod.resolve_db_path(artifacts_dir, args.db_path))
    )
    return 0


def _default_driver_factory() -> ui.AdbDriver:
    return ui.AdbDriver(ui.resolve_serial())


def _notify_run_summary(result: runner.RunResult) -> None:
    summary = ntfy.RunSummary(
        stop_reason=result.stop_reason,
        profiles_seen=result.profiles_seen,
        qualified=result.qualified,
        skipped=result.skipped,
        likes_sent=result.likes_sent,
        clean=result.stop_reason in runner.CLEAN_STOP_REASONS,
        log_path=result.log_path,
        run_id=result.run_id,
        compatibility_failures=tuple(result.compatibility_failures),
    )
    try:
        ntfy.send_run_summary(summary)
    except Exception:
        print("ntfy: run summary notification failed", file=sys.stderr)


@contextlib.contextmanager
def _dnd_session(
    driver: Any,
    config: runner.Config,
    progress: progress_mod.ProgressLog | None = None,
):
    if not config.enable_dnd:
        yield
        return
    guard = dnd.DndGuard(driver)
    if progress is not None:
        progress.log("Do Not Disturb: checking and enabling total silence…")
    guard.enable()
    if progress is not None:
        progress.log(
            "Do Not Disturb: total silence active"
            if guard.changed
            else "Do Not Disturb: total silence already active"
        )
    try:
        yield
    finally:
        if progress is not None:
            progress.log("Do Not Disturb: restoring previous filter…")
        guard.restore()


def main(
    argv: list[str] | None = None,
    *,
    driver_factory: Callable[[], Any] | None = None,
    sleep: Callable[[float], None] | None = None,
    clock: Callable[[], float] | None = None,
    ranker_factory: Callable[[runner.Config], Any] | None = None,
    qualifier_factory: Callable[[runner.Config], Any] | None = None,
    compatibility_factory: Callable[[runner.Config], Any] | None = None,
    standout_selector_factory: Callable[[runner.Config], Any] | None = None,
) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "replay-openers":
        return _replay_openers(raw_argv[1:])
    if raw_argv and raw_argv[0] == "migrate-artifacts":
        return _migrate_artifacts(raw_argv[1:])
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else 2

    progress = progress_mod.ProgressLog()
    if args.max is not None and args.max < 0:
        print("error: --max must be >= 0", file=sys.stderr)
        return 2

    try:
        config = runner.load_config(args.config)
    except runner.ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    max_likes = args.max if args.max is not None else config.max_likes
    max_likes_label = "unlimited" if max_likes is None else max_likes
    progress.log(
        f"Config: {args.config} | max_likes={max_likes_label} "
        f"| timeout={config.timeout_sec}s | artifacts={config.artifacts_dir}"
    )

    factory = driver_factory or _default_driver_factory
    debug_recorder = (
        debug_trace.DebugRecorder(config.artifacts_dir) if args.debug else None
    )
    if debug_recorder is not None:
        progress.log(
            "Debug: saving screenshots and UI snapshots to "
            f"{debug_recorder.directory}"
        )
    progress.log("Preflight: checking device and Hinge Discover…")
    preflight_started = time.monotonic()
    try:
        driver = factory()
        if debug_recorder is not None:
            driver = debug_trace.DebugDriver(
                driver,
                debug_recorder,
                limit_markers=config.limit_markers,
            )
        nodes = runner.preflight(driver, config)
        if debug_recorder is not None:
            driver.capture("preflight", nodes=nodes)
    except (ui.DeviceError, ui.AdbError, runner.PreflightError, OSError) as exc:
        progress.log(f"Preflight failed ({time.monotonic() - preflight_started:.2f}s)")
        print(f"error: {exc}", file=sys.stderr)
        return 2
    progress.log(f"Preflight OK ({time.monotonic() - preflight_started:.2f}s)")

    if args.inspect_profile:
        progress.log("Mode: profile inspection (read-only)")
        active_qualifier = (
            qualifier_factory(config)
            if qualifier_factory is not None
            else runner.default_qualifier(config)
        )
        try:
            with _dnd_session(driver, config, progress):
                report = runner.inspect_profile(
                    driver,
                    config,
                    nodes=nodes,
                    qualifier=active_qualifier,
                    progress=progress,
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
        progress.log("Mode: dry run (read-only)")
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
        active_compatibility = (
            compatibility_factory(config)
            if compatibility_factory is not None
            else runner.default_compatibility(config)
        )
        try:
            with _dnd_session(driver, config, progress):
                report = runner.dry_run(
                    driver,
                    config,
                    nodes=nodes,
                    ranker=active_ranker,
                    qualifier=active_qualifier,
                    compatibility=active_compatibility,
                    progress=progress,
                )
        except (ui.AdbError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
        print(report.format())
        return 0 if report.stop_reason is None else 1

    progress.log("Mode: live run")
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
    active_compatibility = (
        compatibility_factory(config)
        if compatibility_factory is not None
        else runner.default_compatibility(config)
    )
    active_standout_selector = (
        standout_selector_factory(config)
        if standout_selector_factory is not None
        else None
    )
    try:
        with _dnd_session(driver, config, progress):
            result = runner.run(
                driver,
                config,
                max_likes=max_likes,
                sleep=sleep or time.sleep,
                clock=clock or time.monotonic,
                ranker=active_ranker,
                qualifier=active_qualifier,
                compatibility=active_compatibility,
                standout_selector=active_standout_selector,
                progress=progress,
            )
    except (ui.AdbError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    _notify_run_summary(result)

    print(result.format_summary())
    return 0 if result.stop_reason in runner.CLEAN_STOP_REASONS else 1

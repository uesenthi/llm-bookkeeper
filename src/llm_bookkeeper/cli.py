"""Command-line entry point for llm-bookkeeper."""

from __future__ import annotations

import argparse
import logging
import sys

from .config import ConfigError, check_directories, load_config

logger = logging.getLogger("llm_bookkeeper")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="app",
        description="File index & LLM lookup service (staging-to-target ingestion, "
        "indexing, glossary, image/face processing, duplicate detection, MCP server).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate the configuration and exit 0 on success",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="path to the TOML config file (default: $LLMBK_CONFIG or config/default.toml)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = build_parser().parse_args(argv)

    if not args.check:
        build_parser().print_help()
        return 0

    try:
        config = load_config(args.config)
        check_directories(config)
    except ConfigError as exc:
        logger.error("Config check failed: %s", exc)
        return 1

    logger.info(
        "Config check passed (config=%s, staging=%s, target=%s)",
        config.config_path,
        config.staging_dir,
        config.target_dir,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

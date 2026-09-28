"""
Structured logging configuration.

Logs to stdout in a consistent format suitable for Docker log collection.
Format: ISO-8601 timestamp  LEVEL  logger_name  message  [key=value ...]
"""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

# ---------------------------------------------------------------------------
# Formatter
# ---------------------------------------------------------------------------

_LOG_FORMAT = "%(asctime)s  %(levelname)-5s  %(name)s  %(message)s"
_DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class _ContextFilter(logging.Filter):
    """Adds contextual key=value pairs appended by StructuredLogger.bind()."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "_extra_ctx"):
            record._extra_ctx = {}  # type: ignore[attr-defined]
        return True


def _format_ctx(record: logging.LogRecord) -> str:
    ctx = getattr(record, "_extra_ctx", {})
    if not ctx:
        return ""
    parts = " ".join(f"{k}={v}" for k, v in ctx.items())
    return "  " + parts


class _StructuredFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        # Simplify logger name: yt_live_archiver.recorder -> recorder
        name = record.name
        if name.startswith("yt_live_archiver."):
            name = name[len("yt_live_archiver."):]

        asctime = self.formatTime(record, "%Y-%m-%d %H:%M:%S")
        level = f"{record.levelname:<5}"
        ctx = _format_ctx(record)
        msg = record.getMessage()

        return f"[{asctime}] {level} [{name}] {msg}{ctx}"


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------


def setup_logging(level: str = "INFO", log_file: str | Path | None = None) -> None:
    """Configure root logging to stdout and optionally a log file with the structured formatter."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setLevel(numeric_level)
    stdout_handler.setFormatter(_StructuredFormatter())
    stdout_handler.addFilter(_ContextFilter())

    root = logging.getLogger()
    root.setLevel(numeric_level)
    root.handlers.clear()
    root.addHandler(stdout_handler)

    target_log_file = log_file or os.environ.get("LOG_FILE", "")
    if target_log_file:
        try:
            log_path = Path(target_log_file)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                log_path,
                maxBytes=10 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            )
            file_handler.setLevel(numeric_level)
            file_handler.setFormatter(_StructuredFormatter())
            file_handler.addFilter(_ContextFilter())
            root.addHandler(file_handler)
        except Exception as exc:
            logging.warning(f"Failed to initialize log file {target_log_file}: {exc}")

    # Suppress noisy third-party loggers
    for name in (
        "googleapiclient",
        "googleapiclient.discovery",
        "googleapiclient.discovery_cache",
        "google.auth",
        "google.auth.transport",
        "urllib3",
        "httpx",
        "httpcore",
        "asyncio",
    ):
        logging.getLogger(name).setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# Bound logger helper
# ---------------------------------------------------------------------------


class BoundLogger:
    """A wrapper around a standard Logger that carries extra context fields.

    Usage:
        log = BoundLogger(logging.getLogger(__name__), video_id="abc123")
        log.info("recording_started")
        log.error("upload_failed", error=str(e))
    """

    def __init__(self, logger: logging.Logger, **ctx: object) -> None:
        self._logger = logger
        self._ctx = dict(ctx)

    def bind(self, **extra: object) -> BoundLogger:
        """Return a new BoundLogger with additional context."""
        merged = {**self._ctx, **extra}
        return BoundLogger(self._logger, **merged)

    def _log(self, level: int, msg: str, **extra: object) -> None:
        ctx = {**self._ctx, **extra}
        self._logger.log(level, msg, extra={"_extra_ctx": ctx})

    def debug(self, msg: str, **extra: object) -> None:
        self._log(logging.DEBUG, msg, **extra)

    def info(self, msg: str, **extra: object) -> None:
        self._log(logging.INFO, msg, **extra)

    def warning(self, msg: str, **extra: object) -> None:
        self._log(logging.WARNING, msg, **extra)

    def error(self, msg: str, **extra: object) -> None:
        self._log(logging.ERROR, msg, **extra)

    def exception(self, msg: str, **extra: object) -> None:
        ctx = {**self._ctx, **extra}
        self._logger.exception(msg, extra={"_extra_ctx": ctx})


def get_logger(name: str, **ctx: object) -> BoundLogger:
    """Get a BoundLogger with optional initial context."""
    return BoundLogger(logging.getLogger(name), **ctx)

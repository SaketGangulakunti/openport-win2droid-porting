"""Structured logging for OpenPort.

The CLI prints to stderr (ANSI-coloured on a TTY); every pipeline stage
logs through this module, never through ``print``.  The ring buffer
(:class:`PipelineTracker`) keeps recent events for any host that wants
to poll them.
"""
from __future__ import annotations

import logging
import logging.handlers
import sys
import time
from pathlib import Path

_LOGGER_NAME = "openport"
_configured = False


class _ColourFormatter(logging.Formatter):
    """Minimal ANSI colouring for terminal output (CLI mode)."""

    _COLOURS = {
        logging.DEBUG: "\033[2;37m",
        logging.INFO: "\033[1;34m",
        logging.WARNING: "\033[1;33m",
        logging.ERROR: "\033[1;31m",
        logging.CRITICAL: "\033[1;41m",
    }
    _RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        colour = self._COLOURS.get(record.levelno, "")
        base = super().format(record)
        return f"{colour}{base}{self._RESET}" if sys.stderr.isatty() else base


def setup_logging(log_dir: Path | None = None, level: int = logging.INFO, quiet_console: bool = False) -> logging.Logger:
    """Initialise the root OpenPort logger (idempotent).

    Args:
        log_dir: directory for rotating log files (``openport.log``).
        level: minimum level for handlers.
        quiet_console: suppress the console handler (quiet hosts).
    """
    global _configured
    logger = logging.getLogger(_LOGGER_NAME)
    if _configured:
        return logger
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    if not quiet_console:
        console = logging.StreamHandler(sys.stderr)
        console.setLevel(level)
        console.setFormatter(
            _ColourFormatter("%(asctime)s %(levelname)-8s %(name)s :: %(message)s", "%H:%M:%S")
        )
        logger.addHandler(console)

    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = logging.handlers.RotatingFileHandler(
            log_dir / "openport.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-8s %(name)s :: %(message)s", "%Y-%m-%d %H:%M:%S")
        )
        logger.addHandler(file_handler)

    _configured = True
    return logger


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a child logger of the OpenPort root."""
    root = logging.getLogger(_LOGGER_NAME)
    if not _configured:
        setup_logging()
    return root.getChild(name) if name else root


class PipelineTracker:
    """In-memory ring buffer of pipeline events (live log tail).

    Hosts can poll :meth:`recent` on a timer, or subscribe via
    :meth:`attach` for push updates.
    """

    def __init__(self, capacity: int = 5000) -> None:
        self.capacity = capacity
        self.events: list[tuple[float, str, str]] = []  # (timestamp, level, message)
        self._subscribers: list = []

    def attach(self, callback) -> None:  # callback(timestamp, level, message)
        self._subscribers.append(callback)

    def record(self, level: str, message: str) -> None:
        entry = (time.time(), level, message)
        self.events.append(entry)
        if len(self.events) > self.capacity:
            del self.events[: len(self.events) - self.capacity]
        for cb in self._subscribers:
            try:
                cb(*entry)
            except Exception:  # subscriber must never break the pipeline
                self._subscribers.remove(cb)

    def recent(self, last: int = 200) -> list[tuple[float, str, str]]:
        return self.events[-last:]


TRACKER = PipelineTracker()


class _TrackerHandler(logging.Handler):
    """Bridge stdlib logging records into the PipelineTracker."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            TRACKER.record(record.levelname, record.getMessage())
        except Exception:
            pass

"""Worker-only console and bounded private file logging."""

from contextlib import contextmanager
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import stat
import sys

import click

from .private_files import private_directory
from .terminal import symbols

LOGGER_NAME = "oshepherd.backends.supabase.worker"


class PrivateRotatingFileHandler(RotatingFileHandler):
    """Preserve private permissions on the initial file and after every rotation."""

    def _open(self):
        descriptor = os.open(
            self.baseFilename,
            os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600,
        )
        try:
            metadata = os.fstat(descriptor)
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_uid != os.getuid()
                or metadata.st_nlink != 1
                or stat.S_IMODE(metadata.st_mode) != 0o600
            ):
                raise ValueError("Worker log must be an owned private regular file")
            return os.fdopen(descriptor, "a", encoding="utf-8")
        except BaseException:
            os.close(descriptor)
            raise


class ConsoleFormatter(logging.Formatter):
    """Short readable lines for a terminal; the file keeps the JSON events."""

    def __init__(self, stream):
        super().__init__(datefmt="%H:%M:%S")
        self.stream = stream

    def format(self, record):
        time = click.style(self.formatTime(record, self.datefmt), dim=True)
        try:
            data = json.loads(record.getMessage())
        except ValueError:
            data = None
        if not isinstance(data, dict) or "event" not in data:
            level = ""
            if record.levelno >= logging.WARNING:
                level = click.style(record.levelname, fg="red", bold=True) + " "
            return f"{time}  {level}{super().format(record)}"
        event = data["event"].replace("_", " ")
        if record.levelno >= logging.WARNING:
            mark = click.style(symbols("✗", self.stream), fg="red", bold=True)
        elif event.endswith(("succeeded", "registered")):
            mark = click.style(symbols("✓", self.stream), fg="green", bold=True)
        else:
            mark = click.style(symbols("·", self.stream), dim=True)
        details = [data.get(key) for key in ("operation", "model", "error_code")]
        if "duration_ms" in data:
            details.append(f"{data['duration_ms'] / 1000:.1f}s")
        if "capacity" in data:
            details.append(f"capacity {data['capacity']}")
        if data.get("job_id"):
            details.append(click.style(f"job {str(data['job_id'])[:8]}", dim=True))
        return f"{time}  {mark} {event:<18} " + "  ".join(
            str(item) for item in details if item is not None
        )


@contextmanager
def worker_logging(session_file, level="info"):
    """Do not enable HTTP library logging or change the process's root logger."""
    session_path = Path(session_file).absolute()
    path = (
        session_path.with_suffix(".log")
        if session_path.suffix == ".json"
        else session_path.with_name(session_path.name + ".log")
    )
    private_directory(path.parent)
    file_handler = PrivateRotatingFileHandler(
        path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    console_handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
    file_handler.setFormatter(formatter)
    # Pipes, journals and scripts keep the full JSON lines.
    console_handler.setFormatter(
        ConsoleFormatter(console_handler.stream)
        if console_handler.stream.isatty()
        else formatter
    )
    logger = logging.getLogger(LOGGER_NAME)
    previous = logger.handlers[:], logger.level, logger.propagate
    logger.handlers = [console_handler, file_handler]
    logger.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    logger.propagate = False
    try:
        logger.info("Worker lifecycle log: %s", path)
        yield path
    finally:
        logger.handlers, previous_level, logger.propagate = previous
        logger.setLevel(previous_level)
        for handler in (console_handler, file_handler):
            handler.close()

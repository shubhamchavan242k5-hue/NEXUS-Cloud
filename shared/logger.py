"""
shared/logger.py
================
Centralised logging setup.  Import and call setup_logging() early in any
entry-point script (storage server, client, management command, etc.).

Log files are written to  logs/<component>.log  relative to the project root.
Console output is always enabled.
"""

import logging
import os
from logging.handlers import RotatingFileHandler

LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")


def setup_logging(component: str = "app", level: int = logging.DEBUG) -> logging.Logger:
    """
    Configure root logger with:
      - Console handler (INFO and above)
      - Rotating file handler (DEBUG and above, 5 MB per file, 3 backups)

    :param component: Short name used for the log file  (e.g. "node1", "client")
    :param level:     Minimum level for the file handler
    :returns:         Root logger (already configured)
    """
    os.makedirs(LOG_DIR, exist_ok=True)

    log_file = os.path.join(LOG_DIR, f"{component}.log")

    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    fmt = logging.Formatter(
        "[%(asctime)s] %(levelname)-8s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler – INFO+
    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    # Rotating file handler – DEBUG+
    fh = RotatingFileHandler(log_file, maxBytes=5_242_880, backupCount=3)
    fh.setLevel(level)
    fh.setFormatter(fmt)

    # Avoid duplicate handlers when called multiple times
    if not root.handlers:
        root.addHandler(ch)
        root.addHandler(fh)

    return root

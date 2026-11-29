"""
The logs folder: every log in one place, in the app's data folder (~/Library/Application Support/CH Trucking/logs):

    fights.log      one line per fight and what it learned
    inventory.log   sorting the inventory and the boat storage, step by step
    push.log        phone alerts sent (or why not)
    update.log      app updates
    crash.log       anything that crashed (the error and where), so it can be fixed
    engine.log      the fishing engine's own output (CH Fishing Beta)

Logs are kept small: a log past its size limit moves to <name>.old and starts again.
"""
import faulthandler
import os
import sys
import threading
import time
import traceback

LIMITS = {"fights.log": 300_000, "crash.log": 300_000}
DEFAULT_LIMIT = 200_000
OLD_NAMES = ("fights.log", "inventory.log", "push.log", "update.log")   # where they were before: the data folder
_moved = set()
_crash_fh = None


def base_dir():
    return os.environ.get("HC_DATA_DIR") or os.path.dirname(os.path.abspath(__file__))


def log_dir():
    d = os.path.join(base_dir(), "logs")
    try:
        os.makedirs(d, mode=0o700, exist_ok=True)
    except OSError:
        pass
    return d


def path(name):
    """Full path of a log in the logs folder (made if needed, an old copy from the data folder moved in once,
    rotated when it gets too big)."""
    d = log_dir()
    p = os.path.join(d, name)
    if name not in _moved:
        _moved.add(name)
        for suffix in ("", ".old"):
            old = os.path.join(base_dir(), name + suffix)
            new = p + suffix
            try:
                if os.path.isfile(old) and not os.path.exists(new):
                    os.replace(old, new)
            except OSError:
                pass
    try:
        if os.path.isfile(p) and os.path.getsize(p) > LIMITS.get(name, DEFAULT_LIMIT):
            os.replace(p, p + ".old")
    except OSError:
        pass
    return p


def write(name, line):
    """Append one line to a log. Never raises: a log line must never stop the app."""
    try:
        with open(path(name), "a") as fh:
            fh.write(line if line.endswith("\n") else line + "\n")
    except OSError:
        pass


def move_old_logs():
    for n in OLD_NAMES:
        path(n)


def crash(where, exc_type=None, exc=None, tb=None, version=""):
    """Write a crash (an error nothing caught) to crash.log."""
    try:
        text = "".join(traceback.format_exception(exc_type, exc, tb)) if exc_type else traceback.format_exc()
        write("crash.log", f"=== {time.strftime('%Y-%m-%d %H:%M:%S')} {version} crash in {where}\n{text.rstrip()}\n")
    except Exception:  # noqa: BLE001
        pass


def install_crash_log(version=""):
    """Errors nothing catches (main program and every thread) go to crash.log - and hard crashes (the Python
    process itself dying) too, through faulthandler."""
    global _crash_fh
    old_hook = sys.excepthook

    def hook(t, e, tb):
        if not issubclass(t, KeyboardInterrupt):
            crash("main", t, e, tb, version)
        old_hook(t, e, tb)
    sys.excepthook = hook

    def thook(args):
        if args.exc_type is not SystemExit:
            crash(f"thread {getattr(args.thread, 'name', '?')}", args.exc_type, args.exc_value, args.exc_traceback,
                  version)
    threading.excepthook = thook
    try:
        _crash_fh = open(path("crash.log"), "a")
        faulthandler.enable(file=_crash_fh, all_threads=True)
    except (OSError, ValueError, RuntimeError):
        pass

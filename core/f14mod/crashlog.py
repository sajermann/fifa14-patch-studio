"""The crash log (game patch "crash_log"): a DLL the game loads beside its executable, which writes a report of every
crash to crashlogs/ in the game folder. Source in core/crashlog, built by tools/build_crashlog.py into _native/."""
import os

PATH = 'dinput8.dll'  # the game loads this name from its own folder before the system's
_LIBRARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_native', PATH)


def library() -> bytes | None:
    """The DLL, or None when it was not built."""
    try:
        with open(_LIBRARY, 'rb') as f:
            return f.read()
    except OSError:
        return None

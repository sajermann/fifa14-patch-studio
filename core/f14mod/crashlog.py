"""The DLL the game loads beside its executable, with the game patches of OPTIONS, each switched on by itself in the file
beside it: the crash log (a report of every crash in crashlogs/, in the game folder), more substitutions, a bigger
bench and the sound without focus. Source in core/crashlog, built by tools/build_crashlog.py into _native/."""
import os

PATH = 'dinput8.dll'  # the game loads this name from its own folder before the system's
OPTIONS_PATH = 'f14_patches.ini'
OPTIONS = ('crash_log', 'more_substitutions', 'bigger_bench', 'background_sound')
_LIBRARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_native', PATH)


def options_file(on) -> bytes:
    """What the DLL reads: every option, 1 or 0."""
    return ('[patches]\r\n' + ''.join(f'{name}={int(name in on)}\r\n' for name in OPTIONS)).encode('ascii')


def library() -> bytes | None:
    """The DLL, or None when it was not built."""
    try:
        with open(_LIBRARY, 'rb') as f:
            return f.read()
    except OSError:
        return None

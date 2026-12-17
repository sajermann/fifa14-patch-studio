"""Builds core/native (Rust) and puts the library where f14mod loads it (core/f14mod/_native/).

    python tools/build_native.py            # build when cargo is installed; without it, say so and do nothing
    python tools/build_native.py --required # fail without cargo (the desktop build: the app ships the library)

Without the library the app still works: f14mod.dxt falls back to its numpy encoder (slower)."""
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CRATE = os.path.join(ROOT, 'core', 'native')
TARGET = os.path.join(ROOT, 'core', 'f14mod', '_native')
NAMES = {'win32': 'f14native.dll', 'darwin': 'libf14native.dylib'}


def cargo() -> str | None:
    found = shutil.which('cargo')
    home = os.path.join(os.path.expanduser('~'), '.cargo', 'bin', 'cargo' + ('.exe' if os.name == 'nt' else ''))
    return found or (home if os.path.isfile(home) else None)


def main() -> int:
    required = '--required' in sys.argv
    exe = cargo()
    if exe is None:
        print('cargo not found: the native library is not built (the app uses the slower numpy encoder)')
        return 1 if required else 0
    result = subprocess.run([exe, 'build', '--release', '--manifest-path', os.path.join(CRATE, 'Cargo.toml')])
    if result.returncode != 0:
        print('the native library did not build (the app uses the slower numpy encoder)')
        return 1 if required else 0
    name = NAMES.get(sys.platform, 'libf14native.so')
    os.makedirs(TARGET, exist_ok=True)
    built = os.path.join(CRATE, 'target', 'release', name)
    target = os.path.join(TARGET, name)
    try:
        if not os.path.isfile(target) or os.path.getmtime(target) < os.path.getmtime(built):
            shutil.copy2(built, target)
    except PermissionError:  # in use by a running backend: it keeps the one it loaded
        print(f'{target} is in use: restart the backend to load the new one')
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""Builds core/crashlog (C, 32-bit like the game) and puts the library where f14mod reads it (core/f14mod/_native/).

    python tools/build_crashlog.py            # build when it changed and the Visual Studio tools are installed
    python tools/build_crashlog.py --required # fail without them (the desktop build: the app ships the library)

The same library has the match options of the Patches screen (more substitutions, bigger bench) and the sound
without focus. Without it the app still
works; only a patch with one of these options on does not build."""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, 'core', 'crashlog')
TARGET = os.path.join(ROOT, 'core', 'f14mod', '_native', 'dinput8.dll')
FILES = ('crashlog.c', 'match_rules.cpp', 'match_rules.hpp', 'background_sound.cpp', 'dinput8.def')


def vcvars() -> str | None:
    """The script that prepares the C++ x86 tools of the newest Visual Studio, or None."""
    base = os.environ.get('ProgramFiles(x86)', '')
    vswhere = os.path.join(base, 'Microsoft Visual Studio', 'Installer', 'vswhere.exe')
    if not os.path.isfile(vswhere):
        return None
    out = subprocess.run([vswhere, '-latest', '-products', '*', '-requires',
                          'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'],
                         capture_output=True, text=True).stdout.strip()
    path = os.path.join(out, 'VC', 'Auxiliary', 'Build', 'vcvarsall.bat') if out else ''
    return path if os.path.isfile(path) else None


def main() -> int:
    required = '--required' in sys.argv
    sources = [os.path.join(SOURCE, name) for name in FILES]
    if os.path.isfile(TARGET) and os.path.getmtime(TARGET) >= max(os.path.getmtime(p) for p in sources):
        return 0
    script = vcvars() if sys.platform == 'win32' else None
    if script is None:
        print('Visual Studio C++ tools not found: the crash log library is not built')
        return 1 if required else 0
    with tempfile.TemporaryDirectory() as out:
        with open(os.path.join(out, 'build.bat'), 'w', encoding='utf-8') as f:
            f.write(f'@echo off\nchcp 65001 >nul\ncall "{script}" x86 >nul 2>nul || exit /b 1\n'
                    f'cl /nologo /utf-8 /O2 /MT /W4 /EHsc /std:c++17 /LD crashlog.c match_rules.cpp background_sound.cpp /Fo"{out}\\\\" /Fe"{out}\\dinput8.dll" '
                    '/link /DEF:dinput8.def /SAFESEH:NO kernel32.lib || exit /b 1\n')
        built = os.path.join(out, 'dinput8.dll')
        result = subprocess.run(['cmd', '/d', '/c', os.path.join(out, 'build.bat')], cwd=SOURCE)
        if result.returncode != 0 or not os.path.isfile(built):
            print('the crash log library did not build')
            return 1 if required else 0
        os.makedirs(os.path.dirname(TARGET), exist_ok=True)
        shutil.copyfile(built, TARGET)
    return 0


if __name__ == '__main__':
    sys.exit(main())

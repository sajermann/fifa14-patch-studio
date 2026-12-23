# Crash log

A 32-bit `dinput8.dll` for the game folder (the "Crash log" option of the Patches screen). The game loads it as if it
were the system's DirectInput, and every call goes on to the real one. It writes to `crashlogs/` beside the game's
executable, one file per run (the newest 40 are kept):

- `<date>_<time>.txt`: when the game started, exceptions the program handled by itself, how the game closed;
- `<date>_<time>_CRASH.txt` and `.dmp`: the game crashed. Module and offset, registers, the bytes at that point, return
  addresses on the stack and the last 1024 files the game opened, newest first, with the missing ones marked.

An exception is written down at once as a crash, because the process may be gone right after. When the program handles
it and goes on, the file loses the `_CRASH` name and the minidump is deleted.

The file calls are watched from inside `CreateFile`, after its first instruction, so another DLL of the game folder can
still redirect files at the function's entry, whichever loads first.

Build with `python tools/build_crashlog.py` (Visual Studio Build Tools, C++ x86). The library goes to
`core/f14mod/_native/dinput8.dll` and is not kept in the repository.

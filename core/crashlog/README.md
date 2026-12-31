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

## Match options

The same library has two other options of the Patches screen, in `match_rules.cpp`: 5 substitutions (one more in extra
time) and 12 players on the bench. `f14_patches.ini`, written beside it, says which options are on; each works
without the others, and a library without that file only keeps the crash log.

Only entries of the game's function tables are replaced, never its code. What was in each entry is kept and called, so
another DLL of the game folder can use the same ones, whichever loads first. A DLL that sets up a Kick Off match with
rules of its own puts the variable `F14_MATCH_RULES` in the process' environment while that match lasts, and these
options leave it alone.

## Sound without focus

Another option of the Patches screen, in `background_sound.cpp`. The game mutes itself when its window loses the focus;
the entry of the function table that does it is replaced by one that does nothing. In an executable that is not the known
one nothing is changed.

Build with `python tools/build_crashlog.py` (Visual Studio Build Tools, C++ x86). The library goes to
`core/f14mod/_native/dinput8.dll` and is not kept in the repository.

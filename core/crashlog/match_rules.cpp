// The "More substitutions" and "Bigger bench" options of the Patches screen: 5 substitutions and one more in extra time,
// and 12 players on the bench, in the game's own matches.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <initializer_list>

extern "C" void crashlog_say(const char *line); // does nothing with the crash log off
extern "C" void start_match_rules(int more_substitutions, int bigger_bench);

namespace {
bool more_substitutions, bigger_bench;
SRWLOCK line_lock = SRWLOCK_INIT;

#include "match_rules.hpp"

void note(const char *format, ...)
{
    static char line[512];
    AcquireSRWLockExclusive(&line_lock);
    va_list args;
    va_start(args, format);
    _vsnprintf_s(line, sizeof line, _TRUNCATE, format, args);
    va_end(args);
    crashlog_say(line);
    ReleaseSRWLockExclusive(&line_lock);
}

// Another DLL of the game folder that sets up a Kick Off match with rules of its own says so in this variable of the
// process: that match is left to it.
bool match_of_another()
{
    char value[4];
    return GetEnvironmentVariableA("F14_MATCH_RULES", value, sizeof value) != 0;
}

void rules_for(bool kick_off, Rules &rules)
{
    if (kick_off && match_of_another()) return;
    if (more_substitutions) rules.subs = 5, rules.extra = true;
    if (bigger_bench) rules.bench = max_bench;
}

DWORD WINAPI install(void *)
{
    game = reinterpret_cast<BYTE *>(GetModuleHandleW(nullptr));
    const ULONGLONG deadline = GetTickCount64() + 180000;
    while (!rules_ready() && GetTickCount64() < deadline) Sleep(250);
    if (rules_ready()) Sleep(15000); // the game's protection looks at its memory while it starts
    note(install_rules() ? "match rules: substitutions %s, bench %s" : "match rules: not the known executable, off",
         more_substitutions ? "5 + 1" : "the game's", bigger_bench ? "12" : "the game's");
    return 0;
}
}

extern "C" void start_match_rules(int substitutions, int bench)
{
    more_substitutions = substitutions != 0;
    bigger_bench = bench != 0;
    if (more_substitutions || bigger_bench) CloseHandle(CreateThread(nullptr, 0, install, nullptr, 0, nullptr));
}

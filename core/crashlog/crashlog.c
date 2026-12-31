/*
 * crashlog: a dinput8.dll proxy for FIFA 14 (32-bit) that records every crash on its own.
 *
 * Put dinput8.dll next to fifa14.exe. The game loads it as if it were the system's DirectInput (every call goes to
 * the real one in the system folder). Each run writes crashlogs\<date>_<time>.txt next to the exe:
 *   - when the game started and the last files it opened (a ring of recent CreateFile calls,
 *     with the ones that could not be opened marked);
 *   - the crash (the first serious exception: the protection's illegal instructions do not count), with
 *     module+offset, registers, the bytes at the faulting address and the return addresses found on the stack,
 *     plus a minidump crashlogs\<date>_<time>.dmp; the file is renamed
 *     <date>_<time>_CRASH.txt;
 *   - an exception the program itself handles (a guarded read of memory that is gone) is not a crash: once the
 *     thread is seen going on, the file gets its name back and the minidump is deleted;
 *   - how the game closed, when it says so.
 * Only the newest MAX_SESSIONS runs are kept.
 *
 * f14_patches.ini beside it says which options are on; without that file, only the crash log. match_rules.cpp has the
 * match options (more substitutions and a bigger bench) and background_sound.cpp the sound without focus.
 *
 * The file calls are watched from inside CreateFile, after its "mov edi, edi": the usual hot-patch place at the start
 * stays free for other DLLs of the game folder that redirect files. They run first, in any load order, and the path
 * kept here is the file really opened.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <dbghelp.h>
#include <intrin.h>
#include <stdio.h>
#include <wchar.h>

#pragma comment(lib, "dbghelp.lib")

#define RECENT_FILES 1024
#define MAX_FIRST_CHANCE 20
#define MAX_SESSIONS 40
#define STACK_WORDS 1024
#define STACK_HITS 48

/* ---- proxy: the real dinput8 ----------------------------------------------------------------------------------- */

static HMODULE real;
static FARPROC p_DirectInput8Create, p_DllCanUnloadNow, p_DllGetClassObject, p_DllRegisterServer,
    p_DllUnregisterServer, p_GetdfDIJoystick;

static void load_real(void)
{
    wchar_t path[MAX_PATH];
    UINT n = GetSystemDirectoryW(path, MAX_PATH);
    if (!n || n > MAX_PATH - 16)
        return;
    wcscat_s(path, MAX_PATH, L"\\dinput8.dll");
    real = LoadLibraryW(path);
    if (!real)
        return;
    p_DirectInput8Create = GetProcAddress(real, "DirectInput8Create");
    p_DllCanUnloadNow = GetProcAddress(real, "DllCanUnloadNow");
    p_DllGetClassObject = GetProcAddress(real, "DllGetClassObject");
    p_DllRegisterServer = GetProcAddress(real, "DllRegisterServer");
    p_DllUnregisterServer = GetProcAddress(real, "DllUnregisterServer");
    p_GetdfDIJoystick = GetProcAddress(real, "GetdfDIJoystick");
}

__declspec(naked) void proxy_DirectInput8Create(void) { __asm jmp p_DirectInput8Create }
__declspec(naked) void proxy_DllCanUnloadNow(void) { __asm jmp p_DllCanUnloadNow }
__declspec(naked) void proxy_DllGetClassObject(void) { __asm jmp p_DllGetClassObject }
__declspec(naked) void proxy_DllRegisterServer(void) { __asm jmp p_DllRegisterServer }
__declspec(naked) void proxy_DllUnregisterServer(void) { __asm jmp p_DllUnregisterServer }
__declspec(naked) void proxy_GetdfDIJoystick(void) { __asm jmp p_GetdfDIJoystick }

/* ---- the session log ------------------------------------------------------------------------------------------- */

static wchar_t log_dir[MAX_PATH], log_path[MAX_PATH], stamp[32];
static CRITICAL_SECTION log_lock;
static volatile LONG first_chance_count;

static void say(const char *fmt, ...)
{
    char buf[2048];
    va_list ap;
    int n;
    HANDLE h;
    DWORD w;
    va_start(ap, fmt);
    n = _vsnprintf_s(buf, sizeof buf, _TRUNCATE, fmt, ap);
    va_end(ap);
    if (n < 0)
        n = (int)strlen(buf);
    EnterCriticalSection(&log_lock);
    h = CreateFileW(log_path, FILE_APPEND_DATA, FILE_SHARE_READ | FILE_SHARE_WRITE, NULL, OPEN_ALWAYS,
                    FILE_ATTRIBUTE_NORMAL, NULL);
    if (h != INVALID_HANDLE_VALUE) {
        WriteFile(h, buf, (DWORD)n, &w, NULL);
        CloseHandle(h);
    }
    LeaveCriticalSection(&log_lock);
}

static void prune_sessions(void)
{
    /* names start with the date, so alphabetical = oldest first */
    wchar_t pattern[MAX_PATH], names[256][64], victim[MAX_PATH];
    WIN32_FIND_DATAW fd;
    HANDLE f;
    int count = 0, i, j, txt = 0;
    swprintf_s(pattern, MAX_PATH, L"%s\\*.*", log_dir);
    f = FindFirstFileW(pattern, &fd);
    if (f == INVALID_HANDLE_VALUE)
        return;
    do {
        if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) && wcslen(fd.cFileName) < 64 && count < 256)
            wcscpy_s(names[count++], 64, fd.cFileName);
    } while (FindNextFileW(f, &fd));
    FindClose(f);
    for (i = 1; i < count; i++)
        for (j = i; j > 0 && wcscmp(names[j - 1], names[j]) > 0; j--) {
            wchar_t t[64];
            wcscpy_s(t, 64, names[j]);
            wcscpy_s(names[j], 64, names[j - 1]);
            wcscpy_s(names[j - 1], 64, t);
        }
    for (i = 0; i < count; i++)
        if (wcsstr(names[i], L".txt"))
            txt++;
    for (i = 0; i < count && txt > MAX_SESSIONS; i++) {
        wchar_t base[64];
        wchar_t *dot;
        if (!wcsstr(names[i], L".txt"))
            continue;
        wcscpy_s(base, 64, names[i]);
        dot = wcschr(base, L'_');           /* <date>_<time>[_CRASH].txt: the run is the first 17 characters */
        if (dot && wcslen(base) >= 17)
            base[17] = 0;
        for (j = 0; j < count; j++)
            if (wcsncmp(names[j], base, 17) == 0) {
                swprintf_s(victim, MAX_PATH, L"%s\\%s", log_dir, names[j]);
                DeleteFileW(victim);
            }
        txt--;
    }
}

/* ---- recent files: a hook inside CreateFileW / CreateFileA --------------------------------------------- */

typedef struct {
    DWORD tick, thread, error; /* error: why it could not be opened, 0 = opened */
    wchar_t path[200];
} recent_t;

static recent_t recent[RECENT_FILES];
static volatile LONG recent_next;
static LONG recent_reported; /* files already listed by an earlier report */
static __declspec(thread) int inside_a; /* CreateFileA calls CreateFileW: the file is kept once */

typedef HANDLE(WINAPI *create_w_t)(LPCWSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef HANDLE(WINAPI *create_a_t)(LPCSTR, DWORD, DWORD, LPSECURITY_ATTRIBUTES, DWORD, DWORD, HANDLE);
typedef LPTOP_LEVEL_EXCEPTION_FILTER(WINAPI *set_filter_t)(LPTOP_LEVEL_EXCEPTION_FILTER);
static create_w_t real_create_w;
static create_a_t real_create_a;
static set_filter_t real_set_filter;

/* Keeps the path and returns its place, or NULL when it is not kept. */
static recent_t *remember(const wchar_t *path)
{
    LONG k, last = recent_next;
    if (path && path[0] == L'\\' && path[1] == L'\\' && (path[2] == L'.' || path[2] == L'?') && path[3] == L'\\')
        return NULL; /* devices (controllers, debugger probes) */
    if (path && last > 0 && wcsncmp(recent[(last - 1) % RECENT_FILES].path, path, 199) == 0) {
        recent[(last - 1) % RECENT_FILES].tick = GetTickCount();
        return &recent[(last - 1) % RECENT_FILES];
    }
    k = (InterlockedIncrement(&recent_next) - 1) % RECENT_FILES;
    recent[k].tick = GetTickCount();
    recent[k].thread = GetCurrentThreadId();
    recent[k].error = 0;
    wcsncpy_s(recent[k].path, 200, path ? path : L"(null)", _TRUNCATE);
    return &recent[k];
}

static HANDLE WINAPI hook_create_w(LPCWSTR name, DWORD a, DWORD s, LPSECURITY_ATTRIBUTES sa, DWORD c, DWORD f,
                                   HANDLE t)
{
    recent_t *kept = NULL;
    HANDLE h;
    if (name && !inside_a && !wcsstr(name, L"crashlogs"))
        kept = remember(name);
    h = real_create_w(name, a, s, sa, c, f, t);
    if (kept)
        kept->error = h == INVALID_HANDLE_VALUE ? GetLastError() : 0;
    return h;
}

static HANDLE WINAPI hook_create_a(LPCSTR name, DWORD a, DWORD s, LPSECURITY_ATTRIBUTES sa, DWORD c, DWORD f,
                                   HANDLE t)
{
    wchar_t w[200];
    recent_t *kept = NULL;
    HANDLE h;
    if (name) {
        MultiByteToWideChar(CP_ACP, 0, name, -1, w, 200);
        w[199] = 0;
        kept = remember(w);
    }
    inside_a = 1;
    h = real_create_a(name, a, s, sa, c, f, t);
    inside_a = 0;
    if (kept)
        kept->error = h == INVALID_HANDLE_VALUE ? GetLastError() : 0;
    return h;
}

/* Windows functions start with "mov edi, edi" (8B FF) after 5 bytes of padding: the padding becomes
   "jmp hook" and the mov a short jump back to it; the original goes on at function + 2. */
static void *hotpatch(const char *dll, const char *name, void *hook)
{
    BYTE *fn = (BYTE *)GetProcAddress(GetModuleHandleA(dll), name);
    DWORD old;
    int i;
    if (!fn)
        return NULL;
    if (fn[0] == 0xFF && fn[1] == 0x25) /* kernel32 stub "jmp [import]": follow it */
        fn = **(BYTE ***)(fn + 2);
    if (fn[0] != 0x8B || fn[1] != 0xFF)
        return NULL;
    for (i = 1; i <= 5; i++)
        if (fn[-i] != 0xCC && fn[-i] != 0x90)
            return NULL;
    if (!VirtualProtect(fn - 5, 7, PAGE_EXECUTE_READWRITE, &old))
        return NULL;
    fn[-5] = 0xE9;
    *(DWORD *)(fn - 4) = (DWORD)((BYTE *)hook - fn);
    *(WORD *)fn = 0xF9EB; /* jmp short -7 */
    VirtualProtect(fn - 5, 7, old, &old);
    FlushInstructionCache(GetCurrentProcess(), fn - 5, 7);
    return fn + 2;
}

/* Bytes of the instruction at p when it can run from another address, 0 when it is not one of the known ones. */
static int movable(const BYTE *p)
{
    if (p[0] >= 0x50 && p[0] <= 0x57) /* push reg */
        return 1;
    if (p[0] == 0x8B && (p[1] & 0xC0) == 0xC0) /* mov reg, reg */
        return 2;
    if (p[0] == 0x8B && (p[1] & 0xC7) == 0x45) /* mov reg, [ebp + n] */
        return 3;
    if (p[0] == 0x83 && (p[1] == 0xE4 || p[1] == 0xEC)) /* and esp, n / sub esp, n */
        return 3;
    if (p[0] == 0x81 && p[1] == 0xEC) /* sub esp, n32 */
        return 6;
    if (p[0] == 0x6A) /* push n */
        return 2;
    return 0;
}

/* Hooks a Windows function after its leading "mov edi, edi", which stays as it is (with the padding before it) for
   other DLLs. The instructions the jump covers move to a small block that then goes on in the function. NULL, with
   nothing changed, when the code there is not known. */
static void *hook_inside(const char *name, void *hook, void **original)
{
    static const char *modules[] = {"kernelbase.dll", "kernel32.dll", "ntdll.dll"};
    int m;
    for (m = 0; m < 3; m++) {
        HMODULE mod = GetModuleHandleA(modules[m]);
        BYTE *fn = mod ? (BYTE *)GetProcAddress(mod, name) : NULL, *body, *moved;
        LONG64 before, after;
        DWORD old;
        int size = 0, n;
        if (!fn || !((fn[0] == 0x8B && fn[1] == 0xFF) || (fn[0] == 0xEB && fn[1] == 0xF9)))
            continue; /* EB F9: another DLL is already in the hot-patch place */
        body = fn + 2;
        while (size < 5 && (n = movable(body + size)) != 0)
            size += n;
        if (size < 5 || size > 8)
            continue;
        moved = (BYTE *)VirtualAlloc(NULL, 32, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE);
        if (!moved)
            continue;
        memcpy(moved, body, size);
        moved[size] = 0xE9;
        *(DWORD *)(moved + size + 1) = (DWORD)((body + size) - (moved + size + 5));
        if (!VirtualProtect(body, 8, PAGE_EXECUTE_READWRITE, &old)) {
            VirtualFree(moved, 0, MEM_RELEASE);
            continue;
        }
        memcpy(&before, body, 8);
        after = before;
        ((BYTE *)&after)[0] = 0xE9;
        *(DWORD *)((BYTE *)&after + 1) = (DWORD)((BYTE *)hook - (body + 5));
        /* the caller needs the way back before the hook can run */
        *original = moved;
        InterlockedExchange64((volatile LONG64 *)body, after);
        VirtualProtect(body, 8, old, &old);
        FlushInstructionCache(GetCurrentProcess(), body, 8);
        return moved;
    }
    return NULL;
}

/* ---- crash reports ------------------------------------------------------------------------------------------- */

static int module_of(DWORD addr, wchar_t *name, size_t size, DWORD *offset)
{
    HMODULE m;
    wchar_t full[MAX_PATH];
    const wchar_t *slash;
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
                            (LPCWSTR)(ULONG_PTR)addr, &m))
        return 0;
    if (!GetModuleFileNameW(m, full, MAX_PATH))
        return 0;
    slash = wcsrchr(full, L'\\');
    wcsncpy_s(name, size, slash ? slash + 1 : full, _TRUNCATE);
    *offset = addr - (DWORD)(ULONG_PTR)m;
    return 1;
}

static void where(char *out, size_t size, DWORD addr)
{
    wchar_t mod[64];
    DWORD off;
    if (module_of(addr, mod, 64, &off))
        _snprintf_s(out, size, _TRUNCATE, "%08X = %ls+0x%X", addr, mod, off);
    else
        _snprintf_s(out, size, _TRUNCATE, "%08X", addr);
}

static int is_code(DWORD addr)
{
    MEMORY_BASIC_INFORMATION mi;
    if (addr < 0x10000 || !VirtualQuery((LPCVOID)(ULONG_PTR)addr, &mi, sizeof mi))
        return 0;
    return mi.State == MEM_COMMIT && (mi.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE |
                                                    PAGE_EXECUTE_WRITECOPY)) && mi.Type == MEM_IMAGE;
}

static int readable(DWORD addr, DWORD size)
{
    MEMORY_BASIC_INFORMATION mi;
    if (!VirtualQuery((LPCVOID)(ULONG_PTR)addr, &mi, sizeof mi) || mi.State != MEM_COMMIT ||
        (mi.Protect & (PAGE_NOACCESS | PAGE_GUARD)))
        return 0;
    return addr + size <= (DWORD)(ULONG_PTR)mi.BaseAddress + mi.RegionSize;
}

static const char *code_name(DWORD code)
{
    switch (code) {
    case EXCEPTION_ACCESS_VIOLATION: return "ACCESS_VIOLATION";
    case EXCEPTION_ILLEGAL_INSTRUCTION: return "ILLEGAL_INSTRUCTION";
    case EXCEPTION_STACK_OVERFLOW: return "STACK_OVERFLOW";
    case EXCEPTION_INT_DIVIDE_BY_ZERO: return "INT_DIVIDE_BY_ZERO";
    case EXCEPTION_PRIV_INSTRUCTION: return "PRIV_INSTRUCTION";
    case EXCEPTION_ARRAY_BOUNDS_EXCEEDED: return "ARRAY_BOUNDS_EXCEEDED";
    case EXCEPTION_IN_PAGE_ERROR: return "IN_PAGE_ERROR";
    case 0xC0000409: return "STACK_BUFFER_OVERRUN";
    case 0xC0000374: return "HEAP_CORRUPTION";
    default: return NULL;
    }
}

static void report(EXCEPTION_POINTERS *ep, const char *kind)
{
    EXCEPTION_RECORD *er = ep->ExceptionRecord;
    CONTEXT *c = ep->ContextRecord;
    char at[160], tmp[160];
    const char *name = code_name(er->ExceptionCode);
    DWORD i, hits = 0, now = GetTickCount();
    LONG k, last;
    SYSTEMTIME st;

    GetLocalTime(&st);
    where(at, sizeof at, (DWORD)(ULONG_PTR)er->ExceptionAddress);
    say("\r\n==== %s %02d:%02d:%02d.%03d thread %u\r\n", kind, st.wHour, st.wMinute, st.wSecond, st.wMilliseconds,
        GetCurrentThreadId());
    say("code %08X %s at %s\r\n", er->ExceptionCode, name ? name : "", at);
    if (er->ExceptionCode == EXCEPTION_ACCESS_VIOLATION && er->NumberParameters >= 2)
        say("access: %s address %08X\r\n",
            er->ExceptionInformation[0] == 0 ? "read" : er->ExceptionInformation[0] == 1 ? "write" : "execute",
            (DWORD)er->ExceptionInformation[1]);
    say("EAX %08X EBX %08X ECX %08X EDX %08X ESI %08X EDI %08X\r\nEBP %08X ESP %08X EIP %08X EFL %08X\r\n",
        c->Eax, c->Ebx, c->Ecx, c->Edx, c->Esi, c->Edi, c->Ebp, c->Esp, c->Eip, c->EFlags);
    {
        DWORD regs[6] = {c->Eax, c->Ebx, c->Ecx, c->Edx, c->Esi, c->Edi};
        const char *rn[6] = {"EAX", "EBX", "ECX", "EDX", "ESI", "EDI"};
        for (i = 0; i < 6; i++)
            if (is_code(regs[i])) {
                where(tmp, sizeof tmp, regs[i]);
                say("  %s -> %s\r\n", rn[i], tmp);
            }
    }
    if (readable(c->Eip - 16, 48)) {
        BYTE *b = (BYTE *)(ULONG_PTR)(c->Eip - 16);
        say("bytes at EIP-16:");
        for (i = 0; i < 48; i++)
            say("%s%02X", i == 16 ? " [" : " ", b[i]);
        say("\r\n");
    }
    say("return addresses on the stack (ESP+offset):\r\n");
    for (i = 0; i < STACK_WORDS && hits < STACK_HITS; i++) {
        DWORD a = c->Esp + 4 * i, v;
        if (!readable(a, 4))
            break;
        v = *(DWORD *)(ULONG_PTR)a;
        if (is_code(v)) {
            where(tmp, sizeof tmp, v);
            say("  +%04X %s\r\n", 4 * i, tmp);
            hits++;
        }
    }
    last = recent_next;
    say("files opened last (newest first, seconds before this point): %d\r\n",
        last - recent_reported < RECENT_FILES ? last - recent_reported : RECENT_FILES);
    for (k = 0; k < RECENT_FILES && k < last - recent_reported; k++) {
        recent_t *r = &recent[(last - 1 - k) % RECENT_FILES];
        const char *failed = !r->error ? "" : r->error == ERROR_FILE_NOT_FOUND || r->error == ERROR_PATH_NOT_FOUND
                             ? "NOT FOUND " : "NOT OPENED ";
        if (r->path[0])
            say("  -%6.2fs t%-6u %s%ls\r\n", (now - r->tick) / 1000.0, r->thread, failed, r->path);
    }
    recent_reported = last;
}

static void write_dump(EXCEPTION_POINTERS *ep, LONG number)
{
    wchar_t path[MAX_PATH];
    HANDLE h;
    MINIDUMP_EXCEPTION_INFORMATION mei;
    swprintf_s(path, MAX_PATH, L"%s\\%s_%ld.dmp", log_dir, stamp, number);
    h = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE)
        return;
    mei.ThreadId = GetCurrentThreadId();
    mei.ExceptionPointers = ep;
    mei.ClientPointers = FALSE;
    MiniDumpWriteDump(GetCurrentProcess(), GetCurrentProcessId(), h,
                      (MINIDUMP_TYPE)(MiniDumpWithIndirectlyReferencedMemory | MiniDumpWithDataSegs |
                                      MiniDumpWithThreadInfo | MiniDumpWithUnloadedModules),
                      &mei, NULL, NULL);
    CloseHandle(h);
    say("minidump: %ls_%ld.dmp\r\n", stamp, number);
}

/* FIFA 14 does not crash through the unhandled filter (its own handler breaks the chain: 0xC00001A5 follows), so a
   serious exception is reported at once, as a crash: the process may be gone right after. It is taken back when its
   thread is seen out of the exception and the process still lives a while later. Out of it: Windows unwinds the stack
   to a frame above the fault (RtlUnwind, how every handler takes over), or the stack is seen above that point. */
#define KNOWN_PLACES 64
#define DOUBTS 8 /* threads with an exception at the same time */
#define WATCH_FAST_MS 50
#define WATCH_SLOW_MS 1000
#define DOUBT_MS 10000
#define SETTLE_MS 3000 /* a program may also handle its crash only to close itself */

typedef struct {
    volatile LONG open;    /* an exception not yet known to be handled */
    LONG number;
    int reported;          /* full report, minidump and _CRASH name done */
    DWORD thread, esp, place, tick;
    volatile LONG left;    /* seen out of the exception */
    DWORD left_tick;
    HANDLE handle;
    EXCEPTION_RECORD record;
    CONTEXT context;
} doubt_t;

static doubt_t doubts[DOUBTS];
static LONG doubt_number;

static void *real_unwind;

/* No lock: runs in the middle of an exception, on the thread that has it. */
static void __cdecl note_unwind(DWORD frame)
{
    DWORD self = GetCurrentThreadId();
    int i;
    for (i = 0; i < DOUBTS; i++)
        if (doubts[i].open && doubts[i].thread == self && frame >= doubts[i].esp && !doubts[i].left) {
            doubts[i].left_tick = GetTickCount();
            InterlockedExchange(&doubts[i].left, 1);
        }
}

/* RtlUnwind finds its caller by the stack: it has to be entered exactly as it was called. */
static __declspec(naked) void hook_unwind(void)
{
    __asm {
        pushfd
        pushad
        cld
        mov eax, [esp + 40] /* TargetFrame: 32 of pushad, 4 of pushfd, 4 of the return address */
        push eax
        call note_unwind
        add esp, 4
        popad
        popfd
        jmp real_unwind
    }
}

static CRITICAL_SECTION doubt_lock;
static volatile LONG reporting_thread;
static HANDLE doubt_event;
static struct { DWORD at; LONG times; } known[KNOWN_PLACES]; /* places whose exceptions the program handles */
static int known_count;
static LPTOP_LEVEL_EXCEPTION_FILTER game_filter;

static int known_place(DWORD at)
{
    int i;
    for (i = 0; i < known_count; i++)
        if (known[i].at == at)
            return i;
    return -1;
}

static void rename_log(const wchar_t *suffix)
{
    wchar_t to[MAX_PATH];
    swprintf_s(to, MAX_PATH, L"%s\\%s%s.txt", log_dir, stamp, suffix);
    EnterCriticalSection(&log_lock);
    if (wcscmp(to, log_path) && MoveFileW(log_path, to))
        wcscpy_s(log_path, MAX_PATH, to);
    LeaveCriticalSection(&log_lock);
}

/* The functions below run with doubt_lock held. */
static int open_doubts(int reported_only)
{
    int i, n = 0;
    for (i = 0; i < DOUBTS; i++)
        n += doubts[i].open && (doubts[i].reported || (!reported_only && !doubts[i].left));
    return n;
}

static void report_doubt(doubt_t *d, const char *kind)
{
    EXCEPTION_POINTERS ep;
    ep.ExceptionRecord = &d->record;
    ep.ContextRecord = &d->context;
    d->reported = 1;
    report(&ep, kind);
    rename_log(L"_CRASH");
    write_dump(&ep, d->number);
}

static void doubt_handled(doubt_t *d)
{
    wchar_t dump[MAX_PATH];
    int k = known_place(d->place);
    if (k < 0 && known_count < KNOWN_PLACES) {
        k = known_count++;
        known[k].at = d->place;
        known[k].times = 0;
    }
    if (k >= 0)
        known[k].times++;
    InterlockedExchange(&d->open, 0);
    if (d->reported) {
        say("not a crash (thread %u): the program handled it and went on; the next ones at this place are only "
            "counted\r\n", d->thread);
        swprintf_s(dump, MAX_PATH, L"%s\\%s_%ld.dmp", log_dir, stamp, d->number);
        DeleteFileW(dump);
        if (!open_doubts(1))
            rename_log(L"");
        recent_reported = 0; /* a later crash lists every file again */
    }
    if (d->handle)
        CloseHandle(d->handle);
    d->handle = NULL;
}

static void take_exception(EXCEPTION_POINTERS *ep, int unhandled)
{
    DWORD self = GetCurrentThreadId(), place = (DWORD)(ULONG_PTR)ep->ExceptionRecord->ExceptionAddress;
    doubt_t *mine = NULL, *room = NULL;
    int i, same_place = 0;
    if ((DWORD)reporting_thread == self)
        return; /* raised by the report itself */
    EnterCriticalSection(&doubt_lock);
    InterlockedExchange(&reporting_thread, (LONG)self);
    for (i = 0; i < DOUBTS; i++) {
        doubt_t *d = &doubts[i];
        /* the same thread at the same depth or above: it had left the earlier one */
        if (d->open && !unhandled && d->thread == self && ep->ContextRecord->Esp >= d->esp)
            doubt_handled(d);
        if (d->open && d->thread == self)
            mine = d;
        if (d->open && d->place == place)
            same_place = 1;
        if (!d->open && !room)
            room = d;
    }
    if (mine && unhandled) {
        if (!mine->reported)
            report_doubt(mine, "CRASH");
    } else if (mine || !room) {
        if (InterlockedIncrement(&first_chance_count) <= MAX_FIRST_CHANCE)
            report(ep, "exception while another one was open");
    } else {
        room->number = ++doubt_number;
        room->reported = 0;
        room->thread = self;
        room->esp = ep->ContextRecord->Esp;
        room->place = place;
        room->tick = GetTickCount();
        room->left = 0;
        room->record = *ep->ExceptionRecord;
        room->context = *ep->ContextRecord;
        room->handle = OpenThread(THREAD_SUSPEND_RESUME | THREAD_GET_CONTEXT | SYNCHRONIZE, FALSE, self);
        InterlockedExchange(&room->open, 1);
        if (unhandled || (known_place(place) < 0 && !same_place))
            report_doubt(room, "CRASH");
        SetEvent(doubt_event);
    }
    InterlockedExchange(&reporting_thread, 0);
    LeaveCriticalSection(&doubt_lock);
}

/* Has the thread left the exception? Nothing that takes a lock may run while it is suspended. */
static int thread_went_on(const doubt_t *d)
{
    CONTEXT c;
    BOOL ok;
    if (!d->handle)
        return 0;
    if (WaitForSingleObject(d->handle, 0) == WAIT_OBJECT_0)
        return 1; /* the thread ended and the process did not */
    c.ContextFlags = CONTEXT_CONTROL;
    if (SuspendThread(d->handle) == (DWORD)-1)
        return 0;
    ok = GetThreadContext(d->handle, &c);
    ResumeThread(d->handle);
    return ok && c.Esp >= d->esp;
}

static DWORD WINAPI watch_doubts(LPVOID unused)
{
    (void)unused;
    for (;;) {
        DWORD wait = INFINITE;
        int i;
        EnterCriticalSection(&doubt_lock);
        InterlockedExchange(&reporting_thread, (LONG)GetCurrentThreadId());
        for (i = 0; i < DOUBTS; i++) {
            doubt_t *d = &doubts[i];
            int old;
            if (!d->open)
                continue;
            old = GetTickCount() - d->tick >= DOUBT_MS;
            if (!d->left && thread_went_on(d)) {
                d->left_tick = GetTickCount();
                InterlockedExchange(&d->left, 1);
            }
            if (d->left && GetTickCount() - d->left_tick >= SETTLE_MS) {
                doubt_handled(d);
                continue;
            }
            if (old && !d->left && !d->reported)
                report_doubt(d, "CRASH (at a place where earlier ones were handled)");
            if (!old || d->left)
                wait = WATCH_FAST_MS;
            else if (wait == INFINITE)
                wait = WATCH_SLOW_MS;
        }
        InterlockedExchange(&reporting_thread, 0);
        LeaveCriticalSection(&doubt_lock);
        WaitForSingleObject(doubt_event, wait);
    }
}

static LONG WINAPI our_filter(EXCEPTION_POINTERS *ep)
{
    take_exception(ep, 1);
    return game_filter ? game_filter(ep) : EXCEPTION_CONTINUE_SEARCH;
}

/* the game sets its own filter (it writes FIFACrashDump_*.dmp): keep ours in front and call the game's after */
static LPTOP_LEVEL_EXCEPTION_FILTER WINAPI hook_set_filter(LPTOP_LEVEL_EXCEPTION_FILTER f)
{
    LPTOP_LEVEL_EXCEPTION_FILTER before = game_filter;
    if (f != our_filter)
        game_filter = f;
    return before;
}

/* The game's copy protection raises illegal / privileged instructions on purpose while it starts: not logged. */
static LONG WINAPI first_chance(EXCEPTION_POINTERS *ep)
{
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    if (code_name(code) && code != EXCEPTION_ILLEGAL_INSTRUCTION && code != EXCEPTION_PRIV_INSTRUCTION)
        take_exception(ep, 0);
    return EXCEPTION_CONTINUE_SEARCH;
}

/* ---- how the game closes ------------------------------------------------------------------------------------- */

typedef BOOL(WINAPI *terminate_t)(HANDLE, UINT);
static terminate_t real_terminate;
static volatile LONG closing;

static void say_closing(const char *how)
{
    SYSTEMTIME st;
    int i;
    if (InterlockedExchange(&closing, 1))
        return;
    GetLocalTime(&st);
    for (i = 0; i < known_count; i++) {
        char at[160];
        where(at, sizeof at, known[i].at);
        say("handled by the program %d times: exception at %s\r\n", known[i].times, at);
    }
    say("\r\nexit %02d:%02d:%02d (%s)%s\r\n", st.wHour, st.wMinute, st.wSecond, how,
        open_doubts(0) ? " with an exception still open" : "");
}

static BOOL WINAPI hook_terminate(HANDLE process, UINT code)
{
    if (process == GetCurrentProcess() || GetProcessId(process) == GetCurrentProcessId()) {
        char how[160], at[128];
        where(at, sizeof at, (DWORD)(ULONG_PTR)_ReturnAddress());
        _snprintf_s(how, sizeof how, _TRUNCATE, "TerminateProcess, code %08X, from %s", code, at);
        say_closing(how);
    }
    return real_terminate(process, code);
}

/* ---- start / end --------------------------------------------------------------------------------------------- */

static DWORD WINAPI start(LPVOID unused)
{
    (void)unused;
    say("files tracked: CreateFileW %s, CreateFileA %s; filter hook %s; close hook %s; unwind hook %s\r\n", real_create_w ? "yes" : "no",
        real_create_a ? "yes" : "no", real_set_filter ? "yes" : "no",
        real_terminate ? "yes" : "no", real_unwind ? "yes" : "no");
    prune_sessions();
    return watch_doubts(NULL);
}

static void begin(HMODULE self)
{
    wchar_t exe[MAX_PATH], *slash;
    SYSTEMTIME st;
    InitializeCriticalSection(&log_lock);
    InitializeCriticalSection(&doubt_lock);
    doubt_event = CreateEventW(NULL, FALSE, FALSE, NULL);
    GetModuleFileNameW(NULL, exe, MAX_PATH);
    wcscpy_s(log_dir, MAX_PATH, exe);
    slash = wcsrchr(log_dir, L'\\');
    if (slash)
        *slash = 0;
    wcscat_s(log_dir, MAX_PATH, L"\\crashlogs");
    CreateDirectoryW(log_dir, NULL);
    GetLocalTime(&st);
    swprintf_s(stamp, 32, L"%04d-%02d-%02d_%02d-%02d-%02d", st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute,
               st.wSecond);
    swprintf_s(log_path, MAX_PATH, L"%s\\%s.txt", log_dir, stamp);
    say("crashlog 1.4 - game started %04d-%02d-%02d %02d:%02d:%02d\r\nexe: %ls\r\n", st.wYear, st.wMonth, st.wDay,
        st.wHour, st.wMinute, st.wSecond, exe);
    (void)self;

    hook_inside("CreateFileW", (void *)hook_create_w, (void **)&real_create_w);
    hook_inside("CreateFileA", (void *)hook_create_a, (void **)&real_create_a);
    hook_inside("RtlUnwind", (void *)hook_unwind, &real_unwind);
    AddVectoredExceptionHandler(1, first_chance);
    game_filter = SetUnhandledExceptionFilter(our_filter);
    real_set_filter = (set_filter_t)hotpatch("kernel32.dll", "SetUnhandledExceptionFilter",
                                             (void *)hook_set_filter);
    real_terminate = (terminate_t)hotpatch("kernel32.dll", "TerminateProcess", (void *)hook_terminate);
    CloseHandle(CreateThread(NULL, 0, start, NULL, 0, NULL));
}

void start_match_rules(int more_substitutions, int bigger_bench);
void start_background_sound(int on);
static int log_on;

void crashlog_say(const char *line)
{
    if (log_on)
        say("%s\r\n", line);
}

static int option(const wchar_t *name, int usual)
{
    wchar_t ini[MAX_PATH], *slash;
    GetModuleFileNameW(NULL, ini, MAX_PATH);
    slash = wcsrchr(ini, L'\\');
    if (!slash || slash + 1 - ini + 16 > MAX_PATH)
        return usual;
    wcscpy_s(slash + 1, MAX_PATH - (slash + 1 - ini), L"f14_patches.ini");
    return GetPrivateProfileIntW(L"patches", name, usual, ini) == 1;
}

BOOL WINAPI DllMain(HINSTANCE self, DWORD reason, LPVOID reserved)
{
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(self);
        load_real();
        log_on = option(L"crash_log", 1);
        if (log_on)
            begin(self);
        start_match_rules(option(L"more_substitutions", 0), option(L"bigger_bench", 0));
        start_background_sound(option(L"background_sound", 0));
    } else if (reason == DLL_PROCESS_DETACH && log_on) {
        say_closing(reserved ? "normal" : "unloaded");
    }
    return TRUE;
}

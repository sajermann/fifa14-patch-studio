// The "Sound without focus" option of the Patches screen: the game keeps its sound while its window is not in front.
// The game mutes itself. Its window procedure tells the audio listener that the focus was lost, and the listener queues
// the command that mutes the master volume. Only that entry of the listener's table is replaced; the one for the focus
// coming back, which takes the mute off, stays as it is.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstring>

extern "C" void crashlog_say(const char *line); // does nothing with the crash log off
extern "C" void start_background_sound(int on);

namespace {
constexpr DWORD image_base = 0x400000;
constexpr DWORD lost_slot = 0x3d03654, gained_slot = 0x3d03658;
constexpr DWORD on_lost = 0x1078fd0, on_gained = 0x1079020;
BYTE *game;

BYTE *address(DWORD va) { return game + (va - image_base); }

void __fastcall focus_lost(void *) {}

// The code is decrypted while the game starts: false until it can be read, and always in another executable.
// Both functions create the command and store its value: 1 mutes, 0 takes the mute off.
bool ready()
{
    __try {
        return *reinterpret_cast<void **>(address(lost_slot)) == address(on_lost) &&
               *reinterpret_cast<void **>(address(gained_slot)) == address(on_gained) &&
               !std::memcmp(address(on_lost), "\x6a\x01\x68", 3) &&
               !std::memcmp(address(on_lost + 0x21), "\xc6\x40\x04\x01", 4) &&
               !std::memcmp(address(on_gained), "\x6a\x01\x68", 3) &&
               !std::memcmp(address(on_gained + 0x21), "\xc6\x40\x04\x00", 4);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool install()
{
    if (!ready()) return false;
    void **slot = reinterpret_cast<void **>(address(lost_slot));
    DWORD old, unused;
    if (!VirtualProtect(slot, sizeof *slot, PAGE_READWRITE, &old)) return false;
    InterlockedExchangePointer(slot, reinterpret_cast<void *>(focus_lost));
    VirtualProtect(slot, sizeof *slot, old, &unused);
    return true;
}

DWORD WINAPI wait_for_game(void *)
{
    game = reinterpret_cast<BYTE *>(GetModuleHandleW(nullptr));
    const ULONGLONG deadline = GetTickCount64() + 180000;
    while (!ready() && GetTickCount64() < deadline) Sleep(100);
    crashlog_say(install() ? "sound without focus: on" : "sound without focus: not the known executable, off");
    return 0;
}
}

extern "C" void start_background_sound(int on)
{
    if (!on) return;
    if (const HANDLE thread = CreateThread(nullptr, 0, wait_for_game, nullptr, 0, nullptr)) CloseHandle(thread);
}

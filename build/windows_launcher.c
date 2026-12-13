// Small GUI launcher for the already extracted Windows distribution.
// CreateProcessW receives the exact runtime path, never a shell command.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>
#include <strsafe.h>

#define CAPACITY 32768
static wchar_t launcher[CAPACITY], interpreter[CAPACITY], command[CAPACITY];

int WINAPI wWinMain(HINSTANCE current, HINSTANCE previous, PWSTR arguments, int show) {
    (void)current;
    (void)previous;
    (void)show;
    STARTUPINFOW startup = { .cb = sizeof(STARTUPINFOW) };
    PROCESS_INFORMATION child = {0};
    DWORD code = 1;
    DWORD length = GetModuleFileNameW(NULL, launcher, CAPACITY);
    if (!length || length >= CAPACITY) goto error;
    wchar_t *separator = wcsrchr(launcher, L'\\');
    if (!separator) goto error;
    *separator = 0;
    if (FAILED(StringCchPrintfW(interpreter, CAPACITY, L"%ls\\runtime\\pythonw.exe", launcher)) ||
        FAILED(StringCchPrintfW(command, CAPACITY, L"\"%ls\" -I -B -X utf8 \"%ls\\runtime\\launch.py\" %ls",
                               interpreter, launcher, arguments))) goto error;
    if (!CreateProcessW(interpreter, command, NULL, NULL, FALSE, 0, NULL, NULL,
                        &startup, &child)) goto error;
    CloseHandle(child.hThread);
    if (WaitForSingleObject(child.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(child.hProcess, &code);
    CloseHandle(child.hProcess);
    return (int)code;

error:
    if (!*arguments) {
        MessageBoxW(NULL,
            L"BookTr se nepodařilo spustit. Rozbalte prosím celý soubor ZIP a ponechte složku runtime vedle BookTr.exe.",
            L"BookTr", MB_OK | MB_ICONERROR);
    }
    return 1;
}

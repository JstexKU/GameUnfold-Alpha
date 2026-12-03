/* Benign ordinary Windows PE, deliberately not an installer stub. */
#include <windows.h>
#include <wchar.h>
#include <string.h>

int main(void)
{
    static const wchar_t filename[] = L"launch-result.txt";
    static const char marker[] = "GU_GAMEUNFOLD_LAUNCH_OK";
    wchar_t path[32768];
    DWORD length = GetModuleFileNameW(NULL, path, ARRAYSIZE(path));
    if (length == 0 || length >= ARRAYSIZE(path))
        return 1;

    wchar_t *slash = wcsrchr(path, L'\\');
    if (slash == NULL || (size_t)(slash + 1 - path) + ARRAYSIZE(filename) > ARRAYSIZE(path))
        return 2;
    memcpy(slash + 1, filename, sizeof(filename));

    HANDLE file = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_NEW,
                              FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return 3;
    DWORD written = 0;
    BOOL ok = WriteFile(file, marker, sizeof(marker) - 1, &written, NULL);
    BOOL closed = CloseHandle(file);
    if (!ok || !closed || written != sizeof(marker) - 1)
        return 4;
    Sleep(120000);
    return 0;
}

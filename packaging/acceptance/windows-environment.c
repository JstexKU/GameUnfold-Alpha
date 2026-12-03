/* Independent Windows PE: persist actual observations even without a console. */
#include <windows.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>

static int write_report(const char *report)
{
    static const wchar_t filename[] = L"env-result.txt";
    wchar_t path[32768];
    DWORD length = GetModuleFileNameW(NULL, path, ARRAYSIZE(path));
    if (!length || length >= ARRAYSIZE(path))
        return 0;
    wchar_t *slash = wcsrchr(path, L'\\');
    if (!slash || (size_t)(slash + 1 - path) + ARRAYSIZE(filename) > ARRAYSIZE(path))
        return 0;
    memcpy(slash + 1, filename, sizeof(filename));
    HANDLE file = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_NEW,
                              FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE)
        return 0;
    DWORD written = 0, count = (DWORD)strlen(report);
    BOOL ok = WriteFile(file, report, count, &written, NULL);
    BOOL closed = CloseHandle(file);
    return ok && closed && written == count;
}

int main(int argc, char **argv)
{
    char value[256] = {0};
    const char *report = "GU_ENV_BAD_ARGUMENTS\n";
    int code = 1;
    if (argc == 2 && (!strcmp(argv[1], "enabled") || !strcmp(argv[1], "plain"))) {
        int enabled = !strcmp(argv[1], "enabled");
        SetLastError(ERROR_SUCCESS);
        DWORD size = GetEnvironmentVariableA("DXVK_HUD", value, sizeof(value));
        DWORD error = GetLastError();
        if (enabled && (size >= sizeof(value) || strcmp(value, "fps,frametimes"))) {
            report = "GU_ENV_ENABLED_VALUE_MISMATCH\n";
            code = 2;
        } else if (!enabled && (size != 0 || error != ERROR_ENVVAR_NOT_FOUND)) {
            report = "GU_ENV_PLAIN_VALUE_PRESENT\n";
            code = 3;
        } else {
            SetLastError(ERROR_SUCCESS);
            size = GetEnvironmentVariableA("GU_DISABLED_FIXTURE", value, sizeof(value));
            if (size != 0 || GetLastError() != ERROR_ENVVAR_NOT_FOUND) {
                report = "GU_ENV_DISABLED_VALUE_PRESENT\n";
                code = 4;
            } else {
                report = enabled ? "GU_ENV_ECHO=fps,frametimes\nGU_WINDOWS_ENV_ENABLED_OK\n"
                                 : "GU_WINDOWS_ENV_PLAIN_OK\n";
                code = 0;
            }
        }
    }
    if (!write_report(report))
        return 5;
    fputs(report, stdout);
    fflush(stdout);
    return code;
}

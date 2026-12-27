// GUI-only Windows x64 launcher. The offline desktop ZIP is embedded as resource 101.
// The versioned directory may subsequently be upgraded by the app's own updater.
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <shlobj.h>

#define TITLE L"素材整理助手"
#define CAP 1024
static WCHAR base[CAP], home[CAP], stage[CAP], path[CAP], program[CAP], args[CAP];

static void fail(LPCWSTR msg) {
    MessageBoxW(NULL, msg, TITLE, MB_OK | MB_ICONERROR);
    ExitProcess(1);
}

static void join(WCHAR *out, LPCWSTR dir, LPCWSTR suffix) {
    if (lstrlenW(dir) + lstrlenW(suffix) >= CAP) fail(L"安装路径过长。请使用 ZIP 便携版。");
    lstrcpyW(out, dir);
    lstrcatW(out, suffix);
}

static BOOL directory(LPCWSTR name) {
    DWORD a = GetFileAttributesW(name);
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

static void check_file(LPCWSTR dir, LPCWSTR file) {
    join(path, dir, file);
    DWORD a = GetFileAttributesW(path);
    if (a == INVALID_FILE_ATTRIBUTES || (a & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT)))
        fail(L"本地程序文件不完整。请检查安全软件隔离记录，或使用 ZIP 便携版。");
}

static void run(LPCWSTR dir, LPCWSTR tail, BOOL wait) {
    STARTUPINFOW si = { .cb = sizeof(si) };
    PROCESS_INFORMATION pi;
    join(args, L"\"", program);
    lstrcatW(args, tail);
    if (!CreateProcessW(program, args, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL, dir, &si, &pi))
        fail(L"启动失败。请检查系统权限，或使用 ZIP 便携版。");
    CloseHandle(pi.hThread);
    if (wait) {
        DWORD status;
        if (WaitForSingleObject(pi.hProcess, INFINITE) != WAIT_OBJECT_0 ||
            !GetExitCodeProcess(pi.hProcess, &status) || status != 0)
            fail(L"解压失败。请检查磁盘空间，或使用 ZIP 便携版。");
    }
    CloseHandle(pi.hProcess);
}

static void install(void) {
    // Each invocation stages in its own newly created directory. Never merge two installations.
    if (!GetTempFileNameW(base, L"tmp", 0, stage) || !DeleteFileW(stage) ||
        !CreateDirectoryW(stage, NULL))
        fail(L"无法创建安装目录。请检查本地磁盘权限。");
    HRSRC res = FindResourceW(NULL, MAKEINTRESOURCEW(101), RT_RCDATA);
    DWORD size = res ? SizeofResource(NULL, res) : 0;
    const void *zip = res ? LockResource(LoadResource(NULL, res)) : NULL;
    if (!size || !zip) fail(L"应用资源不完整，请重新下载。");
    join(path, stage, L"\\app.zip");
    HANDLE file = CreateFileW(path, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    DWORD written = 0;
    if (file == INVALID_HANDLE_VALUE || !WriteFile(file, zip, size, &written, NULL) || written != size)
        fail(L"无法写入安装文件，请检查本地磁盘空间。");
    CloseHandle(file);
    UINT len = GetSystemDirectoryW(program, MAX_PATH);
    if (!len || len >= MAX_PATH) fail(L"无法定位 Windows 系统目录。");
    lstrcatW(program, L"\\tar.exe");
    if (GetFileAttributesW(program) == INVALID_FILE_ATTRIBUTES)
        fail(L"系统缺少 tar.exe，请使用 ZIP 便携版。");
    run(stage, L"\" -xf app.zip", TRUE);
    DeleteFileW(path);
    check_file(stage, L"\\runtime\\pythonw.exe");
    check_file(stage, L"\\main.py");
    check_file(stage, L"\\program-files.txt");
    if (!MoveFileW(stage, home) && !directory(home))
        fail(L"未能完成安装，请关闭其他实例后重试。");
}

void wWinMainCRTStartup(void) {
    if (SHGetFolderPathW(NULL, CSIDL_LOCAL_APPDATA | CSIDL_FLAG_CREATE, NULL, 0, base) != S_OK)
        fail(L"无法定位本机应用数据目录。");
    lstrcatW(base, L"\\MaterialsOrganize\\apps");
    if (!directory(base) && SHCreateDirectoryExW(NULL, base, NULL) != ERROR_SUCCESS && !directory(base))
        fail(L"无法创建程序目录，请检查本机用户权限。");
    join(home, base, L"\\" APP_VERSION);
    if (!directory(home)) install();
    check_file(home, L"\\main.py");
    check_file(home, L"\\runtime\\pythonw.exe");
    join(program, home, L"\\runtime\\pythonw.exe");
    SetEnvironmentVariableW(L"PYTHONUTF8", L"1");
    run(home, L"\" main.py", FALSE);
    ExitProcess(0);
}

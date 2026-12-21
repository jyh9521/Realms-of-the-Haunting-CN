#include "core.h"
#include <bcrypt.h>
#include <fdi.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <memory>
#include <algorithm>

#pragma comment(lib, "bcrypt.lib")
#pragma comment(lib, "cabinet.lib")

void Throw(const std::wstring& m) { throw Fail{m}; }

std::wstring U8ToW(const std::string& s) {
    if (s.empty()) return L"";
    int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), NULL, 0);
    std::wstring w(n, 0);
    MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(), &w[0], n);
    return w;
}

std::string WToU8(const std::wstring& w) {
    if (w.empty()) return "";
    int n = WideCharToMultiByte(CP_UTF8, 0, w.data(), (int)w.size(), NULL, 0, NULL, NULL);
    std::string s(n, 0);
    WideCharToMultiByte(CP_UTF8, 0, w.data(), (int)w.size(), &s[0], n, NULL, NULL);
    return s;
}

static std::wstring Num(int64_t v) { wchar_t b[32]; swprintf(b, 32, L"%lld", (long long)v); return b; }

std::wstring JoinPath(const std::wstring& a, const std::wstring& b) {
    if (a.empty()) return b;
    if (a.back() == L'\\' || a.back() == L'/') return a + b;
    return a + L"\\" + b;
}

bool PathExists(const std::wstring& p) { return GetFileAttributesW(p.c_str()) != INVALID_FILE_ATTRIBUTES; }
bool IsDir(const std::wstring& p) {
    DWORD a = GetFileAttributesW(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

static void ClearReadOnly(const std::wstring& p) {
    DWORD a = GetFileAttributesW(p.c_str());
    if (a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_READONLY)) SetFileAttributesW(p.c_str(), a & ~FILE_ATTRIBUTE_READONLY);
}

static void MakeDirs(const std::wstring& p) {
    if (p.empty() || IsDir(p)) return;
    size_t k = p.find_last_of(L"\\/");
    if (k != std::wstring::npos && k > 2) MakeDirs(p.substr(0, k));
    if (!CreateDirectoryW(p.c_str(), NULL) && GetLastError() != ERROR_ALREADY_EXISTS) Throw(L"无法创建目录 " + p);
}

static void DeleteOne(const std::wstring& p) {
    ClearReadOnly(p);
    if (!DeleteFileW(p.c_str()) && PathExists(p)) Throw(L"无法删除 " + p + L"，请先退出游戏");
}

void DeleteTree(const std::wstring& p) {
    DWORD a = GetFileAttributesW(p.c_str());
    if (a == INVALID_FILE_ATTRIBUTES) return;
    if (!(a & FILE_ATTRIBUTE_DIRECTORY) || (a & FILE_ATTRIBUTE_REPARSE_POINT)) {
        if (a & FILE_ATTRIBUTE_DIRECTORY) { RemoveDirectoryW(p.c_str()); return; }
        DeleteOne(p);
        return;
    }
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(JoinPath(p, L"*").c_str(), &fd);
    if (h != INVALID_HANDLE_VALUE) {
        do {
            std::wstring n = fd.cFileName;
            if (n == L"." || n == L"..") continue;
            DeleteTree(JoinPath(p, n));
        } while (FindNextFileW(h, &fd));
        FindClose(h);
    }
    ClearReadOnly(p);
    if (!RemoveDirectoryW(p.c_str()) && PathExists(p)) Throw(L"无法删除目录 " + p + L"，请先退出游戏");
}

static void CopyOne(const std::wstring& src, const std::wstring& dst) {
    ClearReadOnly(dst);
    if (!CopyFileW(src.c_str(), dst.c_str(), FALSE)) Throw(L"无法写入 " + dst + L"，请先退出游戏");
}

static void CopyTree(const std::wstring& src, const std::wstring& dst) {
    MakeDirs(dst);
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(JoinPath(src, L"*").c_str(), &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        std::wstring n = fd.cFileName;
        if (n == L"." || n == L"..") continue;
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) CopyTree(JoinPath(src, n), JoinPath(dst, n));
        else CopyOne(JoinPath(src, n), JoinPath(dst, n));
    } while (FindNextFileW(h, &fd));
    FindClose(h);
}

static void MoveReplace(const std::wstring& src, const std::wstring& dst) {
    ClearReadOnly(dst);
    if (!MoveFileExW(src.c_str(), dst.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH))
        Throw(L"无法写入 " + dst + L"，请先退出游戏");
}

static int64_t FileSize(const std::wstring& p) {
    WIN32_FILE_ATTRIBUTE_DATA d;
    if (!GetFileAttributesExW(p.c_str(), GetFileExInfoStandard, &d)) return -1;
    return ((int64_t)d.nFileSizeHigh << 32) | d.nFileSizeLow;
}

static HANDLE OpenRead(const std::wstring& p) {
    return CreateFileW(p.c_str(), GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_FLAG_SEQUENTIAL_SCAN, NULL);
}

static std::vector<uint8_t> ReadAll(const std::wstring& p) {
    HANDLE h = OpenRead(p);
    if (h == INVALID_HANDLE_VALUE) Throw(L"无法读取 " + p + L"，请先退出游戏");
    LARGE_INTEGER sz; GetFileSizeEx(h, &sz);
    std::vector<uint8_t> v((size_t)sz.QuadPart);
    size_t at = 0;
    while (at < v.size()) {
        DWORD n = 0, want = (DWORD)std::min<size_t>(v.size() - at, 1 << 24);
        if (!ReadFile(h, v.data() + at, want, &n, NULL) || n == 0) { CloseHandle(h); Throw(L"读取 " + p + L" 失败"); }
        at += n;
    }
    CloseHandle(h);
    return v;
}

static void WriteAll(const std::wstring& p, const void* data, size_t len) {
    ClearReadOnly(p);
    HANDLE h = CreateFileW(p.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h == INVALID_HANDLE_VALUE) Throw(L"无法写入 " + p + L"，请先退出游戏");
    const uint8_t* b = (const uint8_t*)data;
    size_t at = 0;
    while (at < len) {
        DWORD n = 0, want = (DWORD)std::min<size_t>(len - at, 1 << 24);
        if (!WriteFile(h, b + at, want, &n, NULL) || n == 0) { CloseHandle(h); Throw(L"写入 " + p + L" 失败，磁盘空间可能不足"); }
        at += n;
    }
    FlushFileBuffers(h);
    CloseHandle(h);
}

// ---- SHA-256 ----
struct Hasher {
    BCRYPT_ALG_HANDLE alg = NULL;
    BCRYPT_HASH_HANDLE h = NULL;
    std::vector<uint8_t> obj;
    Hasher() {
        if (BCryptOpenAlgorithmProvider(&alg, BCRYPT_SHA256_ALGORITHM, NULL, 0) != 0) Throw(L"系统不支持 SHA-256");
        DWORD len = 0, got = 0;
        BCryptGetProperty(alg, BCRYPT_OBJECT_LENGTH, (PUCHAR)&len, sizeof(len), &got, 0);
        obj.resize(len);
        if (BCryptCreateHash(alg, &h, obj.data(), len, NULL, 0, 0) != 0) Throw(L"系统不支持 SHA-256");
    }
    ~Hasher() { if (h) BCryptDestroyHash(h); if (alg) BCryptCloseAlgorithmProvider(alg, 0); }
    void Add(const void* p, size_t n) { if (n) BCryptHashData(h, (PUCHAR)p, (ULONG)n, 0); }
    std::string Hex() {
        uint8_t d[32];
        BCryptFinishHash(h, d, 32, 0);
        static const char* x = "0123456789abcdef";
        std::string s;
        for (int i = 0; i < 32; i++) { s += x[d[i] >> 4]; s += x[d[i] & 15]; }
        return s;
    }
};

static std::string ShaBytes(const std::vector<uint8_t>& b) { Hasher h; h.Add(b.data(), b.size()); return h.Hex(); }

// 文件不存在时返回空串，与 install.ps1 的 Get-Sha 相同
std::string ShaFile(const std::wstring& p) {
    if (!PathExists(p)) return "";
    HANDLE f = OpenRead(p);
    if (f == INVALID_HANDLE_VALUE) Throw(L"无法读取 " + p + L"，请先退出游戏");
    Hasher h;
    std::vector<uint8_t> buf(1 << 20);
    for (;;) {
        DWORD n = 0;
        if (!ReadFile(f, buf.data(), (DWORD)buf.size(), &n, NULL)) { CloseHandle(f); Throw(L"读取 " + p + L" 失败"); }
        if (n == 0) break;
        h.Add(buf.data(), n);
    }
    CloseHandle(f);
    return h.Hex();
}

// ---- 清单 ----
static std::vector<std::string> Split(const std::string& s, char c) {
    std::vector<std::string> r;
    size_t a = 0;
    for (;;) {
        size_t b = s.find(c, a);
        if (b == std::string::npos) { r.push_back(s.substr(a)); break; }
        r.push_back(s.substr(a, b - a));
        a = b + 1;
    }
    return r;
}

static std::vector<int64_t> Nums(const std::string& s) {
    std::vector<int64_t> r;
    const char* p = s.c_str();
    while (*p) {
        while (*p && !(*p == '-' || (*p >= '0' && *p <= '9'))) p++;
        if (!*p) break;
        char* e;
        r.push_back(_strtoi64(p, &e, 10));
        if (e == p) break;
        p = e;
    }
    return r;
}

bool Manifest::Parse(const std::string& text) {
    std::string body = text, guide8, notice8;
    size_t g = body.find("\n[guide]\n"), n = body.find("\n[notice]\n");
    if (g != std::string::npos && n != std::string::npos && n > g) {
        guide8 = body.substr(g + 9, n - g - 9);
        notice8 = body.substr(n + 10);
        body = body.substr(0, g);
    }
    guide = U8ToW(guide8);
    notice = U8ToW(notice8);
    for (auto& line0 : Split(body, '\n')) {
        std::string line = line0;
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.empty()) continue;
        auto f = Split(line, '\t');
        const std::string& k = f[0];
        if (k == "label" && f.size() >= 2) label = U8ToW(f[1]);
        else if (k == "pages" && f.size() >= 4) { pagesSize = _strtoi64(f[1].c_str(), NULL, 10); pagesSha = f[2]; pagesPatchedSha = f[3]; }
        else if (k == "add" && f.size() >= 2) addSha = f[1];
        else if (k == "file" && f.size() >= 4) files.push_back({U8ToW(f[1]), f[2], f[3]});
        else if (k == "film" && f.size() >= 7) {
            Film m; m.name = U8ToW(f[1]); m.size = _strtoi64(f[2].c_str(), NULL, 10);
            m.sha = f[3]; m.newSha = f[4]; m.patchSha = f[5]; m.ops = Nums(f[6]);
            films.push_back(m);
        } else if (k == "das" && f.size() >= 6) {
            Das d; d.name = U8ToW(f[1]); d.sha = f[2]; d.newSha = f[3]; d.patchSha = f[4]; d.ranges = Nums(f[5]);
            das.push_back(d);
        } else if (k == "dbfile" && f.size() >= 2) dbOrigFiles.push_back(U8ToW(f[1]));
        else if (k == "dbsha" && f.size() >= 3) dbOrig[U8ToW(f[1])] = f[2];
        else if (k == "staging") hasStaging = true;
    }
    return !label.empty() && pagesSize > 0 && files.size() == 3 && !addSha.empty();
}

// ---- 安装包 ----
static const char kMagic[8] = {'R', 'O', 'T', 'H', 'C', 'N', '0', '1'};

bool Package::Load(std::wstring* err) {
    wchar_t buf[MAX_PATH * 4];
    GetModuleFileNameW(NULL, buf, MAX_PATH * 4);
    exe = buf;
    HANDLE h = OpenRead(exe);
    if (h == INVALID_HANDLE_VALUE) { *err = L"无法读取安装程序本身"; return false; }
    LARGE_INTEGER sz; GetFileSizeEx(h, &sz);
    uint8_t foot[48];
    DWORD n = 0;
    bool ok = false;
    if (sz.QuadPart > 48) {
        LARGE_INTEGER at; at.QuadPart = sz.QuadPart - 48;
        SetFilePointerEx(h, at, NULL, FILE_BEGIN);
        if (ReadFile(h, foot, 48, &n, NULL) && n == 48 && memcmp(foot + 40, kMagic, 8) == 0) {
            uint64_t v[5];
            memcpy(v, foot, 40);
            cabOff = v[0]; cabLen = v[1]; total = v[4];
            std::string text((size_t)v[3], 0);
            at.QuadPart = (LONGLONG)v[2];
            SetFilePointerEx(h, at, NULL, FILE_BEGIN);
            if (ReadFile(h, &text[0], (DWORD)text.size(), &n, NULL) && n == text.size()) ok = man.Parse(text);
        }
    }
    CloseHandle(h);
    if (!ok) *err = L"安装程序不完整，补丁数据缺失或已损坏，请重新下载";
    return ok;
}

namespace {
struct FdiFile { HANDLE h; bool cab; };
struct FdiCtx {
    const Package* pkg;
    std::wstring dir;
    const std::function<void(uint64_t)>* progress;
    uint64_t written;
    std::wstring error;
};
FdiCtx* g_fdi;

FNALLOC(FdiAlloc) { return malloc(cb); }
FNFREE(FdiFree) { free(pv); }
FNOPEN(FdiOpen) {
    (void)pszFile; (void)oflag; (void)pmode;
    HANDLE h = OpenRead(g_fdi->pkg->exe);
    if (h == INVALID_HANDLE_VALUE) return -1;
    LARGE_INTEGER at; at.QuadPart = (LONGLONG)g_fdi->pkg->cabOff;
    SetFilePointerEx(h, at, NULL, FILE_BEGIN);
    return (INT_PTR) new FdiFile{h, true};
}
FNREAD(FdiRead) {
    FdiFile* f = (FdiFile*)hf;
    DWORD n = 0;
    if (!ReadFile(f->h, pv, cb, &n, NULL)) return (UINT)-1;
    return n;
}
FNWRITE(FdiWrite) {
    FdiFile* f = (FdiFile*)hf;
    DWORD n = 0;
    if (!WriteFile(f->h, pv, cb, &n, NULL) || n != cb) {
        g_fdi->error = L"解压补丁数据失败，临时目录所在磁盘空间可能不足";
        return (UINT)-1;
    }
    if (!f->cab) {
        g_fdi->written += n;
        if (g_fdi->progress && *g_fdi->progress) (*g_fdi->progress)(g_fdi->written);
    }
    return n;
}
FNCLOSE(FdiClose) {
    FdiFile* f = (FdiFile*)hf;
    CloseHandle(f->h);
    delete f;
    return 0;
}
FNSEEK(FdiSeek) {
    FdiFile* f = (FdiFile*)hf;
    LARGE_INTEGER d, r;
    int64_t base = f->cab ? (int64_t)g_fdi->pkg->cabOff : 0;
    DWORD how = FILE_BEGIN;
    if (seektype == SEEK_SET) d.QuadPart = base + dist;
    else if (seektype == SEEK_CUR) { d.QuadPart = dist; how = FILE_CURRENT; }
    else { d.QuadPart = (f->cab ? (int64_t)(g_fdi->pkg->cabOff + g_fdi->pkg->cabLen) : 0) + dist; how = f->cab ? FILE_BEGIN : FILE_END; }
    if (!SetFilePointerEx(f->h, d, &r, how)) return -1;
    return (long)(r.QuadPart - base);
}
FNFDINOTIFY(FdiNotify) {
    if (fdint == fdintCOPY_FILE) {
        std::string raw = pfdin->psz1;
        std::wstring name;
        if (pfdin->attribs & _A_NAME_IS_UTF) name = U8ToW(raw);
        else {
            int n = MultiByteToWideChar(CP_ACP, 0, raw.c_str(), -1, NULL, 0);
            name.resize(n);
            MultiByteToWideChar(CP_ACP, 0, raw.c_str(), -1, &name[0], n);
            if (!name.empty() && name.back() == 0) name.pop_back();
        }
        if (name.find(L"..") != std::wstring::npos || name.find(L':') != std::wstring::npos || name.empty() || name[0] == L'\\') {
            g_fdi->error = L"补丁数据里有非法路径";
            return -1;
        }
        std::wstring path = JoinPath(g_fdi->dir, name);
        try { MakeDirs(path.substr(0, path.find_last_of(L'\\'))); } catch (Fail& e) { g_fdi->error = e.msg; return -1; }
        HANDLE h = CreateFileW(path.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
        if (h == INVALID_HANDLE_VALUE) { g_fdi->error = L"无法写入临时文件 " + path; return -1; }
        return (INT_PTR) new FdiFile{h, false};
    }
    if (fdint == fdintCLOSE_FILE_INFO) { FdiClose(pfdin->hf); return TRUE; }
    return 0;
}
}  // namespace

void Package::Extract(const std::wstring& dir, const std::function<void(uint64_t)>& progress) {
    FdiCtx ctx{this, dir, &progress, 0, L""};
    g_fdi = &ctx;
    ERF erf = {};
    HFDI hfdi = FDICreate(FdiAlloc, FdiFree, FdiOpen, FdiRead, FdiWrite, FdiClose, FdiSeek, cpu80386, &erf);
    if (!hfdi) Throw(L"无法初始化解压组件（cabinet.dll）");
    char name[] = "payload.cab", path[] = "";
    BOOL ok = FDICopy(hfdi, name, path, 0, FdiNotify, NULL, NULL);
    FDIDestroy(hfdi);
    g_fdi = nullptr;
    if (!ok) Throw(ctx.error.empty() ? L"解压补丁数据失败（错误 " + Num(erf.erfOper) + L"），安装程序可能已损坏" : ctx.error);
    if (ctx.written != total) Throw(L"解压出的补丁数据大小不对，安装程序可能已损坏");
}

// ---- 游戏目录 ----
// 换成磁盘上实际的大小写（Steam 注册表里的路径是全小写）
static std::wstring RealCase(const std::wstring& p) {
    HANDLE h = CreateFileW(p.c_str(), 0, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (h == INVALID_HANDLE_VALUE) return p;
    wchar_t buf[MAX_PATH * 4];
    DWORD n = GetFinalPathNameByHandleW(h, buf, MAX_PATH * 4, FILE_NAME_NORMALIZED | VOLUME_NAME_DOS);
    CloseHandle(h);
    if (n == 0 || n >= MAX_PATH * 4) return p;
    std::wstring r(buf, n);
    if (r.compare(0, 8, L"\\\\?\\UNC\\") == 0) r = L"\\\\" + r.substr(8);
    else if (r.compare(0, 4, L"\\\\?\\") == 0) r = r.substr(4);
    return _wcsicmp(r.c_str(), p.c_str()) == 0 ? r : p;
}

std::wstring NormalizeGameDir(const std::wstring& dir0) {
    std::wstring d = RealCase(dir0);
    while (d.size() > 3 && (d.back() == L'\\' || d.back() == L'/')) d.pop_back();
    if (PathExists(JoinPath(d, L"ROTH\\ROTH.EXE"))) return d;
    // 选到了 ROTH 子目录
    size_t k = d.find_last_of(L"\\/");
    if (k != std::wstring::npos && _wcsicmp(d.c_str() + k + 1, L"ROTH") == 0 && PathExists(JoinPath(d, L"ROTH.EXE"))) return d.substr(0, k);
    return d;
}

static std::wstring RegString(HKEY root, const wchar_t* key, const wchar_t* val, REGSAM extra) {
    HKEY h;
    if (RegOpenKeyExW(root, key, 0, KEY_READ | extra, &h) != ERROR_SUCCESS) return L"";
    wchar_t buf[1024]; DWORD sz = sizeof(buf), type = 0;
    std::wstring r;
    if (RegQueryValueExW(h, val, NULL, &type, (LPBYTE)buf, &sz) == ERROR_SUCCESS && (type == REG_SZ || type == REG_EXPAND_SZ)) {
        buf[std::min<DWORD>(sz / 2, 1023)] = 0;
        r = buf;
    }
    RegCloseKey(h);
    for (auto& c : r) if (c == L'/') c = L'\\';
    return r;
}

std::vector<std::wstring> FindGameDirs() {
    std::vector<std::wstring> libs, found;
    auto addLib = [&](const std::wstring& p) {
        if (p.empty()) return;
        for (auto& l : libs) if (_wcsicmp(l.c_str(), p.c_str()) == 0) return;
        libs.push_back(p);
    };
    addLib(RegString(HKEY_CURRENT_USER, L"Software\\Valve\\Steam", L"SteamPath", 0));
    addLib(RegString(HKEY_LOCAL_MACHINE, L"SOFTWARE\\Valve\\Steam", L"InstallPath", KEY_WOW64_32KEY));
    addLib(RegString(HKEY_LOCAL_MACHINE, L"SOFTWARE\\Valve\\Steam", L"InstallPath", KEY_WOW64_64KEY));
    // Steam 库目录记在 libraryfolders.vdf 的 "path" 里，反斜杠写成两个
    size_t base = libs.size();
    for (size_t i = 0; i < base; i++) {
        for (auto vdf : {L"steamapps\\libraryfolders.vdf", L"config\\libraryfolders.vdf"}) {
            std::vector<uint8_t> raw;
            try { if (PathExists(JoinPath(libs[i], vdf))) raw = ReadAll(JoinPath(libs[i], vdf)); } catch (Fail&) {}
            std::string s(raw.begin(), raw.end());
            size_t at = 0;
            while ((at = s.find("\"path\"", at)) != std::string::npos) {
                at += 6;
                size_t a = s.find('"', at);
                if (a == std::string::npos) break;
                size_t b = a + 1;
                std::string v;
                while (b < s.size() && s[b] != '"') {
                    if (s[b] == '\\' && b + 1 < s.size()) b++;
                    v += s[b++];
                }
                at = b + 1;
                addLib(U8ToW(v));
            }
        }
    }
    addLib(L"C:\\Program Files (x86)\\Steam");
    for (auto& l : libs) {
        std::wstring g = JoinPath(l, L"steamapps\\common\\Realms of the Haunting");
        if (PathExists(JoinPath(g, L"ROTH\\ROTH.EXE"))) {
            bool dup = false;
            for (auto& f : found) if (_wcsicmp(f.c_str(), g.c_str()) == 0) dup = true;
            if (!dup) found.push_back(RealCase(g));
        }
    }
    return found;
}

// ---- 安装上下文 ----
namespace {
struct Ctx {
    const Manifest& m;
    std::wstring game, roth, backup, pagesFile, gdvDir, gdvBackup, gdvTmp, dbDir, dbBackup, dbConf, dasDir, dasBackup, docs, payload;
    const Progress& progress;
    std::vector<std::wstring> notes;
    Ctx(const Manifest& man, const std::wstring& g, const Progress& p) : m(man), game(g), progress(p) {
        roth = JoinPath(g, L"ROTH");
        backup = JoinPath(roth, L"zh-CN-backup");
        pagesFile = JoinPath(g, L"DATA\\DBASE300.DAT");
        gdvDir = JoinPath(g, L"DATA\\GDV");
        gdvBackup = JoinPath(g, L"zh-CN-backup-gdv");
        gdvTmp = JoinPath(gdvDir, L"zh-CN.tmp");
        dbDir = JoinPath(g, L"DOSBOX");
        dbBackup = JoinPath(g, L"zh-CN-backup-dosbox");
        dbConf = JoinPath(g, L"dosboxROTH.conf");
        dasDir = JoinPath(roth, L"M");
        dasBackup = JoinPath(g, L"zh-CN-backup-das");
        docs = JoinPath(g, L"zh-CN-docs");
    }
    void Step(int pct, const std::wstring& s) { if (progress) progress(pct, s); }
};

// ---- 文档页（DATA\DBASE300.DAT） ----
void AssertPagesOriginal(Ctx& c) {
    if (!PathExists(c.pagesFile)) Throw(L"找不到 " + c.pagesFile + L"，未做任何修改");
    HANDLE f = OpenRead(c.pagesFile);
    if (f == INVALID_HANDLE_VALUE) Throw(L"无法读取 " + c.pagesFile + L"，请先退出游戏，未做任何修改");
    LARGE_INTEGER sz; GetFileSizeEx(f, &sz);
    if (sz.QuadPart < c.m.pagesSize) { CloseHandle(f); Throw(c.pagesFile + L" 长度不对，不是受支持的原版文件，未做任何修改"); }
    Hasher h;
    std::vector<uint8_t> buf(1 << 20);
    int64_t left = c.m.pagesSize;
    while (left > 0) {
        DWORD n = 0;
        if (!ReadFile(f, buf.data(), (DWORD)std::min<int64_t>(left, buf.size()), &n, NULL) || n == 0) { CloseHandle(f); Throw(L"读取 " + c.pagesFile + L" 失败，未做任何修改"); }
        h.Add(buf.data(), n);
        left -= n;
    }
    CloseHandle(f);
    if (h.Hex() != c.m.pagesSha) Throw(c.pagesFile + L" 的原版部分校验失败，未做任何修改");
}

// 截回原版长度，再接上 tail（为空则只截断）
void SetPagesTail(Ctx& c, const std::vector<uint8_t>* tail) {
    ClearReadOnly(c.pagesFile);
    HANDLE f = CreateFileW(c.pagesFile.c_str(), GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (f == INVALID_HANDLE_VALUE) Throw(L"无法写入 " + c.pagesFile + L"，请先退出游戏");
    LARGE_INTEGER at; at.QuadPart = c.m.pagesSize;
    bool ok = SetFilePointerEx(f, at, NULL, FILE_BEGIN) && SetEndOfFile(f);
    if (ok && tail) {
        size_t p = 0;
        while (ok && p < tail->size()) {
            DWORD n = 0;
            ok = WriteFile(f, tail->data() + p, (DWORD)std::min<size_t>(tail->size() - p, 1 << 24), &n, NULL) && n > 0;
            p += n;
        }
    }
    FlushFileBuffers(f);
    CloseHandle(f);
    if (!ok) Throw(L"写入 " + c.pagesFile + L" 失败，磁盘空间可能不足");
}

// ---- 过场视频（DATA\GDV） ----
struct Part { std::wstring file; int64_t pos, len; };

std::string JoinFilm(const std::vector<Part>& parts, const std::wstring& out) {
    Hasher sha;
    std::map<std::wstring, HANDLE> open;
    HANDLE o = INVALID_HANDLE_VALUE;
    auto cleanup = [&]() {
        for (auto& kv : open) CloseHandle(kv.second);
        if (o != INVALID_HANDLE_VALUE) CloseHandle(o);
    };
    try {
        if (!out.empty()) {
            o = CreateFileW(out.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
            if (o == INVALID_HANDLE_VALUE) Throw(L"无法写入 " + out + L"，请先退出游戏");
        }
        std::vector<uint8_t> buf(1 << 20);
        for (auto& part : parts) {
            if (!open.count(part.file)) {
                HANDLE h = OpenRead(part.file);
                if (h == INVALID_HANDLE_VALUE) Throw(L"无法读取 " + part.file + L"，请先退出游戏");
                open[part.file] = h;
            }
            HANDLE s = open[part.file];
            LARGE_INTEGER at; at.QuadPart = part.pos;
            SetFilePointerEx(s, at, NULL, FILE_BEGIN);
            int64_t left = part.len;
            if (left < 0) { LARGE_INTEGER sz; GetFileSizeEx(s, &sz); left = sz.QuadPart - part.pos; }
            while (left > 0) {
                DWORD n = 0;
                if (!ReadFile(s, buf.data(), (DWORD)std::min<int64_t>(left, buf.size()), &n, NULL) || n == 0) Throw(L"读取 " + part.file + L" 失败");
                sha.Add(buf.data(), n);
                if (o != INVALID_HANDLE_VALUE) {
                    DWORD w = 0;
                    if (!WriteFile(o, buf.data(), n, &w, NULL) || w != n) Throw(L"写入 " + out + L" 失败，磁盘空间可能不足");
                }
                left -= n;
            }
        }
        if (o != INVALID_HANDLE_VALUE) FlushFileBuffers(o);
    } catch (...) { cleanup(); throw; }
    cleanup();
    return sha.Hex();
}

// ops 每三个数一组：原版里的位置、原版长度、汉化后长度。back 表示从汉化版换回原版
std::vector<Part> FilmParts(const std::wstring& base, const std::vector<int64_t>& ops, const std::wstring& data, bool back) {
    std::vector<Part> r;
    int64_t at = 0, from = 0, shift = 0;
    for (size_t i = 0; i + 2 < ops.size(); i += 3) {
        int64_t oldLen = ops[i + 1], newLen = ops[i + 2], pos, out, in;
        if (back) { pos = ops[i] + shift; out = newLen; in = oldLen; shift += newLen - oldLen; }
        else { pos = ops[i]; out = oldLen; in = newLen; }
        if (pos > at) r.push_back({base, at, pos - at});
        if (in > 0) r.push_back({data, from, in});
        from += in;
        at = pos + out;
    }
    r.push_back({base, at, -1});
    return r;
}

struct FilmPlan { const Film* film; std::wstring path, bak; std::string sha; std::vector<int64_t> ops; };

std::vector<FilmPlan> GetFilmPlan(Ctx& c) {
    std::vector<FilmPlan> plans;
    for (auto& m : c.m.films) {
        FilmPlan p{&m, JoinPath(c.gdvDir, m.name), JoinPath(c.gdvBackup, m.name), "", {}};
        if (!PathExists(p.path)) Throw(L"找不到 " + p.path + L"，未做任何修改");
        p.sha = ShaFile(p.path);
        if (p.sha != m.sha) {
            if (!PathExists(p.bak)) Throw(p.path + L" 不是受支持的原版文件，未做任何修改");
            if (PathExists(p.bak + L".map")) {
                auto raw = ReadAll(p.bak + L".map");
                p.ops = Nums(std::string(raw.begin(), raw.end()));
            } else {
                int64_t len = FileSize(p.bak);
                p.ops = {0, len, FileSize(p.path) - m.size + len};
            }
            std::string sha;
            bool neg = false;
            for (auto v : p.ops) if (v < 0) neg = true;
            if (!neg) { try { sha = JoinFilm(FilmParts(p.path, p.ops, p.bak, true), L""); } catch (Fail&) { sha = ""; } }
            if (sha != m.sha) Throw(p.path + L" 已被改动，用备份也无法还原，未做任何修改。可在 Steam 里验证游戏文件完整性后重试");
        }
        plans.push_back(p);
    }
    return plans;
}

void SetFilm(Ctx& c, FilmPlan& p, const std::vector<Part>& parts, const std::string& want) {
    try {
        if (JoinFilm(parts, c.gdvTmp) != want) Throw(L"生成的视频校验失败：" + p.path);
        MoveReplace(c.gdvTmp, p.path);
    } catch (...) {
        if (PathExists(c.gdvTmp)) DeleteFileW(c.gdvTmp.c_str());
        throw;
    }
}

void RestoreFilm(Ctx& c, FilmPlan& p) {
    if (p.sha == p.film->sha) return;
    SetFilm(c, p, FilmParts(p.path, p.ops, p.bak, true), p.film->sha);
}

void InstallFilm(Ctx& c, FilmPlan& p) {
    const Film& m = *p.film;
    if (p.sha == m.newSha) return;
    std::wstring nw = JoinPath(c.payload, L"gdv\\" + m.name);
    if (p.sha != m.sha) RestoreFilm(c, p);  // 另一个测试版的视频：先还原成原版
    MakeDirs(c.gdvBackup);
    std::wstring t = p.bak + L".tmp", map = p.bak + L".map";
    for (auto& f : {p.bak, map}) if (PathExists(f)) DeleteOne(f);
    std::vector<Part> cut, same;
    std::vector<int64_t> sameOps;
    for (size_t i = 0; i + 2 < m.ops.size(); i += 3) {
        cut.push_back({p.path, m.ops[i], m.ops[i + 1]});
        sameOps.insert(sameOps.end(), {m.ops[i], m.ops[i + 1], m.ops[i + 1]});
    }
    JoinFilm(cut, t);
    // 把备份拼回原处，结果必须还是原版
    if (JoinFilm(FilmParts(p.path, sameOps, t, false), L"") != m.sha) Throw(L"备份校验失败：" + p.path);
    std::string ops;
    for (size_t i = 0; i < m.ops.size(); i++) { if (i) ops += ' '; ops += std::to_string(m.ops[i]); }
    WriteAll(map, ops.data(), ops.size());
    MoveReplace(t, p.bak);
    SetFilm(c, p, FilmParts(p.path, m.ops, nw, false), m.newSha);
}

// ---- DOSBox Staging ----
std::wstring DosBoxPath(Ctx& c, const std::wstring& f) { return f == L"DOSBox.exe" ? JoinPath(c.dbDir, f) : c.dbConf; }
const wchar_t* kDbKeys[] = {L"DOSBox.exe", L"dosboxROTH.conf"};

std::string DbOrig(Ctx& c, const std::wstring& f) {
    auto it = c.m.dbOrig.find(f);
    return it == c.m.dbOrig.end() ? std::string("-") : it->second;
}

void AssertDosBox(Ctx& c) {
    if (!PathExists(c.dbBackup)) return;
    for (auto f : kDbKeys) {
        if (ShaFile(JoinPath(c.dbBackup, f)) != DbOrig(c, f) && ShaFile(DosBoxPath(c, f)) != DbOrig(c, f))
            Throw(L"DOSBox 备份缺失或校验失败：" + JoinPath(c.dbBackup, f) + L"，未做任何修改");
    }
}

// 先改名再删，删到一半断开时不会留下残缺的备份
void RemoveBackup(const std::wstring& dir) {
    std::wstring old = dir + L".old";
    DeleteTree(old);
    if (!PathExists(dir)) return;
    if (!MoveFileExW(dir.c_str(), old.c_str(), MOVEFILE_REPLACE_EXISTING)) Throw(L"无法移动 " + dir);
    DeleteTree(old);
}

bool RestoreDosBox(Ctx& c) {
    if (!PathExists(c.dbBackup)) { RemoveBackup(c.dbBackup); return false; }
    AssertDosBox(c);
    // 删除 DOSBOX 目录里原版以外的所有文件（DOSBox Staging 及其运行时生成的文件）
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(JoinPath(c.dbDir, L"*").c_str(), &fd);
    std::vector<std::wstring> extra;
    if (h != INVALID_HANDLE_VALUE) {
        do {
            std::wstring n = fd.cFileName;
            if (n == L"." || n == L"..") continue;
            bool keep = false;
            for (auto& o : c.m.dbOrigFiles) if (_wcsicmp(o.c_str(), n.c_str()) == 0) keep = true;
            if (!keep) extra.push_back(JoinPath(c.dbDir, n));
        } while (FindNextFileW(h, &fd));
        FindClose(h);
    }
    for (auto& e : extra) DeleteTree(e);
    for (auto f : kDbKeys) {
        std::wstring t = DosBoxPath(c, f);
        if (ShaFile(t) != DbOrig(c, f)) CopyOne(JoinPath(c.dbBackup, f), t);
        if (ShaFile(t) != DbOrig(c, f)) Throw(std::wstring(L"DOSBox 还原后校验失败：") + f);
    }
    RemoveBackup(c.dbBackup);
    return true;
}

void InstallDosBox(Ctx& c) {
    std::wstring src = JoinPath(c.payload, L"dosbox-staging");
    if (!IsDir(src)) return;
    // 逐个文件补齐备份，上次在备份途中断开也能接着做
    std::vector<std::wstring> need;
    for (auto f : kDbKeys) {
        if (ShaFile(JoinPath(c.dbBackup, f)) == DbOrig(c, f)) continue;
        if (ShaFile(DosBoxPath(c, f)) != DbOrig(c, f)) {
            c.notes.push_back(DosBoxPath(c, f) + L" 不是 Steam 原版，没有换用 DOSBox Staging，汉化本身已安装。");
            return;
        }
        need.push_back(f);
    }
    MakeDirs(c.dbBackup);
    for (auto& f : need) {
        CopyOne(DosBoxPath(c, f), JoinPath(c.dbBackup, f));
        if (ShaFile(JoinPath(c.dbBackup, f)) != DbOrig(c, f)) Throw(L"DOSBox 备份校验失败：" + f);
    }
    // Steam 启动的是 DOSBOX\dosbox.exe，Staging 的主程序同名，直接覆盖
    CopyTree(src, c.dbDir);
    CopyOne(JoinPath(c.payload, L"dosbox\\dosbox-staging.conf"), JoinPath(c.dbDir, L"dosbox-staging.conf"));
    CopyOne(JoinPath(c.payload, L"dosbox\\dosboxROTH.conf"), c.dbConf);
}

// ---- 关卡贴图（ROTH\M\*.DAS） ----
void CopyRanges(std::vector<uint8_t>& data, std::vector<uint8_t>& src, const std::vector<int64_t>& ranges, bool save) {
    size_t p = 0;
    for (size_t i = 0; i + 1 < ranges.size(); i += 2) {
        size_t at = (size_t)ranges[i], n = (size_t)ranges[i + 1];
        if (at + n > data.size() || p + n > src.size()) Throw(L"贴图补丁范围越界");
        if (save) memcpy(src.data() + p, data.data() + at, n);
        else memcpy(data.data() + at, src.data() + p, n);
        p += n;
    }
}

struct DasRec { std::string sha; std::vector<int64_t> ranges; };

// 读 install.ps1 写的 {"sha256":"…","ranges":[…]}
bool ReadDasRec(const std::wstring& path, DasRec& r) {
    std::vector<uint8_t> raw;
    try { raw = ReadAll(path); } catch (Fail&) { return false; }
    std::string s(raw.begin(), raw.end());
    size_t k = s.find("\"sha256\"");
    if (k == std::string::npos) return false;
    size_t a = s.find('"', s.find(':', k) + 1), b = s.find('"', a + 1);
    if (a == std::string::npos || b == std::string::npos) return false;
    r.sha = s.substr(a + 1, b - a - 1);
    k = s.find("\"ranges\"");
    if (k == std::string::npos) return false;
    a = s.find('[', k); b = s.find(']', a);
    if (a == std::string::npos || b == std::string::npos) return false;
    r.ranges = Nums(s.substr(a + 1, b - a - 1));
    return true;
}

std::vector<uint8_t> ReadDasOriginal(Ctx& c, const std::wstring& name, const std::string& sha) {
    std::wstring cur = JoinPath(c.dasDir, name);
    if (!PathExists(cur)) Throw(L"找不到 " + cur + L"，未做任何修改");
    std::vector<uint8_t> data = ReadAll(cur);
    if (ShaBytes(data) == sha) return data;
    std::wstring rec = JoinPath(c.dasBackup, name + L".json"), bak = JoinPath(c.dasBackup, name + L".bin");
    DasRec r;
    if (PathExists(bak) && ReadDasRec(rec, r)) {
        std::vector<uint8_t> b = ReadAll(bak);
        try {
            CopyRanges(data, b, r.ranges, false);
            if (ShaBytes(data) == sha) return data;
        } catch (Fail&) {}
    }
    Throw(cur + L" 不是受支持的原版文件，也无法用备份还原，未做任何修改");
}

void WriteDas(Ctx& c, const std::wstring& name, const std::vector<uint8_t>& data, const std::string& sha) {
    std::wstring dst = JoinPath(c.dasDir, name), tmp = dst + L".zh-CN.tmp";
    try {
        WriteAll(tmp, data.data(), data.size());
        if (ShaFile(tmp) != sha) Throw(L"写入校验失败：" + name + L"（可重新运行安装或卸载）");
        MoveReplace(tmp, dst);
    } catch (...) {
        if (PathExists(tmp)) DeleteFileW(tmp.c_str());
        throw;
    }
}

void InstallDas(Ctx& c, const Das& m) {
    std::vector<uint8_t> data = ReadDasOriginal(c, m.name, m.sha);
    std::vector<uint8_t> patch = ReadAll(JoinPath(c.payload, L"das\\" + m.name + L".bin"));
    std::vector<uint8_t> old(patch.size());
    CopyRanges(data, old, m.ranges, true);
    std::vector<uint8_t> nw = data;
    CopyRanges(nw, patch, m.ranges, false);
    if (ShaBytes(nw) != m.newSha) Throw(L"贴图补丁与 " + m.name + L" 不匹配");
    // 装着别的版本时先写回原版，再换备份，中途断开也总有一份能用
    if (ShaFile(JoinPath(c.dasDir, m.name)) != m.sha) WriteDas(c, m.name, data, m.sha);
    MakeDirs(c.dasBackup);
    WriteAll(JoinPath(c.dasBackup, m.name + L".bin"), old.data(), old.size());
    std::string j = "{\"sha256\":\"" + m.sha + "\",\"ranges\":[";
    for (size_t i = 0; i < m.ranges.size(); i++) { if (i) j += ','; j += std::to_string(m.ranges[i]); }
    j += "]}";
    WriteAll(JoinPath(c.dasBackup, m.name + L".json"), j.data(), j.size());
    WriteDas(c, m.name, nw, m.newSha);
}

struct DasName { std::wstring name; std::string sha; };

// 备份里有、但这一版不再修改的贴图也要还原，所以按备份目录列出
std::vector<DasName> GetDasNames(Ctx& c) {
    std::vector<DasName> r;
    for (auto& d : c.m.das) r.push_back({d.name, d.sha});
    WIN32_FIND_DATAW fd;
    HANDLE h = FindFirstFileW(JoinPath(c.dasBackup, L"*.json").c_str(), &fd);
    if (h != INVALID_HANDLE_VALUE) {
        do {
            std::wstring n = fd.cFileName;
            n = n.substr(0, n.size() - 5);
            bool have = false;
            for (auto& x : r) if (_wcsicmp(x.name.c_str(), n.c_str()) == 0) have = true;
            DasRec rec;
            if (!have && ReadDasRec(JoinPath(c.dasBackup, fd.cFileName), rec)) r.push_back({n, rec.sha});
        } while (FindNextFileW(h, &fd));
        FindClose(h);
    }
    return r;
}

void CheckGame(Ctx& c) {
    if (!PathExists(JoinPath(c.roth, L"ROTH.EXE"))) Throw(L"找不到 " + c.roth + L"\\ROTH.EXE，请选择游戏安装目录");
}

const FileEnt* FindFile(const Manifest& m, const wchar_t* n) {
    for (auto& f : m.files) if (f.name == n) return &f;
    return nullptr;
}
}  // namespace

// ---- 检测当前状态（只读） ----
Detect DetectGame(const std::wstring& game, const Manifest& m) {
    Detect d;
    std::wstring roth = JoinPath(game, L"ROTH");
    std::wstring exe = JoinPath(roth, L"ROTH.EXE");
    if (game.empty() || !PathExists(exe)) return d;
    d.staging = PathExists(JoinPath(game, L"DOSBOX\\dosbox-staging.conf")) && PathExists(JoinPath(game, L"zh-CN-backup-dosbox"));
    d.backups = PathExists(JoinPath(roth, L"zh-CN-backup")) || PathExists(JoinPath(game, L"zh-CN-backup-gdv")) ||
                PathExists(JoinPath(game, L"zh-CN-backup-das")) || PathExists(JoinPath(game, L"zh-CN-backup-dosbox"));
    std::string sha;
    try { sha = ShaFile(exe); } catch (Fail&) { d.state = GameState::Unknown; return d; }
    const FileEnt* f = FindFile(m, L"ROTH.EXE");
    if (f && sha == f->out) d.state = GameState::Current;
    else if (f && sha == f->orig) d.state = d.backups ? GameState::Other : GameState::Original;
    else if (PathExists(JoinPath(roth, L"zh-CN-backup\\ROTH.EXE"))) d.state = GameState::Other;
    else d.state = GameState::Unknown;
    return d;
}

// ---- 安装 ----
std::wstring RunInstall(Package& pkg, const std::wstring& game, bool staging, const Progress& progress) {
    const Manifest& m = pkg.man;
    Ctx c(m, game, progress);
    CheckGame(c);

    // 解压到临时目录
    wchar_t tmp[MAX_PATH + 1];
    GetTempPathW(MAX_PATH, tmp);
    c.payload = JoinPath(tmp, L"ROTH-CN-" + Num(GetCurrentProcessId()) + L"-" + Num(GetTickCount()));
    struct TmpGuard { std::wstring p; ~TmpGuard() { try { DeleteTree(p); } catch (...) {} } } guard{c.payload};
    MakeDirs(c.payload);
    c.Step(0, L"正在解压补丁数据…");
    uint64_t total = pkg.total ? pkg.total : 1;
    int last = -1;
    pkg.Extract(c.payload, [&](uint64_t done) {
        int pct = (int)(done * 40 / total);
        if (pct != last) { last = pct; c.Step(pct, L"正在解压补丁数据…"); }
    });

    c.Step(40, L"正在校验补丁文件…");
    for (auto& f : m.films) if (ShaFile(JoinPath(c.payload, L"gdv\\" + f.name)) != f.patchSha) Throw(L"补丁文件损坏：" + f.name);
    for (auto& d : m.das) if (ShaFile(JoinPath(c.payload, L"das\\" + d.name + L".bin")) != d.patchSha) Throw(L"补丁文件损坏：" + d.name);
    for (auto& f : m.files) if (ShaFile(JoinPath(c.payload, f.name)) != f.out) Throw(L"补丁文件损坏：" + f.name);
    if (ShaFile(JoinPath(c.payload, L"DBASE300.ADD")) != m.addSha) Throw(L"补丁文件损坏：DBASE300.ADD");

    c.Step(44, L"正在检查游戏文件…");
    AssertPagesOriginal(c);
    // 游戏从 CONFIG.INI 的 SourcePath 读取 DBASE300.DAT，Steam 版固定是 C:\DATA（即游戏目录下的 DATA）
    std::wstring ini = JoinPath(c.roth, L"CONFIG.INI");
    if (PathExists(ini)) {
        auto raw = ReadAll(ini);
        for (auto& line : Split(std::string(raw.begin(), raw.end()), '\n')) {
            size_t a = line.find_first_not_of(" \t");
            if (a == std::string::npos || _strnicmp(line.c_str() + a, "SourcePath", 10) != 0) continue;
            size_t e = line.find('=', a);
            std::string rest = line.substr(a + 10, e == std::string::npos ? 0 : e - a - 10);
            if (e == std::string::npos || rest.find_first_not_of(" \t") != std::string::npos) continue;
            std::string v = line.substr(e + 1);
            while (!v.empty() && (v.back() == '\r' || v.back() == ' ' || v.back() == '\t')) v.pop_back();
            size_t s = v.find_first_not_of(" \t");
            v = s == std::string::npos ? "" : v.substr(s);
            while (!v.empty() && v.back() == '\\') v.pop_back();
            if (_stricmp(v.c_str(), "C:\\DATA") != 0) Throw(L"CONFIG.INI 里的 SourcePath 不是 Steam 版默认路径，未做任何修改");
            break;
        }
    }
    auto plans = GetFilmPlan(c);
    c.Step(50, L"正在检查游戏文件…");
    for (auto& d : m.das) ReadDasOriginal(c, d.name, d.sha);

    // 现有文件必须是原版，或者是本补丁某个版本（有完整备份）
    bool hasBackup = true;
    for (auto& f : m.files) if (!PathExists(JoinPath(c.backup, f.name))) hasBackup = false;
    for (auto& f : m.files) {
        if (ShaFile(JoinPath(c.roth, f.name)) != f.orig && !hasBackup) Throw(f.name + L" 不是受支持的原版文件，已停止，未做任何修改");
    }
    if (hasBackup) {
        for (auto& f : m.files) if (ShaFile(JoinPath(c.backup, f.name)) != f.orig) Throw(L"已有备份校验失败：" + JoinPath(c.backup, f.name) + L"，未做任何修改");
    } else {
        MakeDirs(c.backup);
        for (auto& f : m.files) CopyOne(JoinPath(c.roth, f.name), JoinPath(c.backup, f.name));
        for (auto& f : m.files) if (ShaFile(JoinPath(c.backup, f.name)) != f.orig) Throw(L"备份校验失败：" + f.name);
    }

    // 先接上中文页面，再换上指向它们的 DBASE100。中途断开时旧文件照常可用，重新运行安装即可
    c.Step(54, L"正在写入文档页…");
    auto add = ReadAll(JoinPath(c.payload, L"DBASE300.ADD"));
    SetPagesTail(c, &add);
    if (ShaFile(c.pagesFile) != m.pagesPatchedSha) Throw(L"安装后校验失败：" + c.pagesFile + L"（可运行卸载还原）");
    c.Step(58, L"正在写入游戏程序和文本…");
    for (auto& f : m.files) {
        std::wstring t = JoinPath(c.roth, f.name + L".zh-CN.tmp");
        CopyOne(JoinPath(c.payload, f.name), t);
        MoveReplace(t, JoinPath(c.roth, f.name));
    }
    for (auto& f : m.files) if (ShaFile(JoinPath(c.roth, f.name)) != f.out) Throw(L"安装后校验失败：" + f.name + L"（可运行卸载还原）");

    for (size_t i = 0; i < plans.size(); i++) {
        c.Step(60 + (int)(i * 26 / std::max<size_t>(plans.size(), 1)), L"正在写入过场视频 " + plans[i].film->name + L"…");
        InstallFilm(c, plans[i]);
    }
    for (auto& p : plans) if (ShaFile(p.path) != p.film->newSha) Throw(L"安装后校验失败：" + p.path + L"（可运行卸载还原）");
    for (size_t i = 0; i < m.das.size(); i++) {
        c.Step(86 + (int)(i * 6 / std::max<size_t>(m.das.size(), 1)), L"正在写入关卡贴图 " + m.das[i].name + L"…");
        InstallDas(c, m.das[i]);
    }

    if (staging) {
        c.Step(92, L"正在安装 DOSBox Staging…");
        AssertDosBox(c);
        InstallDosBox(c);
    } else {
        c.Step(92, L"正在检查 DOSBox…");
        if (RestoreDosBox(c)) c.notes.push_back(L"已换回 Steam 原版 DOSBox 0.74。");
    }

    c.Step(98, L"正在写入说明文件…");
    std::wstring docSrc = JoinPath(c.payload, L"docs");
    if (IsDir(docSrc)) {
        DeleteTree(c.docs);
        MakeDirs(c.docs);
        if (PathExists(JoinPath(docSrc, L"readme.txt"))) CopyOne(JoinPath(docSrc, L"readme.txt"), JoinPath(c.docs, L"使用说明.txt"));
        if (PathExists(JoinPath(docSrc, L"third-party.txt"))) CopyOne(JoinPath(docSrc, L"third-party.txt"), JoinPath(c.docs, L"第三方软件说明.txt"));
        if (IsDir(JoinPath(docSrc, L"font-license"))) CopyTree(JoinPath(docSrc, L"font-license"), JoinPath(c.docs, L"font-license"));
    }
    c.Step(100, L"安装完成");
    std::wstring msg = L"安装完成，照常从 Steam 启动游戏即可。";
    for (auto& n : c.notes) msg += L"\n" + n;
    return msg;
}

// ---- 卸载 ----
std::wstring RunUninstall(Package& pkg, const std::wstring& game, const Progress& progress) {
    const Manifest& m = pkg.man;
    Ctx c(m, game, progress);
    CheckGame(c);
    c.Step(0, L"正在检查游戏文件…");
    AssertPagesOriginal(c);
    auto plans = GetFilmPlan(c);
    c.Step(15, L"正在检查关卡贴图…");
    auto das = GetDasNames(c);
    for (auto& d : das) ReadDasOriginal(c, d.name, d.sha);
    AssertDosBox(c);
    for (auto& f : m.files) {
        if (ShaFile(JoinPath(c.roth, f.name)) == f.orig) continue;
        std::wstring b = JoinPath(c.backup, f.name);
        if (!PathExists(b)) Throw(L"备份缺失：" + b + L"，无法还原");
        if (ShaFile(b) != f.orig) Throw(L"备份文件校验失败：" + b);
    }
    for (size_t i = 0; i < plans.size(); i++) {
        c.Step(30 + (int)(i * 40 / std::max<size_t>(plans.size(), 1)), L"正在还原过场视频 " + plans[i].film->name + L"…");
        RestoreFilm(c, plans[i]);
    }
    for (auto& p : plans) if (ShaFile(p.path) != p.film->sha) Throw(L"还原后校验失败：" + p.path);
    DeleteTree(c.gdvBackup);
    for (size_t i = 0; i < das.size(); i++) {
        c.Step(70 + (int)(i * 15 / std::max<size_t>(das.size(), 1)), L"正在还原关卡贴图 " + das[i].name + L"…");
        if (ShaFile(JoinPath(c.dasDir, das[i].name)) != das[i].sha) WriteDas(c, das[i].name, ReadDasOriginal(c, das[i].name, das[i].sha), das[i].sha);
    }
    DeleteTree(c.dasBackup);
    c.Step(85, L"正在还原 DOSBox…");
    RestoreDosBox(c);
    c.Step(92, L"正在还原游戏程序和文本…");
    for (auto& f : m.files) if (ShaFile(JoinPath(c.roth, f.name)) != f.orig) CopyOne(JoinPath(c.backup, f.name), JoinPath(c.roth, f.name));
    for (auto& f : m.files) if (ShaFile(JoinPath(c.roth, f.name)) != f.orig) Throw(L"还原后校验失败：" + f.name);
    // DBASE100 已经指回原来的页面，这时才能去掉追加的部分
    c.Step(96, L"正在还原文档页…");
    SetPagesTail(c, nullptr);
    if (ShaFile(c.pagesFile) != m.pagesSha) Throw(L"还原后校验失败：" + c.pagesFile);
    RemoveBackup(c.backup);
    DeleteTree(c.docs);
    c.Step(100, L"卸载完成");
    return L"已还原英文原版文件。";
}

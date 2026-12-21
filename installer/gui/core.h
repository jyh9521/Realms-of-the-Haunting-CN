// 安装和卸载逻辑，与 installer/install.ps1 一一对应，备份格式完全相同，两者可以互相接手。
#pragma once
#include <windows.h>
#include <stdint.h>
#include <string>
#include <vector>
#include <map>
#include <functional>

struct Fail { std::wstring msg; };
[[noreturn]] void Throw(const std::wstring& m);

std::wstring U8ToW(const std::string& s);
std::string WToU8(const std::wstring& s);
std::wstring JoinPath(const std::wstring& a, const std::wstring& b);
bool PathExists(const std::wstring& p);
bool IsDir(const std::wstring& p);
void DeleteTree(const std::wstring& p);
std::string ShaFile(const std::wstring& p);

struct FileEnt { std::wstring name; std::string orig, out; };
struct Film { std::wstring name; int64_t size = 0; std::string sha, newSha, patchSha; std::vector<int64_t> ops; };
struct Das { std::wstring name; std::string sha, newSha, patchSha; std::vector<int64_t> ranges; };

struct Manifest {
    std::wstring label, guide, notice;
    int64_t pagesSize = 0;
    std::string pagesSha, pagesPatchedSha, addSha;
    std::vector<FileEnt> files;
    std::vector<Film> films;
    std::vector<Das> das;
    std::vector<std::wstring> dbOrigFiles;
    std::map<std::wstring, std::string> dbOrig;
    bool hasStaging = false;
    bool Parse(const std::string& text);
};

// 安装包：exe 末尾依次是 cab、清单文本和 48 字节的尾部
struct Package {
    std::wstring exe;
    uint64_t cabOff = 0, cabLen = 0, total = 0;
    Manifest man;
    bool Load(std::wstring* err);
    // 解压到 dir，progress 收到已写出的字节数
    void Extract(const std::wstring& dir, const std::function<void(uint64_t)>& progress);
};

typedef std::function<void(int pct, const std::wstring& step)> Progress;

enum class GameState { NotFound, Original, Current, Other, Unknown };
struct Detect {
    GameState state = GameState::NotFound;
    bool staging = false;      // 当前装着 DOSBox Staging
    bool backups = false;      // 有本补丁留下的备份
};
Detect DetectGame(const std::wstring& game, const Manifest& m);
std::wstring NormalizeGameDir(const std::wstring& dir);
std::vector<std::wstring> FindGameDirs();

// 成功时返回结果说明，失败抛出 Fail
std::wstring RunInstall(Package& pkg, const std::wstring& game, bool staging, const Progress& progress);
std::wstring RunUninstall(Package& pkg, const std::wstring& game, const Progress& progress);

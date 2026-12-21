// 《幽魂之境》简体中文补丁安装器：界面部分。
// 只用系统自带的 Win32、GDI+、cabinet.dll 和 bcrypt.dll，Windows 7 到 11 都能直接运行。
#include "core.h"
#include <windowsx.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shlwapi.h>
#include <objidl.h>
#include <algorithm>
namespace Gdiplus { using std::min; using std::max; }  // GDI+ 头文件要用 min/max，编译时定义了 NOMINMAX
#include <gdiplus.h>
#include <stdio.h>
#include <math.h>
#include <memory>
#include <algorithm>

#pragma comment(lib, "gdiplus.lib")
#pragma comment(lib, "shlwapi.lib")
#pragma comment(lib, "shell32.lib")
#pragma comment(lib, "ole32.lib")
#pragma comment(lib, "advapi32.lib")
#pragma comment(lib, "user32.lib")
#pragma comment(lib, "gdi32.lib")

using namespace Gdiplus;

static const wchar_t* kBlog = L"https://blog.blfy.cc/";
static const wchar_t* kAuthor = L"伯翎飞云";

// Miuix 浅色主题
static const ARGB kBackground = 0xFFF7F7F7;
static const ARGB kCard = 0xFFFFFFFF;
static const ARGB kPrimary = 0xFF3482FF;
static const ARGB kPrimaryHover = 0xFF2C74EB;
static const ARGB kPrimaryDisabled = 0xFFC2D9FF;
static const ARGB kSecondary = 0xFFF0F0F0;
static const ARGB kSecondaryHover = 0xFFE6E6E6;
static const ARGB kOnSecondary = 0xFF303030;
static const ARGB kOnSecondaryDisabled = 0xFFB2B2B2;
static const ARGB kTrackOff = 0xFFE6E6E6;
static const ARGB kText = 0xFF000000;
static const ARGB kText80 = 0xCC000000;
static const ARGB kSummary = 0x99000000;
static const ARGB kSmallTitle = 0xFF8C93B0;
static const ARGB kDivider = 0xFFE0E0E0;
static const ARGB kDanger = 0xFFE5484D;
static const ARGB kSuccess = 0xFF2EA043;

static const float W = 680, H = 640;

enum Hit { HNone, HClose, HMin, HChange, HSwitch, HUninstall, HInstall, HBlog, HGuide, HNotice, HOk };
enum class Mode { Idle, Busy, Done };

#define WM_APP_PROGRESS (WM_APP + 1)
#define WM_APP_DONE (WM_APP + 2)
#define WM_APP_AUTORUN (WM_APP + 3)

struct Msg { int pct; std::wstring text; bool ok; };

static struct App {
    HINSTANCE inst;
    HWND hwnd = NULL;
    float s = 1;
    Package pkg;
    std::wstring dir;
    Detect det;
    bool staging = true, stagingAllowed = true;
    float knob = 1;  // 开关滑块位置 0..1
    Mode mode = Mode::Idle;
    int pct = 0;
    std::wstring step, result;
    bool resultOk = true;
    Hit hover = HNone, pressed = HNone;
    RectF rc[16];
    bool tracking = false;
    bool roundCorners = false;
    std::wstring autorun;  // 提权后自动执行的操作
    IStream* logoStream = nullptr;
    Bitmap* logo = nullptr;
    std::unique_ptr<Bitmap> logoScaled;
    std::wstring font;
} A;

static float S(float v) { return v * A.s; }
static RectF R(float x, float y, float w, float h) { return RectF(S(x), S(y), S(w), S(h)); }

static void RoundRect(GraphicsPath& p, const RectF& r, float rad) {
    float d = std::min(rad * 2, std::min(r.Width, r.Height));
    p.AddArc(r.X, r.Y, d, d, 180, 90);
    p.AddArc(r.X + r.Width - d, r.Y, d, d, 270, 90);
    p.AddArc(r.X + r.Width - d, r.Y + r.Height - d, d, d, 0, 90);
    p.AddArc(r.X, r.Y + r.Height - d, d, d, 90, 90);
    p.CloseFigure();
}

static void FillRound(Graphics& g, const RectF& r, float rad, const Brush& b) {
    GraphicsPath p;
    RoundRect(p, r, rad);
    g.FillPath(&b, &p);
}

static void FillRound(Graphics& g, const RectF& r, float rad, ARGB c) { SolidBrush b{Color(c)}; FillRound(g, r, rad, b); }

static std::unique_ptr<Font> MakeFont(float px, int style = FontStyleRegular) {
    FontFamily fam(A.font.c_str());
    return std::unique_ptr<Font>(new Font(&fam, S(px), style, UnitPixel));
}

static void Text(Graphics& g, const std::wstring& t, float px, const RectF& r, ARGB col, StringAlignment h = StringAlignmentNear,
                 StringAlignment v = StringAlignmentCenter, int style = FontStyleRegular, StringTrimming trim = StringTrimmingEllipsisCharacter,
                 bool wrap = false) {
    auto f = MakeFont(px, style);
    StringFormat sf;
    sf.SetAlignment(h);
    sf.SetLineAlignment(v);
    sf.SetTrimming(trim);
    if (!wrap) sf.SetFormatFlags(StringFormatFlagsNoWrap);
    SolidBrush b{Color(col)};
    g.DrawString(t.c_str(), -1, f.get(), r, &sf, &b);
}

static float TextWidth(Graphics& g, const std::wstring& t, float px, int style = FontStyleRegular) {
    auto f = MakeFont(px, style);
    RectF out;
    StringFormat sf;
    sf.SetFormatFlags(StringFormatFlagsNoWrap);
    g.MeasureString(t.c_str(), -1, f.get(), PointF(0, 0), &sf, &out);
    return out.Width + S(4);
}

static ARGB Mix(ARGB a, ARGB b, float t) {
    auto ch = [&](int sh) { return (ARGB)((float)((a >> sh) & 255) * (1 - t) + (float)((b >> sh) & 255) * t + 0.5f) << sh; };
    return ch(24) | ch(16) | ch(8) | ch(0);
}

// ---- 状态 ----
static bool CanInstall() { return A.det.state != GameState::NotFound && A.mode == Mode::Idle; }
static bool CanUninstall() {
    return A.mode == Mode::Idle && A.det.state != GameState::NotFound &&
           (A.det.state == GameState::Current || A.det.state == GameState::Other || A.det.backups);
}

static void Refresh() {
    A.det = DetectGame(A.dir, A.pkg.man);
    if (A.stagingAllowed && A.det.state != GameState::NotFound && A.det.state != GameState::Original && A.det.backups)
        A.staging = A.det.staging;
    A.knob = A.staging ? 1.f : 0.f;
    InvalidateRect(A.hwnd, NULL, FALSE);
}

static std::wstring StateText(ARGB* col) {
    *col = kSummary;
    switch (A.det.state) {
    case GameState::NotFound:
        *col = kDanger;
        return A.dir.empty() ? L"没有找到游戏，请点“更改”选择游戏安装目录" : L"这里没有 ROTH\\ROTH.EXE，不是游戏安装目录";
    case GameState::Original: return L"英文原版，可以安装";
    case GameState::Current: *col = kSuccess; return L"已安装本版汉化，可重新安装或卸载";
    case GameState::Other: *col = kPrimary; return L"已安装其他版本的汉化，可直接覆盖安装";
    default: *col = kDanger; return L"ROTH.EXE 不是受支持的版本，请先在 Steam 里验证游戏文件完整性";
    }
}

// ---- 绘制 ----
static void PrepareLogo(int w, int h) {
    if (!A.logo || (A.logoScaled && (int)A.logoScaled->GetWidth() == w && (int)A.logoScaled->GetHeight() == h)) return;
    A.logoScaled.reset(new Bitmap(w, h, PixelFormat32bppPARGB));
    Graphics g(A.logoScaled.get());
    g.SetInterpolationMode(InterpolationModeHighQualityBicubic);
    g.SetPixelOffsetMode(PixelOffsetModeHighQuality);
    g.SetCompositingQuality(CompositingQualityHighQuality);
    g.DrawImage(A.logo, RectF(0, 0, (REAL)w, (REAL)h), 0, 0, (REAL)A.logo->GetWidth(), (REAL)A.logo->GetHeight(), UnitPixel);
}

static void Button(Graphics& g, Hit id, const RectF& r, const std::wstring& label, bool primary, bool enabled) {
    A.rc[id] = r;
    bool hot = enabled && (A.hover == id);
    bool down = hot && A.pressed == id;
    ARGB bg, fg;
    if (primary) { bg = !enabled ? kPrimaryDisabled : hot ? kPrimaryHover : kPrimary; fg = 0xFFFFFFFF; }
    else { bg = !enabled ? 0xFFF2F2F2 : hot ? kSecondaryHover : kSecondary; fg = enabled ? kOnSecondary : kOnSecondaryDisabled; }
    if (down) bg = Mix(bg, 0xFF000000, 0.08f);
    FillRound(g, r, S(16), bg);
    Text(g, label, 16, r, fg, StringAlignmentCenter, StringAlignmentCenter, primary ? FontStyleBold : FontStyleRegular);
}

static void Link(Graphics& g, Hit id, float x, float y, const std::wstring& t, ARGB col, bool alignRight) {
    float w = TextWidth(g, t, 13) + S(2);
    RectF r(alignRight ? x - w : x, y, w, S(22));
    A.rc[id] = r;
    ARGB c = A.hover == id ? Mix(col, 0xFF000000, 0.25f) : col;
    Text(g, t, 13, r, c, StringAlignmentNear, StringAlignmentCenter);
    if (A.hover == id) {
        Pen p(Color(c), S(1));
        g.DrawLine(&p, r.X, r.Y + r.Height - S(3), r.X + r.Width - S(2), r.Y + r.Height - S(3));
    }
}

static void Paint(HDC hdc) {
    RECT cr;
    GetClientRect(A.hwnd, &cr);
    int cw = cr.right, ch = cr.bottom;
    if (cw <= 0 || ch <= 0) return;
    Bitmap buf(cw, ch, PixelFormat32bppPARGB);
    Graphics g(&buf);
    g.SetSmoothingMode(SmoothingModeAntiAlias);
    g.SetPixelOffsetMode(PixelOffsetModeHalf);
    g.SetTextRenderingHint(TextRenderingHintAntiAliasGridFit);
    g.Clear(Color(kBackground));
    for (auto& r : A.rc) r = RectF();

    // 标题栏
    Text(g, L"汉化补丁安装器", 13, R(28, 8, 300, 30), kSmallTitle);
    for (Hit id : {HMin, HClose}) {
        RectF r = id == HClose ? R(W - 50, 6, 36, 34) : R(W - 90, 6, 36, 34);
        A.rc[id] = r;
        if (A.hover == id) FillRound(g, r, S(10), A.pressed == id ? 0xFFE0E0E0 : 0xFFEBEBEB);
        Pen p(Color(kOnSecondary), S(1.3f));
        float cx = r.X + r.Width / 2, cy = r.Y + r.Height / 2, k = S(5.5f);
        if (id == HClose) { g.DrawLine(&p, cx - k, cy - k, cx + k, cy + k); g.DrawLine(&p, cx - k, cy + k, cx + k, cy - k); }
        else g.DrawLine(&p, cx - k, cy, cx + k, cy);
    }

    // 标志卡片：深色底衬出金色标题
    RectF hero = R(24, 46, W - 48, 228);
    {
        GraphicsPath p;
        RoundRect(p, hero, S(20));
        LinearGradientBrush lg(PointF(0, hero.Y), PointF(0, hero.Y + hero.Height), Color(0xFF1B1714), Color(0xFF2C2219));
        g.FillPath(&lg, &p);
        GraphicsPath glow;
        glow.AddEllipse(RectF(hero.X + hero.Width * 0.15f, hero.Y - hero.Height * 0.1f, hero.Width * 0.7f, hero.Height * 1.1f));
        PathGradientBrush pg(&glow);
        pg.SetCenterColor(Color(0x5A6B4A22));
        Color edge(0x006B4A22);
        int n = 1;
        pg.SetSurroundColors(&edge, &n);
        Region clip(&p);
        g.SetClip(&clip);
        g.FillPath(&pg, &glow);
        g.ResetClip();
    }
    if (A.logo) {
        float lh = S(176), lw = lh * A.logo->GetWidth() / A.logo->GetHeight();
        PrepareLogo((int)(lw + 0.5f), (int)(lh + 0.5f));
        g.DrawImage(A.logoScaled.get(), (REAL)(int)(hero.X + (hero.Width - lw) / 2), (REAL)(int)(hero.Y + S(14)));
    }
    Text(g, A.pkg.man.label, 13, RectF(hero.X, hero.Y + S(194), hero.Width, S(24)), 0xFFB9A98C, StringAlignmentCenter);

    // 游戏目录
    Text(g, L"游戏目录", 13, R(36, 284, 300, 24), kSmallTitle);
    RectF c1 = R(24, 310, W - 48, 78);
    FillRound(g, c1, S(16), kCard);
    ARGB stateCol;
    std::wstring st = StateText(&stateCol);
    float textW = c1.Width - S(20 + 20 + 84 + 12);
    Text(g, A.dir.empty() ? L"未选择" : A.dir, 16, RectF(c1.X + S(20), c1.Y + S(13), textW, S(26)), kText, StringAlignmentNear,
         StringAlignmentCenter, FontStyleRegular, StringTrimmingEllipsisPath);
    {
        SolidBrush dot{Color(stateCol)};
        g.FillEllipse(&dot, RectF(c1.X + S(20), c1.Y + S(48), S(7), S(7)));
    }
    Text(g, st, 13, RectF(c1.X + S(33), c1.Y + S(40), textW - S(13), S(22)), stateCol == kDanger ? kDanger : kSummary);
    Button(g, HChange, RectF(c1.X + c1.Width - S(20 + 84), c1.Y + S(19), S(84), S(40)), L"更改", false, A.mode == Mode::Idle);

    // 选项
    Text(g, L"选项", 13, R(36, 400, 300, 24), kSmallTitle);
    RectF c2 = R(24, 426, W - 48, 78);
    FillRound(g, c2, S(16), kCard);
    A.rc[HSwitch] = c2;
    if (A.hover == HSwitch && A.stagingAllowed && A.mode == Mode::Idle) FillRound(g, c2, S(16), 0x08000000);
    bool swOn = A.stagingAllowed && A.mode == Mode::Idle;
    Text(g, L"使用 DOSBox Staging", 16, RectF(c2.X + S(20), c2.Y + S(13), c2.Width - S(100), S(26)), swOn ? kText : 0x66000000);
    Text(g, A.stagingAllowed ? L"无边框全屏，画面更清晰，F6 切换分辨率；关闭则用 Steam 自带的 DOSBox 0.74"
                             : L"需要 64 位 Windows 8 或更新版本，本机将使用 Steam 自带的 DOSBox 0.74",
         13, RectF(c2.X + S(20), c2.Y + S(40), c2.Width - S(110), S(22)), kSummary);
    {
        RectF tr(c2.X + c2.Width - S(20 + 49), c2.Y + (c2.Height - S(28)) / 2, S(49), S(28));
        ARGB on = swOn ? kPrimary : kPrimaryDisabled, off = swOn ? kTrackOff : 0xFFF0F0F0;
        FillRound(g, tr, S(14), Mix(off, on, A.knob));
        SolidBrush th{Color(swOn ? 0xFFFFFFFF : 0xFFFCFCFC)};
        g.FillEllipse(&th, RectF(tr.X + S(4) + S(21) * A.knob, tr.Y + S(4), S(20), S(20)));
    }

    // 操作区
    float ay = 524;
    if (A.mode == Mode::Idle) {
        bool cur = A.det.state == GameState::Current || A.det.state == GameState::Other;
        Button(g, HUninstall, R(24, ay, 200, 52), L"卸载汉化", false, CanUninstall());
        Button(g, HInstall, R(236, ay, W - 260, 52), cur ? L"重新安装汉化" : L"安装汉化", true, CanInstall());
    } else if (A.mode == Mode::Busy) {
        Text(g, A.step, 14, R(28, ay, W - 140, 24), kText80);
        wchar_t p[16];
        swprintf(p, 16, L"%d%%", A.pct);
        Text(g, p, 14, R(W - 128, ay, 100, 24), kPrimary, StringAlignmentFar);
        RectF bar = R(28, ay + 34, W - 56, 6);
        FillRound(g, bar, S(3), kSecondary);
        if (A.pct > 0) FillRound(g, RectF(bar.X, bar.Y, std::max(bar.Height, bar.Width * A.pct / 100), bar.Height), S(3), kPrimary);
    } else {
        RectF tr = R(28, ay - 6, W - 56 - 140, 64);
        Text(g, A.result, 14, tr, A.resultOk ? kText80 : kDanger, StringAlignmentNear, StringAlignmentCenter, A.resultOk ? FontStyleRegular : FontStyleRegular,
             StringTrimmingEllipsisCharacter, true);
        Button(g, HOk, R(W - 24 - 124, ay, 124, 52), L"好的", true, true);
    }

    // 页脚
    float fy = S(H - 36);
    Link(g, HGuide, S(28), fy, L"使用说明", kSummary, false);
    Link(g, HNotice, A.rc[HGuide].X + A.rc[HGuide].Width + S(16), fy, L"第三方软件授权", kSummary, false);
    Link(g, HBlog, S(W - 28), fy, kAuthor, kPrimary, true);

    if (!A.roundCorners) {
        Pen p(Color(kDivider), 1);
        g.SetSmoothingMode(SmoothingModeNone);
        g.DrawRectangle(&p, 0, 0, cw - 1, ch - 1);
    }

    Graphics out(hdc);
    out.DrawImage(&buf, 0, 0);
}

// ---- 操作 ----
static bool IsElevated() {
    HANDLE t;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &t)) return false;
    TOKEN_ELEVATION e = {};
    DWORD n = 0;
    bool r = GetTokenInformation(t, TokenElevation, &e, sizeof(e), &n) && e.TokenIsElevated;
    CloseHandle(t);
    return r;
}

static bool CanWrite(const std::wstring& dir) {
    if (!IsDir(dir)) return true;
    std::wstring p = JoinPath(dir, L"zh-CN-write-test.tmp");
    HANDLE h = CreateFileW(p.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, FILE_ATTRIBUTE_TEMPORARY | FILE_FLAG_DELETE_ON_CLOSE, NULL);
    if (h == INVALID_HANDLE_VALUE) return false;
    CloseHandle(h);
    return true;
}

static bool NeedElevation(const std::wstring& g) {
    for (auto sub : {L"", L"ROTH", L"ROTH\\M", L"DATA", L"DATA\\GDV", L"DOSBOX"})
        if (!CanWrite(*sub ? JoinPath(g, sub) : g)) return true;
    return false;
}

static void Start(bool install) {
    if (A.mode != Mode::Idle) return;
    if (install ? !CanInstall() : !CanUninstall()) return;
    if (!IsElevated() && NeedElevation(A.dir)) {
        std::wstring args = std::wstring(L"/run ") + (install ? L"install" : L"uninstall") + L" /dir \"" + A.dir + L"\"";
        if (!A.staging) args += L" /nostaging";
        SHELLEXECUTEINFOW se = {sizeof(se)};
        se.hwnd = A.hwnd;
        se.lpVerb = L"runas";
        se.lpFile = A.pkg.exe.c_str();
        se.lpParameters = args.c_str();
        se.nShow = SW_SHOWNORMAL;
        if (ShellExecuteExW(&se)) { DestroyWindow(A.hwnd); return; }
        A.mode = Mode::Done;
        A.resultOk = false;
        A.result = L"游戏目录需要管理员权限才能写入，请允许安装器以管理员身份运行。";
        InvalidateRect(A.hwnd, NULL, FALSE);
        return;
    }
    A.mode = Mode::Busy;
    A.pct = 0;
    A.step = install ? L"正在准备安装…" : L"正在准备卸载…";
    InvalidateRect(A.hwnd, NULL, FALSE);
    struct Job { bool install; bool staging; std::wstring dir; HWND hwnd; };
    Job* job = new Job{install, A.staging && A.stagingAllowed, A.dir, A.hwnd};
    HANDLE th = CreateThread(NULL, 0, [](LPVOID p) -> DWORD {
        std::unique_ptr<Job> j((Job*)p);
        int last = -1;
        Progress prog = [&](int pct, const std::wstring& s) {
            PostMessageW(j->hwnd, WM_APP_PROGRESS, 0, (LPARAM) new Msg{pct, s, true});
            last = pct;
        };
        Msg* r = new Msg{100, L"", true};
        try {
            r->text = j->install ? RunInstall(A.pkg, j->dir, j->staging, prog) : RunUninstall(A.pkg, j->dir, prog);
        } catch (Fail& e) {
            r->ok = false;
            r->text = e.msg;
        } catch (std::exception&) {
            r->ok = false;
            r->text = L"内存不足或发生内部错误，未完成的部分重新运行一次即可";
        }
        PostMessageW(j->hwnd, WM_APP_DONE, 0, (LPARAM)r);
        return 0;
    }, job, 0, NULL);
    if (th) CloseHandle(th);
    else { delete job; A.mode = Mode::Idle; }
}

static void ChooseDir() {
    std::wstring chosen;
    IFileOpenDialog* d = nullptr;
    if (SUCCEEDED(CoCreateInstance(CLSID_FileOpenDialog, NULL, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&d)))) {
        DWORD o = 0;
        d->GetOptions(&o);
        d->SetOptions(o | FOS_PICKFOLDERS | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST);
        d->SetTitle(L"选择《幽魂之境》的游戏安装目录");
        if (!A.dir.empty()) {
            IShellItem* it = nullptr;
            if (SUCCEEDED(SHCreateItemFromParsingName(A.dir.c_str(), NULL, IID_PPV_ARGS(&it)))) { d->SetFolder(it); it->Release(); }
        }
        if (SUCCEEDED(d->Show(A.hwnd))) {
            IShellItem* it = nullptr;
            if (SUCCEEDED(d->GetResult(&it))) {
                PWSTR p = nullptr;
                if (SUCCEEDED(it->GetDisplayName(SIGDN_FILESYSPATH, &p))) { chosen = p; CoTaskMemFree(p); }
                it->Release();
            }
        }
        d->Release();
    } else {
        BROWSEINFOW bi = {};
        bi.hwndOwner = A.hwnd;
        bi.lpszTitle = L"选择《幽魂之境》的游戏安装目录";
        bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE;
        PIDLIST_ABSOLUTE id = SHBrowseForFolderW(&bi);
        if (id) {
            wchar_t p[MAX_PATH];
            if (SHGetPathFromIDListW(id, p)) chosen = p;
            CoTaskMemFree(id);
        }
    }
    if (!chosen.empty()) {
        A.dir = NormalizeGameDir(chosen);
        Refresh();
    }
}

static void ShowText(const wchar_t* title, const std::wstring& t) {
    MessageBoxW(A.hwnd, t.empty() ? L"（无）" : t.c_str(), title, MB_OK | MB_ICONINFORMATION);
}

static void Click(Hit h) {
    switch (h) {
    case HClose: if (A.mode != Mode::Busy) DestroyWindow(A.hwnd); break;
    case HMin: ShowWindow(A.hwnd, SW_MINIMIZE); break;
    case HChange: if (A.mode == Mode::Idle) ChooseDir(); break;
    case HSwitch:
        if (A.mode == Mode::Idle && A.stagingAllowed) { A.staging = !A.staging; SetTimer(A.hwnd, 1, 15, NULL); }
        break;
    case HInstall: Start(true); break;
    case HUninstall: Start(false); break;
    case HOk: A.mode = Mode::Idle; Refresh(); break;
    case HBlog: ShellExecuteW(A.hwnd, L"open", kBlog, NULL, NULL, SW_SHOWNORMAL); break;
    case HGuide: ShowText(L"使用说明", A.pkg.man.guide); break;
    case HNotice: ShowText(L"第三方软件授权", A.pkg.man.notice); break;
    default: break;
    }
    InvalidateRect(A.hwnd, NULL, FALSE);
}

static Hit HitTest(int x, int y) {
    PointF p((REAL)x, (REAL)y);
    for (Hit id : {HClose, HMin, HChange, HUninstall, HInstall, HOk, HBlog, HGuide, HNotice, HSwitch})
        if (A.rc[id].Width > 0 && A.rc[id].Contains(p)) return id;
    return HNone;
}

static bool Clickable(Hit h) {
    switch (h) {
    case HClose: return A.mode != Mode::Busy;
    case HMin: case HBlog: case HGuide: case HNotice: return true;
    case HChange: return A.mode == Mode::Idle;
    case HSwitch: return A.mode == Mode::Idle && A.stagingAllowed;
    case HInstall: return CanInstall();
    case HUninstall: return CanUninstall();
    case HOk: return A.mode == Mode::Done;
    default: return false;
    }
}

static LRESULT CALLBACK WndProc(HWND h, UINT m, WPARAM wp, LPARAM lp) {
    switch (m) {
    case WM_NCHITTEST: {
        POINT pt = {GET_X_LPARAM(lp), GET_Y_LPARAM(lp)};
        ScreenToClient(h, &pt);
        Hit id = HitTest(pt.x, pt.y);
        if (id == HNone && pt.y < S(274)) return HTCAPTION;
        return HTCLIENT;
    }
    case WM_ERASEBKGND: return 1;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(h, &ps);
        Paint(dc);
        EndPaint(h, &ps);
        return 0;
    }
    case WM_MOUSEMOVE: {
        if (!A.tracking) {
            TRACKMOUSEEVENT t = {sizeof(t), TME_LEAVE, h, 0};
            TrackMouseEvent(&t);
            A.tracking = true;
        }
        Hit id = HitTest(GET_X_LPARAM(lp), GET_Y_LPARAM(lp));
        if (!Clickable(id)) id = HNone;
        if (id != A.hover) { A.hover = id; InvalidateRect(h, NULL, FALSE); }
        return 0;
    }
    case WM_MOUSELEAVE:
        A.tracking = false;
        if (A.hover != HNone) { A.hover = HNone; InvalidateRect(h, NULL, FALSE); }
        return 0;
    case WM_SETCURSOR:
        if (LOWORD(lp) == HTCLIENT && A.hover != HNone) { SetCursor(LoadCursor(NULL, IDC_HAND)); return TRUE; }
        break;
    case WM_LBUTTONDOWN: {
        Hit id = HitTest(GET_X_LPARAM(lp), GET_Y_LPARAM(lp));
        if (Clickable(id)) { A.pressed = id; SetCapture(h); InvalidateRect(h, NULL, FALSE); }
        return 0;
    }
    case WM_LBUTTONUP: {
        Hit was = A.pressed;
        A.pressed = HNone;
        if (GetCapture() == h) ReleaseCapture();
        Hit id = HitTest(GET_X_LPARAM(lp), GET_Y_LPARAM(lp));
        if (was != HNone && id == was && Clickable(id)) Click(id);
        else InvalidateRect(h, NULL, FALSE);
        return 0;
    }
    case WM_KEYDOWN:
        if (wp == VK_ESCAPE && A.mode != Mode::Busy) DestroyWindow(h);
        else if (wp == VK_RETURN) {
            if (A.mode == Mode::Done) Click(HOk);
            else if (A.mode == Mode::Idle && CanInstall()) Click(HInstall);
        }
        return 0;
    case WM_TIMER: {
        float target = A.staging ? 1.f : 0.f;
        float d = target - A.knob;
        if (fabsf(d) < 0.02f) { A.knob = target; KillTimer(h, 1); }
        else A.knob += d * 0.35f;
        InvalidateRect(h, NULL, FALSE);
        return 0;
    }
    case WM_APP_PROGRESS: {
        std::unique_ptr<Msg> msg((Msg*)lp);
        A.pct = std::max(A.pct, msg->pct);
        A.step = msg->text;
        InvalidateRect(h, NULL, FALSE);
        return 0;
    }
    case WM_APP_DONE: {
        std::unique_ptr<Msg> msg((Msg*)lp);
        A.mode = Mode::Done;
        A.resultOk = msg->ok;
        A.result = msg->ok ? msg->text : L"没有完成：" + msg->text;
        A.det = DetectGame(A.dir, A.pkg.man);
        FlashWindow(h, TRUE);
        InvalidateRect(h, NULL, FALSE);
        return 0;
    }
    case WM_APP_AUTORUN:
        Start(A.autorun == L"install");
        return 0;
    case WM_CLOSE:
        if (A.mode == Mode::Busy) { MessageBeep(MB_ICONWARNING); return 0; }
        break;
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(h, m, wp, lp);
}

// ---- 启动 ----
static bool StagingSupported() {
    typedef LONG(WINAPI * RtlGetVersionFn)(PRTL_OSVERSIONINFOW);
    RTL_OSVERSIONINFOW v = {sizeof(v)};
    auto fn = (RtlGetVersionFn)GetProcAddress(GetModuleHandleW(L"ntdll.dll"), "RtlGetVersion");
    if (!fn || fn(&v) != 0) return false;
    bool win8 = v.dwMajorVersion > 6 || (v.dwMajorVersion == 6 && v.dwMinorVersion >= 2);
    BOOL wow = FALSE;
    typedef BOOL(WINAPI * IsWow64Fn)(HANDLE, PBOOL);
    auto iw = (IsWow64Fn)GetProcAddress(GetModuleHandleW(L"kernel32.dll"), "IsWow64Process");
    bool x64 = sizeof(void*) == 8 || (iw && iw(GetCurrentProcess(), &wow) && wow);
    return win8 && x64;
}

static void LoadLogo() {
    HRSRC r = FindResourceW(A.inst, MAKEINTRESOURCEW(101), RT_RCDATA);
    if (!r) return;
    HGLOBAL g = LoadResource(A.inst, r);
    DWORD n = SizeofResource(A.inst, r);
    const BYTE* p = (const BYTE*)LockResource(g);
    A.logoStream = SHCreateMemStream(p, n);
    if (A.logoStream) {
        A.logo = Bitmap::FromStream(A.logoStream);
        if (A.logo && A.logo->GetLastStatus() != Ok) { delete A.logo; A.logo = nullptr; }
    }
}

static void PickFont() {
    for (auto f : {L"Microsoft YaHei UI", L"Microsoft YaHei", L"SimHei", L"SimSun"}) {
        FontFamily fam(f);
        if (fam.GetLastStatus() == Ok) { A.font = f; return; }
    }
    A.font = L"Segoe UI";
}

static void TryRoundCorners(HWND h) {
    HMODULE dwm = LoadLibraryW(L"dwmapi.dll");
    if (!dwm) return;
    typedef HRESULT(WINAPI * SetAttr)(HWND, DWORD, LPCVOID, DWORD);
    auto fn = (SetAttr)GetProcAddress(dwm, "DwmSetWindowAttribute");
    int pref = 2;  // DWMWA_WINDOW_CORNER_PREFERENCE = 33, DWMWCP_ROUND = 2，Windows 11 才有
    if (fn && SUCCEEDED(fn(h, 33, &pref, sizeof(pref)))) A.roundCorners = true;
}

struct Args { std::wstring run, dir, log; bool nostaging = false, silent = false; };

static Args ParseArgs() {
    Args a;
    int n = 0;
    LPWSTR* v = CommandLineToArgvW(GetCommandLineW(), &n);
    for (int i = 1; i < n; i++) {
        std::wstring s = v[i];
        auto next = [&]() { return i + 1 < n ? std::wstring(v[++i]) : std::wstring(); };
        if (_wcsicmp(s.c_str(), L"/run") == 0) a.run = next();
        else if (_wcsicmp(s.c_str(), L"/dir") == 0) a.dir = next();
        else if (_wcsicmp(s.c_str(), L"/log") == 0) a.log = next();
        else if (_wcsicmp(s.c_str(), L"/nostaging") == 0) a.nostaging = true;
        else if (_wcsicmp(s.c_str(), L"/silent") == 0) a.silent = true;
    }
    LocalFree(v);
    return a;
}

// 无界面模式：/silent /run install|uninstall /dir 目录 [/nostaging] [/log 文件]
static int RunSilent(const Args& a) {
    std::wstring dir = NormalizeGameDir(a.dir.empty() ? (FindGameDirs().empty() ? L"" : FindGameDirs()[0]) : a.dir);
    std::wstring out;
    int code = 0;
    try {
        if (a.run == L"install") out = RunInstall(A.pkg, dir, !a.nostaging && StagingSupported(), nullptr);
        else if (a.run == L"uninstall") out = RunUninstall(A.pkg, dir, nullptr);
        else { out = L"未知操作"; code = 2; }
    } catch (Fail& e) { out = e.msg; code = 1; }
    if (!a.log.empty()) {
        std::string u = WToU8(out + L"\r\n");
        HANDLE f = CreateFileW(a.log.c_str(), GENERIC_WRITE, 0, NULL, CREATE_ALWAYS, 0, NULL);
        if (f != INVALID_HANDLE_VALUE) { DWORD w; WriteFile(f, u.data(), (DWORD)u.size(), &w, NULL); CloseHandle(f); }
    }
    return code;
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE, LPWSTR, int show) {
    A.inst = inst;
    std::wstring err;
    bool ok = A.pkg.Load(&err);
    Args args = ParseArgs();
    if (args.silent) return ok ? RunSilent(args) : 3;
    if (!ok) {
        MessageBoxW(NULL, err.c_str(), L"《幽魂之境》汉化补丁", MB_OK | MB_ICONERROR);
        return 1;
    }
    // 同一时间只运行一个安装器
    HANDLE mutex = CreateMutexW(NULL, TRUE, L"ROTH-CN-Installer");
    if (mutex && GetLastError() == ERROR_ALREADY_EXISTS && args.run.empty()) {
        HWND other = FindWindowW(L"ROTHCNInstaller", NULL);
        if (other) { ShowWindow(other, SW_RESTORE); SetForegroundWindow(other); }
        return 0;
    }
    CoInitializeEx(NULL, COINIT_APARTMENTTHREADED);
    ULONG_PTR gdiTok;
    GdiplusStartupInput gsi;
    GdiplusStartup(&gdiTok, &gsi, NULL);
    PickFont();
    LoadLogo();
    A.stagingAllowed = StagingSupported() && A.pkg.man.hasStaging;
    A.staging = A.stagingAllowed;
    A.autorun = args.run;
    if (!args.dir.empty()) A.dir = NormalizeGameDir(args.dir);
    else {
        // 安装器放在游戏目录里时优先用所在目录
        std::wstring self = A.pkg.exe.substr(0, A.pkg.exe.find_last_of(L'\\'));
        if (PathExists(JoinPath(NormalizeGameDir(self), L"ROTH\\ROTH.EXE"))) A.dir = NormalizeGameDir(self);
        else {
            auto found = FindGameDirs();
            if (!found.empty()) A.dir = found[0];
        }
    }
    if (args.nostaging) A.staging = false;

    HDC sdc = GetDC(NULL);
    A.s = GetDeviceCaps(sdc, LOGPIXELSX) / 96.f;
    ReleaseDC(NULL, sdc);
    RECT wa;
    SystemParametersInfoW(SPI_GETWORKAREA, 0, &wa, 0);
    float maxS = (wa.bottom - wa.top - 20) / H;
    if (A.s > maxS) A.s = std::max(0.75f, maxS);

    WNDCLASSEXW wc = {sizeof(wc)};
    wc.style = CS_DROPSHADOW;
    wc.lpfnWndProc = WndProc;
    wc.hInstance = inst;
    wc.hCursor = LoadCursor(NULL, IDC_ARROW);
    wc.hIcon = (HICON)LoadImageW(inst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXICON), GetSystemMetrics(SM_CYICON), 0);
    wc.hIconSm = (HICON)LoadImageW(inst, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON), GetSystemMetrics(SM_CYSMICON), 0);
    wc.lpszClassName = L"ROTHCNInstaller";
    RegisterClassExW(&wc);
    int ww = (int)S(W), wh = (int)S(H);
    int x = wa.left + (wa.right - wa.left - ww) / 2, y = wa.top + (wa.bottom - wa.top - wh) / 2;
    A.hwnd = CreateWindowExW(WS_EX_APPWINDOW, wc.lpszClassName, L"《幽魂之境》简体中文汉化补丁", WS_POPUP | WS_SYSMENU | WS_MINIMIZEBOX,
                             x, y, ww, wh, NULL, NULL, inst, NULL);
    TryRoundCorners(A.hwnd);
    Refresh();
    if (args.nostaging) { A.staging = false; A.knob = 0; }
    ShowWindow(A.hwnd, show);
    UpdateWindow(A.hwnd);
    if (!A.autorun.empty()) PostMessageW(A.hwnd, WM_APP_AUTORUN, 0, 0);

    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    A.logoScaled.reset();
    delete A.logo;
    if (A.logoStream) A.logoStream->Release();
    GdiplusShutdown(gdiTok);
    CoUninitialize();
    return 0;
}

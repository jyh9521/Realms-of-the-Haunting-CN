// 《幽魂之境》简体中文补丁安装器：界面部分。
// 只用系统自带的 Win32、GDI+、cabinet.dll 和 bcrypt.dll，Windows 7 到 11 都能直接运行。
// 外观和动效照 Miuix（compose-miuix-ui/miuix）的默认参数，Miuix 没有规定的动效用 Material 3 Expressive 的。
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

// Miuix 深色主题（darkColorScheme）：页面用 surface，卡片用 surfaceContainer
static const ARGB kBackground = 0xFF000000;
static const ARGB kCard = 0xFF242424;
static const ARGB kPrimary = 0xFF277AF7;
static const ARGB kPrimaryDisabled = 0xFF253E64;
static const ARGB kOnPrimaryDisabled = 0xFF677993;
static const ARGB kSecondary = 0xFF434343;            // secondaryVariant：次要按钮
static const ARGB kSecondaryDisabled = 0xFF404040;
static const ARGB kOnSecondary = 0xFFD9D9D9;
static const ARGB kOnSecondaryDisabled = 0xFF707170;
static const ARGB kTrackOff = 0xFF505050;             // secondary：开关关闭时的轨道
static const ARGB kTrackOffDisabled = 0xFF3F3F3F;
static const ARGB kThumbOffDisabled = 0xFF797979;
static const ARGB kProgressTrack = 0xFF434343;        // secondaryContainer
static const ARGB kText = 0xFFF2F2F2;
static const ARGB kText80 = 0xCCFFFFFF;
static const ARGB kSummary = 0x80FFFFFF;
static const ARGB kDisabledTitle = 0x66FFFFFF;
static const ARGB kSmallTitle = 0xFF787E96;
static const ARGB kDivider = 0xFF393939;
static const ARGB kDanger = 0xFFF12522;
static const ARGB kSuccess = 0xFF3FB950;

static const float W = 680, H = 640;

enum Hit { HNone, HClose, HMin, HChange, HSwitch, HUninstall, HInstall, HBlog, HGuide, HNotice, HOk, HCount };
enum class Mode { Idle, Busy, Done };

#define WM_APP_PROGRESS (WM_APP + 1)
#define WM_APP_DONE (WM_APP + 2)
#define WM_APP_AUTORUN (WM_APP + 3)
#define TIMER_ANIM 2

struct Msg { int pct; std::wstring text; bool ok; };

// ---- 动效 ----
// 弹簧：单位质量，刚度 k，阻尼比 damping
struct Spring {
    float x = 0, v = 0, t = 0, k = 400, c = 40, eps = 0.001f;
    void Spec(float damping, float stiffness) { k = stiffness; c = 2 * damping * sqrtf(stiffness); }
    // Miuix 的 folmeSpring：response 是周期（秒），刚度 = (2π / response)²
    void Folme(float damping, float response) { float w = 6.2831853f / response; Spec(damping, w * w); }
    void Snap(float v0) { x = t = v0; v = 0; }
    bool Done() const { return fabsf(x - t) < eps && fabsf(v) < eps * 10; }
    void Step(float dt) {
        if (Done()) { x = t; v = 0; return; }
        while (dt > 0) {
            float h = std::min(dt, 0.002f);
            float a = -k * (x - t) - c * v;
            v += a * h;
            x += v * h;
            dt -= h;
        }
        if (Done()) { x = t; v = 0; }
    }
};

// 每个可点元素的状态：悬停、按下遮罩（MiuixIndication）和下沉缩放（Miuix SinkFeedback）
struct Fx {
    Spring hover, press, sink;
    bool down = false;
    double releaseAt = -1;
};

static double Now() {
    static LARGE_INTEGER f = {};
    if (!f.QuadPart) QueryPerformanceFrequency(&f);
    LARGE_INTEGER c;
    QueryPerformanceCounter(&c);
    return (double)c.QuadPart / f.QuadPart;
}

// Android DecelerateInterpolator(factor)
static float Decelerate(float t, float factor) { t = std::min(std::max(t, 0.f), 1.f); return 1 - powf(1 - t, 2 * factor); }

static struct App {
    HINSTANCE inst;
    HWND hwnd = NULL;
    float s = 1;
    Package pkg;
    std::wstring dir;
    Detect det;
    bool staging = true, stagingAllowed = true;
    Mode mode = Mode::Idle;
    int pct = 0;
    std::wstring step, result;
    bool resultOk = true;
    Hit hover = HNone, pressed = HNone;
    RectF rc[HCount];
    bool tracking = false;
    bool roundCorners = false;
    std::wstring autorun;  // 提权后自动执行的操作
    IStream* logoStream = nullptr;
    Bitmap* logo = nullptr;
    std::unique_ptr<Bitmap> logoScaled, stat, area, frame;
    HDC frameDc = NULL;
    HBITMAP frameBmp = NULL;
    int frameW = 0, frameH = 0;
    bool staticDirty = true;
    bool lastInstall = false;
    std::wstring font;
    std::map<int, std::unique_ptr<Font>> fonts;

    // 动效状态
    Fx fx[HCount];
    Spring thumb, thumbScale, track;  // 开关
    Spring progress;                   // 进度条 0..1
    Spring areaAlpha, areaShift;       // 操作区切换
    Spring winAlpha, winShift;         // 窗口出现
    double closeStart = -1;            // 窗口关闭
    int baseX = 0, baseY = 0;
    double last = 0;
    bool animating = false;
} A;

static float S(float v) { return v * A.s; }
static RectF R(float x, float y, float w, float h) { return RectF(S(x), S(y), S(w), S(h)); }

static void InitAnim() {
    for (auto& f : A.fx) {
        f.sink.Spec(0.8f, 600);  // SinkFeedback 默认 spring(0.8, 600)
        f.sink.Snap(1);
        f.hover.Folme(1.0f, 0.6f);
        f.press.Folme(0.99f, 0.15f);
    }
    A.thumb.Folme(0.6f, 0.346f);   // Switch ThumbPositionSpring
    A.thumbScale.Spec(0.6f, 987);   // Switch ThumbScaleSpring
    A.thumbScale.Snap(1);
    A.track.Spec(0.99f, 438.6f);    // Switch TrackColorSpring
    A.progress.Spec(1.0f, 50);      // Miuix 进度条没有动画，用 Material 3 ProgressAnimationSpec
    A.progress.eps = 0.0005f;
    A.areaAlpha.Spec(1.0f, 1600);   // M3 Expressive：默认效果弹簧
    A.areaShift.Spec(0.8f, 380);    // M3 Expressive：默认空间弹簧
    A.areaAlpha.Snap(1);
    A.areaShift.Snap(0);
    A.winAlpha.Snap(1);
    A.winShift.Snap(0);
}

static void SetSwitch(bool on, bool animate) {
    if (animate) { A.thumb.t = A.track.t = on ? 1.f : 0.f; }
    else { A.thumb.Snap(on ? 1.f : 0.f); A.track.Snap(on ? 1.f : 0.f); }
}

static void SetMode(Mode m) {
    if (m == A.mode) return;
    A.mode = m;
    A.areaAlpha.x = 0; A.areaAlpha.v = 0; A.areaAlpha.t = 1;
    A.areaShift.x = 1; A.areaShift.v = 0; A.areaShift.t = 0;
    if (m == Mode::Busy) A.progress.Snap(0);
}

static bool AnimStep() {
    double now = Now();
    float dt = (float)std::min(0.05, std::max(0.0, now - A.last));
    A.last = now;
    bool busy = false;
    for (int i = 0; i < HCount; i++) {
        Fx& f = A.fx[i];
        bool hov = A.hover == i;
        float ht = hov ? 1.f : 0.f;
        if (ht != f.hover.t) { if (hov) f.hover.Folme(1.0f, 0.6f); else f.hover.Folme(0.96f, 0.2f); f.hover.t = ht; }
        // 松开后按下遮罩再保持 200 毫秒才淡出（MiuixIndication.PRESS_RELEASE_HOLD_MS）
        bool hold = f.releaseAt >= 0 && now - f.releaseAt < 0.2;
        if (!hold) f.releaseAt = -1;
        float pt = (f.down || hold) ? 1.f : 0.f;
        if (pt != f.press.t) { if (pt > 0) f.press.Folme(0.99f, 0.15f); else f.press.Folme(0.99f, 0.30f); f.press.t = pt; }
        f.sink.t = f.down ? 0.94f : 1.f;
        f.hover.Step(dt); f.press.Step(dt); f.sink.Step(dt);
        busy |= !f.hover.Done() || !f.press.Done() || !f.sink.Done() || hold;
    }
    bool swHot = (A.hover == HSwitch || A.fx[HSwitch].down) && A.stagingAllowed && A.mode == Mode::Idle;
    A.thumbScale.t = swHot ? 1.127f : 1.f;
    for (Spring* s : {&A.thumb, &A.thumbScale, &A.track, &A.progress, &A.areaAlpha, &A.areaShift, &A.winAlpha, &A.winShift}) {
        s->Step(dt);
        busy |= !s->Done();
    }
    // 窗口出现：淡入并从下方滑入
    if (A.closeStart < 0 && (!A.winAlpha.Done() || !A.winShift.Done() || A.winAlpha.x < 1)) {
        SetLayeredWindowAttributes(A.hwnd, 0, (BYTE)(std::min(std::max(A.winAlpha.x, 0.f), 1.f) * 255), LWA_ALPHA);
        SetWindowPos(A.hwnd, NULL, A.baseX, A.baseY + (int)S(28 * A.winShift.x), 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
    }
    // 窗口关闭：200 毫秒减速淡出（Miuix 对话框退出：tween(200, DecelerateEasing(1.5))）
    if (A.closeStart >= 0) {
        float t = Decelerate((float)((now - A.closeStart) / 0.2), 1.5f);
        SetLayeredWindowAttributes(A.hwnd, 0, (BYTE)((1 - t) * 255), LWA_ALPHA);
        SetWindowPos(A.hwnd, NULL, A.baseX, A.baseY + (int)S(28 * t), 0, 0, SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE);
        if (now - A.closeStart >= 0.2) { DestroyWindow(A.hwnd); return false; }
        busy = true;
    }
    return busy;
}

static void Kick() {
    if (!A.hwnd) return;
    if (!A.animating) {
        A.animating = true;
        A.last = Now();
        SetTimer(A.hwnd, TIMER_ANIM, 10, NULL);
    }
    InvalidateRect(A.hwnd, NULL, FALSE);
}

static void CloseAnimated() {
    if (A.closeStart >= 0) return;
    RECT r;
    GetWindowRect(A.hwnd, &r);
    A.baseX = r.left; A.baseY = r.top;
    SetWindowLongW(A.hwnd, GWL_EXSTYLE, GetWindowLongW(A.hwnd, GWL_EXSTYLE) | WS_EX_LAYERED);
    SetLayeredWindowAttributes(A.hwnd, 0, 255, LWA_ALPHA);
    A.closeStart = Now();
    Kick();
}

// ---- 绘制工具 ----
static void RoundRect(GraphicsPath& p, const RectF& r, float rad) {
    float d = std::min(rad * 2, std::min(r.Width, r.Height));
    p.AddArc(r.X, r.Y, d, d, 180, 90);
    p.AddArc(r.X + r.Width - d, r.Y, d, d, 270, 90);
    p.AddArc(r.X + r.Width - d, r.Y + r.Height - d, d, d, 0, 90);
    p.AddArc(r.X, r.Y + r.Height - d, d, d, 90, 90);
    p.CloseFigure();
}

static void FillRound(Graphics& g, const RectF& r, float rad, ARGB c) {
    if ((c >> 24) == 0) return;
    GraphicsPath p;
    RoundRect(p, r, rad);
    SolidBrush b{Color(c)};
    g.FillPath(&b, &p);
}

static Font* GetFont(float px, int style = FontStyleRegular) {
    int key = (int)(px * 10) * 8 + style;
    auto& f = A.fonts[key];
    if (!f) {
        FontFamily fam(A.font.c_str());
        f.reset(new Font(&fam, S(px), style, UnitPixel));
    }
    return f.get();
}

static void Text(Graphics& g, const std::wstring& t, float px, const RectF& r, ARGB col, StringAlignment h = StringAlignmentNear,
                 StringAlignment v = StringAlignmentCenter, int style = FontStyleRegular, StringTrimming trim = StringTrimmingEllipsisCharacter,
                 bool wrap = false) {
    StringFormat sf;
    sf.SetAlignment(h);
    sf.SetLineAlignment(v);
    sf.SetTrimming(trim);
    if (!wrap) sf.SetFormatFlags(StringFormatFlagsNoWrap);
    SolidBrush b{Color(col)};
    g.DrawString(t.c_str(), -1, GetFont(px, style), r, &sf, &b);
}

static float TextWidth(Graphics& g, const std::wstring& t, float px, int style = FontStyleRegular) {
    RectF out;
    StringFormat sf;
    sf.SetFormatFlags(StringFormatFlagsNoWrap);
    g.MeasureString(t.c_str(), -1, GetFont(px, style), PointF(0, 0), &sf, &out);
    return out.Width + S(4);
}

static ARGB Mix(ARGB a, ARGB b, float t) {
    t = std::min(std::max(t, 0.f), 1.f);
    auto ch = [&](int sh) { return (ARGB)((float)((a >> sh) & 255) * (1 - t) + (float)((b >> sh) & 255) * t + 0.5f) << sh; };
    return ch(24) | ch(16) | ch(8) | ch(0);
}

static ARGB WithAlpha(ARGB c, float a) {
    a = std::min(std::max(a, 0.f), 1.f);
    return ((ARGB)(a * 255 + 0.5f) << 24) | (c & 0xFFFFFF);
}

// ---- 状态 ----
static bool CanInstall() { return A.det.state != GameState::NotFound && A.mode == Mode::Idle; }
static bool CanUninstall() {
    return A.mode == Mode::Idle && A.det.state != GameState::NotFound &&
           (A.det.state == GameState::Current || A.det.state == GameState::Other || A.det.backups);
}

static void Refresh(bool animate = false) {
    A.det = DetectGame(A.dir, A.pkg.man);
    A.staticDirty = true;
    if (A.stagingAllowed && A.det.state != GameState::NotFound && A.det.state != GameState::Original && A.det.backups)
        A.staging = A.det.staging;
    SetSwitch(A.staging, animate);
    Kick();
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

// 以 r 的中心为原点缩放，scale 按 Miuix SinkFeedback 的尺寸系数换算
static void SinkBegin(Graphics& g, Matrix& saved, Hit id, const RectF& r) {
    g.GetTransform(&saved);
    float ratio = std::max(1.f, std::max(r.Width, r.Height) / S(160));
    float strength = 2.f / (1.f + ratio);
    float sc = 1 + (A.fx[id].sink.x - 1) * strength;
    if (fabsf(sc - 1) < 0.0005f) return;
    float cx = r.X + r.Width / 2, cy = r.Y + r.Height / 2;
    g.TranslateTransform(cx, cy);
    g.ScaleTransform(sc, sc);
    g.TranslateTransform(-cx, -cy);
}

// 悬停和按下遮罩（MiuixIndication）：浅色底用 8% / 20÷255，深色底用 6% / 36÷255
static ARGB Overlay(Hit id, bool darkBg) {
    float hover = darkBg ? 0.06f : 0.08f, press = darkBg ? 36.f / 255 : 20.f / 255;
    float a = hover * A.fx[id].hover.x + press * A.fx[id].press.x;
    return WithAlpha(darkBg ? 0xFFFFFF : 0x000000, a);
}

static void Button(Graphics& g, Hit id, const RectF& r, const std::wstring& label, bool primary, bool enabled) {
    A.rc[id] = r;
    Matrix saved;
    SinkBegin(g, saved, id, r);
    ARGB bg, fg;
    if (primary) { bg = enabled ? kPrimary : kPrimaryDisabled; fg = enabled ? 0xFFFFFFFF : kOnPrimaryDisabled; }
    else { bg = enabled ? kSecondary : kSecondaryDisabled; fg = enabled ? kOnSecondary : kOnSecondaryDisabled; }
    FillRound(g, r, S(16), bg);
    FillRound(g, r, S(16), Overlay(id, true));
    Text(g, label, 16, r, fg, StringAlignmentCenter, StringAlignmentCenter, primary ? FontStyleBold : FontStyleRegular, StringTrimmingNone);
    g.SetTransform(&saved);
}

static void Link(Graphics& g, Hit id, float x, float y, const std::wstring& t, ARGB col, bool alignRight) {
    // 按字形实际宽度排版，下划线才和文字对齐（默认排版两侧各留了空白）
    StringFormat sf(StringFormat::GenericTypographic());
    sf.SetFormatFlags(sf.GetFormatFlags() | StringFormatFlagsNoWrap);
    sf.SetLineAlignment(StringAlignmentCenter);
    Font* f = GetFont(13, FontStyleRegular);
    RectF m;
    g.MeasureString(t.c_str(), -1, f, PointF(0, 0), &sf, &m);
    float tw = m.Width;
    if (alignRight) x -= S(4);
    float tx = alignRight ? x - tw : x + S(4);
    A.rc[id] = RectF(tx - S(4), y, tw + S(8), S(22));
    float h = std::max(A.fx[id].hover.x, A.fx[id].press.x);
    ARGB c = Mix(col, 0xFFFFFFFF, 0.4f * h);
    SolidBrush b{Color(c)};
    g.DrawString(t.c_str(), -1, f, RectF(tx, y, tw + S(2), S(22)), &sf, &b);
    if (h > 0.01f) {
        Pen p(Color(WithAlpha(c, h * ((c >> 24) / 255.f))), S(1));
        g.DrawLine(&p, tx, y + S(22) - S(3), tx + tw * h, y + S(22) - S(3));
    }
}

static void PaintArea(Graphics& g, float ay) {
    if (A.mode == Mode::Idle) {
        bool cur = A.det.state == GameState::Current || A.det.state == GameState::Other;
        Button(g, HUninstall, R(24, ay, 200, 52), L"卸载汉化", false, CanUninstall());
        Button(g, HInstall, R(236, ay, W - 260, 52), cur ? L"重新安装汉化" : L"安装汉化", true, CanInstall());
    } else if (A.mode == Mode::Busy) {
        Text(g, A.step, 14, R(28, ay, W - 140, 24), kText80);
        wchar_t p[16];
        swprintf(p, 16, L"%d%%", (int)(A.progress.x * 100 + 0.5f));
        Text(g, p, 14, R(W - 128, ay, 100, 24), kPrimary, StringAlignmentFar);
        RectF bar = R(28, ay + 34, W - 56, 6);
        FillRound(g, bar, S(3), kProgressTrack);
        float pv = std::min(std::max(A.progress.x, 0.f), 1.f);
        if (pv > 0.001f) FillRound(g, RectF(bar.X, bar.Y, std::max(bar.Height, bar.Width * pv), bar.Height), S(3), kPrimary);
    } else {
        Text(g, A.result, 14, R(28, ay - 6, W - 56 - 140, 64), A.resultOk ? kText80 : kDanger, StringAlignmentNear, StringAlignmentCenter,
             FontStyleRegular, StringTrimmingEllipsisCharacter, true);
        Button(g, HOk, R(W - 24 - 124, ay, 124, 52), L"好的", true, true);
    }
}

static void SetupGraphics(Graphics& g) {
    g.SetSmoothingMode(SmoothingModeAntiAlias);
    g.SetPixelOffsetMode(PixelOffsetModeHalf);
    g.SetTextRenderingHint(TextRenderingHintAntiAliasGridFit);
}

static RectF Card1() { return R(24, 310, W - 48, 78); }

// 不随动效变化的部分画一次缓存起来，每帧只重画会动的部分
static void PaintStatic(Graphics& g, int cw) {
    g.Clear(Color(kBackground));
    Text(g, L"《幽魂之境》简体中文汉化补丁", 13, R(28, 8, 300, 30), kSmallTitle);

    // 标志：透明底的原图直接贴在背景上
    if (A.logo) {
        float lh = S(200), lw = lh * A.logo->GetWidth() / A.logo->GetHeight();
        PrepareLogo((int)(lw + 0.5f), (int)(lh + 0.5f));
        g.DrawImage(A.logoScaled.get(), (REAL)(int)((cw - lw) / 2), (REAL)(int)S(40));
    }
    Text(g, A.pkg.man.label, 13, R(24, 244, W - 48, 24), kSummary, StringAlignmentCenter, StringAlignmentCenter, FontStyleRegular, StringTrimmingNone);

    // 游戏目录
    Text(g, L"游戏目录", 13, R(36, 284, 300, 24), kSmallTitle);
    RectF c1 = Card1();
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
    Text(g, L"选项", 13, R(36, 400, 300, 24), kSmallTitle);
}

static void EnsureFrame(int cw, int ch) {
    if (A.frameBmp && A.frameW == cw && A.frameH == ch) return;
    A.frame.reset();
    if (A.frameBmp) { DeleteObject(A.frameBmp); A.frameBmp = NULL; }
    if (!A.frameDc) A.frameDc = CreateCompatibleDC(NULL);
    BITMAPINFO bi = {};
    bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth = cw;
    bi.bmiHeader.biHeight = -ch;
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    void* bits = nullptr;
    A.frameBmp = CreateDIBSection(NULL, &bi, DIB_RGB_COLORS, &bits, NULL, 0);
    SelectObject(A.frameDc, A.frameBmp);
    A.frame.reset(new Bitmap(cw, ch, cw * 4, PixelFormat32bppPARGB, (BYTE*)bits));
    A.frameW = cw; A.frameH = ch;
    A.staticDirty = true;
}

static void Paint(HDC hdc) {
    RECT cr;
    GetClientRect(A.hwnd, &cr);
    int cw = cr.right, ch = cr.bottom;
    if (cw <= 0 || ch <= 0) return;
    EnsureFrame(cw, ch);
    if (A.staticDirty || !A.stat) {
        if (!A.stat || (int)A.stat->GetWidth() != cw || (int)A.stat->GetHeight() != ch) A.stat.reset(new Bitmap(cw, ch, PixelFormat32bppPARGB));
        Graphics sg(A.stat.get());
        SetupGraphics(sg);
        PaintStatic(sg, cw);
        A.staticDirty = false;
    }
    {
        Graphics g(A.frame.get());
        SetupGraphics(g);
        g.SetCompositingMode(CompositingModeSourceCopy);
        g.DrawImage(A.stat.get(), 0, 0, cw, ch);
        g.SetCompositingMode(CompositingModeSourceOver);
        for (auto& r : A.rc) r = RectF();

        // 标题栏按钮
        for (Hit id : {HMin, HClose}) {
            RectF r = id == HClose ? R(W - 50, 6, 36, 34) : R(W - 90, 6, 36, 34);
            A.rc[id] = r;
            FillRound(g, r, S(10), Overlay(id, true));
            Pen p(Color(kOnSecondary), S(1.3f));
            float cx = r.X + r.Width / 2, cy = r.Y + r.Height / 2, k = S(5.5f);
            if (id == HClose) { g.DrawLine(&p, cx - k, cy - k, cx + k, cy + k); g.DrawLine(&p, cx - k, cy + k, cx + k, cy - k); }
            else g.DrawLine(&p, cx - k, cy, cx + k, cy);
        }

        RectF c1 = Card1();
        Button(g, HChange, RectF(c1.X + c1.Width - S(20 + 84), c1.Y + S(19), S(84), S(40)), L"更改", false, A.mode == Mode::Idle);

        // 选项：整张卡片可点，按下时整体下沉
        RectF c2 = R(24, 426, W - 48, 78);
        A.rc[HSwitch] = c2;
        {
            Matrix saved;
            SinkBegin(g, saved, HSwitch, c2);
            FillRound(g, c2, S(16), kCard);
            FillRound(g, c2, S(16), Overlay(HSwitch, true));
            bool swOn = A.stagingAllowed && A.mode == Mode::Idle;
            Text(g, L"使用 DOSBox Staging", 16, RectF(c2.X + S(20), c2.Y + S(13), c2.Width - S(100), S(26)), swOn ? kText : kDisabledTitle);
            Text(g, A.stagingAllowed ? L"无边框全屏，画面更清晰，F6 切换分辨率；关闭则用 Steam 自带的 DOSBox 0.74"
                                     : L"需要 64 位 Windows 8 或更新版本，本机将使用 Steam 自带的 DOSBox 0.74",
                 13, RectF(c2.X + S(20), c2.Y + S(40), c2.Width - S(110), S(22)), kSummary);
            RectF tr(c2.X + c2.Width - S(20 + 49), c2.Y + (c2.Height - S(28)) / 2, S(49), S(28));
            ARGB on = swOn ? kPrimary : kPrimaryDisabled, off = swOn ? kTrackOff : kTrackOffDisabled;
            FillRound(g, tr, S(14), Mix(off, on, A.track.x));
            SolidBrush th{Color(swOn ? 0xFFFFFFFF : Mix(kThumbOffDisabled, kOnPrimaryDisabled, A.track.x))};
            float d = S(20) * A.thumbScale.x;
            float cx = tr.X + S(4 + 10) + S(21) * A.thumb.x, cy = tr.Y + tr.Height / 2;
            g.FillEllipse(&th, RectF(cx - d / 2, cy - d / 2, d, d));
            g.SetTransform(&saved);
        }

        // 操作区：切换时淡入并上移到位（点击区域按最终位置）
        float ay = 524;
        if (A.areaAlpha.x >= 0.999f && fabsf(A.areaShift.x) < 0.001f) {
            PaintArea(g, ay);
        } else {
            int top = (int)S(ay - 14), hh = (int)S(80);
            if (!A.area || (int)A.area->GetWidth() != cw || (int)A.area->GetHeight() != hh) A.area.reset(new Bitmap(cw, hh, PixelFormat32bppPARGB));
            {
                Graphics ag(A.area.get());
                SetupGraphics(ag);
                ag.Clear(Color(0));
                ag.TranslateTransform(0, (REAL)-top);
                PaintArea(ag, ay);
            }
            float a = std::min(std::max(A.areaAlpha.x, 0.f), 1.f);
            ColorMatrix cm = {{{1, 0, 0, 0, 0}, {0, 1, 0, 0, 0}, {0, 0, 1, 0, 0}, {0, 0, 0, a, 0}, {0, 0, 0, 0, 1}}};
            ImageAttributes ia;
            ia.SetColorMatrix(&cm);
            float dy = S(16) * A.areaShift.x;
            g.DrawImage(A.area.get(), RectF(0, top + dy, (REAL)cw, (REAL)hh), 0, 0, (REAL)cw, (REAL)hh, UnitPixel, &ia);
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
        g.Flush(FlushIntentionSync);
    }
    GdiFlush();
    BitBlt(hdc, 0, 0, cw, ch, A.frameDc, 0, 0, SRCCOPY);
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
        if (ShellExecuteExW(&se)) { CloseAnimated(); return; }
        SetMode(Mode::Done);
        A.resultOk = false;
        A.result = L"游戏目录需要管理员权限才能写入，请允许安装器以管理员身份运行。";
        Kick();
        return;
    }
    SetMode(Mode::Busy);
    A.lastInstall = install;
    A.pct = 0;
    A.step = install ? L"正在准备安装…" : L"正在准备卸载…";
    Kick();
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
    else { delete job; SetMode(Mode::Idle); Kick(); }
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
        Refresh(true);
    }
}

static void ShowText(const wchar_t* title, const std::wstring& t) {
    MessageBoxW(A.hwnd, t.empty() ? L"（无）" : t.c_str(), title, MB_OK | MB_ICONINFORMATION);
}

static void Click(Hit h) {
    switch (h) {
    case HClose: if (A.mode != Mode::Busy) CloseAnimated(); break;
    case HMin: ShowWindow(A.hwnd, SW_MINIMIZE); break;
    case HChange: if (A.mode == Mode::Idle) ChooseDir(); break;
    case HSwitch:
        if (A.mode == Mode::Idle && A.stagingAllowed) { A.staging = !A.staging; SetSwitch(A.staging, true); }
        break;
    case HInstall: Start(true); break;
    case HUninstall: Start(false); break;
    case HOk: SetMode(Mode::Idle); Refresh(true); break;
    case HBlog: ShellExecuteW(A.hwnd, L"open", kBlog, NULL, NULL, SW_SHOWNORMAL); break;
    case HGuide: ShowText(L"使用说明", A.pkg.man.guide); break;
    case HNotice: ShowText(L"第三方软件授权", A.pkg.man.notice); break;
    default: break;
    }
    Kick();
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
        if (id == HNone && pt.y < S(272)) return HTCAPTION;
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
        if (id != A.hover) { A.hover = id; Kick(); }
        return 0;
    }
    case WM_MOUSELEAVE:
        A.tracking = false;
        if (A.hover != HNone) { A.hover = HNone; Kick(); }
        return 0;
    case WM_SETCURSOR:
        if (LOWORD(lp) == HTCLIENT && A.hover != HNone) { SetCursor(LoadCursor(NULL, IDC_HAND)); return TRUE; }
        break;
    case WM_LBUTTONDOWN: {
        Hit id = HitTest(GET_X_LPARAM(lp), GET_Y_LPARAM(lp));
        if (Clickable(id)) { A.pressed = id; A.fx[id].down = true; SetCapture(h); Kick(); }
        return 0;
    }
    case WM_LBUTTONUP: {
        Hit was = A.pressed;
        A.pressed = HNone;
        if (was != HNone) { A.fx[was].down = false; A.fx[was].releaseAt = Now(); }
        if (GetCapture() == h) ReleaseCapture();
        Hit id = HitTest(GET_X_LPARAM(lp), GET_Y_LPARAM(lp));
        if (was != HNone && id == was && Clickable(id)) Click(id);
        Kick();
        return 0;
    }
    case WM_KEYDOWN:
        if (wp == VK_ESCAPE && A.mode != Mode::Busy) CloseAnimated();
        else if (wp == VK_RETURN) {
            if (A.mode == Mode::Done) Click(HOk);
            else if (A.mode == Mode::Idle && CanInstall()) Click(HInstall);
        }
        return 0;
    case WM_TIMER:
        if (wp == TIMER_ANIM) {
            bool more = AnimStep();
            if (!IsWindow(h)) return 0;
            if (!more) {
                KillTimer(h, TIMER_ANIM);
                A.animating = false;
                // 动画结束后去掉分层窗口，避免拖动和重绘变慢
                if (A.closeStart < 0 && (GetWindowLongW(h, GWL_EXSTYLE) & WS_EX_LAYERED))
                    SetWindowLongW(h, GWL_EXSTYLE, GetWindowLongW(h, GWL_EXSTYLE) & ~WS_EX_LAYERED);
            }
            InvalidateRect(h, NULL, FALSE);
        }
        return 0;
    case WM_APP_PROGRESS: {
        std::unique_ptr<Msg> msg((Msg*)lp);
        A.pct = std::max(A.pct, msg->pct);
        A.step = msg->text;
        A.progress.t = A.pct / 100.f;
        Kick();
        return 0;
    }
    case WM_APP_DONE: {
        std::unique_ptr<Msg> msg((Msg*)lp);
        SetMode(Mode::Done);
        A.resultOk = msg->ok;
        A.result = msg->ok ? msg->text : L"没有完成：" + msg->text;
        A.det = DetectGame(A.dir, A.pkg.man);
        A.staticDirty = true;
        FlashWindow(h, TRUE);
        if (msg->ok && A.lastInstall) {
            // 装好后打开游戏目录里的使用说明，里面有详细的按键说明
            std::wstring readme = JoinPath(JoinPath(NormalizeGameDir(A.dir), L"zh-CN-docs"), L"使用说明.txt");
            if (PathExists(readme)) ShellExecuteW(h, L"open", readme.c_str(), NULL, NULL, SW_SHOWNORMAL);
        }
        Kick();
        return 0;
    }
    case WM_APP_AUTORUN:
        Start(A.autorun == L"install");
        return 0;
    case WM_CLOSE:
        if (A.mode == Mode::Busy) { MessageBeep(MB_ICONWARNING); return 0; }
        if (A.closeStart < 0) { CloseAnimated(); return 0; }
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
    BOOL dark = TRUE;  // DWMWA_USE_IMMERSIVE_DARK_MODE = 20：窗口边框用深色
    if (fn) fn(h, 20, &dark, sizeof(dark));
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
    InitAnim();
    // 窗口出现：从下方 28dp 滑入并淡入（Miuix 底部对话框进入：folmeSpring(0.82, 0.3)）
    A.baseX = x; A.baseY = y;
    A.winAlpha.Folme(0.82f, 0.3f); A.winAlpha.x = 0; A.winAlpha.t = 1;
    A.winShift.Folme(0.82f, 0.3f); A.winShift.x = 1; A.winShift.t = 0;
    A.hwnd = CreateWindowExW(WS_EX_APPWINDOW | WS_EX_LAYERED, wc.lpszClassName, L"《幽魂之境》简体中文汉化补丁", WS_POPUP | WS_SYSMENU | WS_MINIMIZEBOX,
                             x, y + (int)S(28), ww, wh, NULL, NULL, inst, NULL);
    SetLayeredWindowAttributes(A.hwnd, 0, 0, LWA_ALPHA);
    TryRoundCorners(A.hwnd);
    Refresh();
    if (args.nostaging) { A.staging = false; SetSwitch(false, false); }
    ShowWindow(A.hwnd, show);
    UpdateWindow(A.hwnd);
    Kick();
    if (!A.autorun.empty()) PostMessageW(A.hwnd, WM_APP_AUTORUN, 0, 0);

    MSG msg;
    while (GetMessageW(&msg, NULL, 0, 0) > 0) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    A.logoScaled.reset();
    A.stat.reset();
    A.frame.reset();
    A.area.reset();
    A.fonts.clear();
    delete A.logo;
    if (A.logoStream) A.logoStream->Release();
    GdiplusShutdown(gdiTok);
    CoUninitialize();
    return 0;
}

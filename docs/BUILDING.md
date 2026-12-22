# 构建与打包

## 准备

- Python 3.15.2，依赖见 `requirements.txt`。绘制图片的几步用单独的环境 `work/img-venv`，依赖见 `requirements-images.txt`
- 刚克隆的仓库里没有英文原文，先放好 `orig/`，再运行 `python tools/sources.py import orig` 生成完整的译文数据
- `orig/`：Steam 版的原始 `ROTH.EXE`、`DBASE100.DAT`、`DBASE300.DAT`、`DBASE400.DAT`
- `orig/M/`：原始 `DEMO.DAS`、`DEMO1.DAS`、`DEMO4.DAS`
- `third_party/GameHanFont-12px/`：正文字库
- `third_party/page-fonts/`：`longcang`、`mashanzheng`、`notoserifsc`、`notosanssc`，各含字体和 `OFL.txt`
- `third_party/dosbox-staging/dosbox-staging-v0.83.1/`：官方发布包解压，缺少时打包会跳过 DOSBox

原始文件和字体的大小、SHA-256 都在 `inputs.json`，下面第一步会核对。视频要读原版，装过补丁的先卸载。

## 步骤

在项目根目录依次运行，检查类的命令最后一行应为 `PASS`。

1. 核对输入、译文格式、标点、术语和图片清单

```powershell
python tools/check_project.py
```

2. 绘制文档页、物品特写、关卡贴图和视频

```powershell
work/img-venv/Scripts/python tools/page_render.py orig/DBASE300.DAT locales/zh-CN/pages/pages.json third_party/page-fonts work/pages_cn
```

```powershell
work/img-venv/Scripts/python tools/closeups.py orig/DBASE300.DAT locales/zh-CN/closeups/closeups.json third_party/page-fonts work/closeups
```

```powershell
work/img-venv/Scripts/python tools/textures.py orig/M locales/zh-CN/textures/textures.json third_party/page-fonts third_party/GameHanFont-12px/GameHanFont-12px.bdf work/textures
```

```powershell
work/img-venv/Scripts/python tools/film_text.py "<游戏目录>/DATA/GDV" locales/zh-CN/films/films.json third_party/page-fonts work/films
```

3. 生成游戏文件并读回核对

```powershell
python tools/build.py --orig orig --catalog locales/zh-CN/catalog.json --font third_party/GameHanFont-12px/GameHanFont-12px.bdf --pages work/pages_cn --closeups work/closeups --out work/build18
```

```powershell
python tools/verify.py --orig orig --catalog locales/zh-CN/catalog.json --build work/build18 --pages work/pages_cn --closeups work/closeups
```

```powershell
python tools/subtitle_check.py work/build18/ROTH.EXE locales/zh-CN/catalog.json
```

字幕时间：语音识别结果放在 `work/asr-words`，每段视频一个 JSON，记录每个词的起止秒数。识别用 faster-whisper 的 small.en 模型，需要 Python 3.12。

```powershell
python tools/subtitle_timing.py orig locales/zh-CN/catalog.json work/asr-words
```

识别结果更新后，`subtitle_fit.py` 重新生成原版字幕的校正，`retime_cues.py` 重新对齐新增的字幕：

```powershell
python tools/subtitle_fit.py orig locales/zh-CN/catalog.json work/asr-words locales/zh-CN/subtitle_timing.json
```

```powershell
python tools/retime_cues.py locales/zh-CN/added/MOVIE.json work/asr-words/MOVIE.json
```

```powershell
python tools/film_check.py orig/ROTH.EXE "<游戏目录>/DATA/GDV" work/films
```

4. 打包

```powershell
python tools/package.py work/build18 work/films work/textures build/ROTH-CN-test18 "测试版 18（修正过场字幕时间）"
```

5. 生成安装器

```powershell
python tools/make_installer.py build/ROTH-CN-test18 build/《幽魂之境》简体中文汉化补丁公测版.exe 公测版
```

最后一个参数是界面和说明里显示的版本名，省略时沿用补丁目录里的名字。需要 Visual Studio 2022 生成工具（C++ 桌面开发）和 Pillow。安装器源码在 `installer/gui/`：原生 Win32 加 GDI+，编译成 32 位程序并静态链接运行库；补丁数据用系统自带的 `makecab` 以 LZX 压缩成 cab 附在 exe 末尾，安装时用系统的 `cabinet.dll` 解压到临时目录。只用 Windows 7 就有的系统组件，不需要 .NET 或 VC 运行库。安装和卸载逻辑与 `installer/install.ps1` 一一对应，备份格式相同，两者可以互相接手。调试界面时设置环境变量 `ROTH_REUSE_CAB=1` 可以跳过重新压缩。

安装器也能不显示界面运行，供自动测试用：

```powershell
.\《幽魂之境》简体中文汉化补丁公测版.exe /silent /run install /dir "<游戏目录>" /log result.txt
```

`/run` 可以是 `install` 或 `uninstall`，加 `/nostaging` 不装 DOSBox Staging。退出码 0 表示成功，结果说明写在 `/log` 指定的文件里。

改了译文或排版后要重跑对应的绘制步骤，`build.py` 只检查图片是否齐全，不会发现图片过期。文档页和贴图可以在命令末尾加编号只画那几张，预览图里依次是原图、去字底图和中文版。贴图只画一部分时不会更新补丁数据，打包前要完整跑一次。视频可以在末尾加名字只重画那几段，如 `ECREDITS`，补丁数据会一起更新。

## 改译文

改完运行 `python tools/sources.py export`，更新仓库里不带英文原文的 `translations/`。

- 文本和字幕：`locales/zh-CN/catalog.json`
- 图片文字：`locales/zh-CN/` 下的 `pages`、`closeups`、`textures`、`films`，换行即分段
- 图片的排版、字体和擦除范围：`tools/` 下对应的绘制脚本，文档页在 `page_layout.py`
- 新加的字幕：`locales/zh-CN/added/`
- 术语和风格：`locales/zh-CN/glossary.json`、`locales/zh-CN/STYLE.md`

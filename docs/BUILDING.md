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
python tools/build.py --orig orig --catalog locales/zh-CN/catalog.json --font third_party/GameHanFont-12px/GameHanFont-12px.bdf --pages work/pages_cn --closeups work/closeups --out work/build16
```

```powershell
python tools/verify.py --orig orig --catalog locales/zh-CN/catalog.json --build work/build16 --pages work/pages_cn --closeups work/closeups
```

```powershell
python tools/subtitle_check.py work/build16/ROTH.EXE locales/zh-CN/catalog.json
```

```powershell
python tools/film_check.py orig/ROTH.EXE "<游戏目录>/DATA/GDV" work/films
```

4. 打包

```powershell
python tools/package.py work/build16 work/films work/textures build/ROTH-CN-test16 "测试版 16（修正菜单行距与画面模式提示）"
```

改了译文或排版后要重跑对应的绘制步骤，`build.py` 只检查图片是否齐全，不会发现图片过期。文档页和贴图可以在命令末尾加编号只画那几张，预览图里依次是原图、去字底图和中文版。贴图只画一部分时不会更新补丁数据，打包前要完整跑一次。视频可以在末尾加名字只重画那几段，如 `ECREDITS`，补丁数据会一起更新。

## 改译文

改完运行 `python tools/sources.py export`，更新仓库里不带英文原文的 `translations/`。

- 文本和字幕：`locales/zh-CN/catalog.json`
- 图片文字：`locales/zh-CN/` 下的 `pages`、`closeups`、`textures`、`films`，换行即分段
- 图片的排版、字体和擦除范围：`tools/` 下对应的绘制脚本，文档页在 `page_layout.py`
- 新加的字幕：`locales/zh-CN/added/`
- 术语和风格：`locales/zh-CN/glossary.json`、`locales/zh-CN/STYLE.md`

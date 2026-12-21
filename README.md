# 《幽魂之境》简体中文补丁

1996 年的 DOS 游戏 *Realms of the Haunting* 的非官方简体中文补丁，针对 Steam 版制作。

当前是测试版 15：界面、对白、物品说明、过场字幕、文档页、地图、墙面文字和过场视频里的文字都已译成中文，译文对照原文校对过一遍，离线检查通过，**还没有完整通关测试**。

## 安装

需要 Steam 版游戏，文件未经其他补丁修改。安装脚本会逐个核对，不符就停下，不动任何文件。

1. 退出游戏，解压 `ROTH-CN-test15.zip`
2. 右键 `安装汉化.bat`，选择“以管理员身份运行”
3. 照常从 Steam 启动

装过旧测试版的可以直接覆盖安装。游戏不在 Steam 默认目录时，用管理员身份的 PowerShell 在解压目录里运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1 -GameDir "D:\SteamLibrary\steamapps\common\Realms of the Haunting"
```

存档不会被改动，不过旧存档配合新版本的表现还没有专门测过，重要存档请先备份。

## 卸载

右键 `卸载汉化.bat`，选择“以管理员身份运行”，所有文件还原成英文原版。安装或卸载中途断开时，重新运行一次即可。

## 改了什么

| 文件 | 内容 |
|---|---|
| `ROTH\ROTH.EXE` | 中文显示和排版，12 像素点阵字库，WASD 移动（A/D 平移，Q/E 转身，空格跳跃，C 下蹲，Tab 开关物品栏），`[` 调暗、`]` 调亮 |
| `ROTH\DBASE400.DAT`、`ROTH\DBASE100.DAT` | 全部文本和过场字幕，给幕后花絮新加了一条中文字幕 |
| `DATA\DBASE300.DAT` | 末尾追加 49 张重绘的中文文档页和 4 段物品特写，原有内容不变 |
| `ROTH\M\` | 三个贴图文件里带文字的墙面、门、招牌、剪报和地图 |
| `DATA\GDV\` | 章节标题、开场引言、演职员职务、扑克牌手写字、病房门牌和片尾名单重绘成中文，声音和其余画面不变 |
| `DOSBOX\`、`dosboxROTH.conf` | 换成 DOSBox Staging，无边框全屏，Alt+Enter 切换窗口 |

## 画面分辨率

按 F6 依次切换，屏幕上会显示当前的一种。数值越大，3D 画面越清晰，需要的模拟性能也越高，推荐 640x480，卡顿时往小调。两种 320x200 画面一样粗，只是旧显卡的输出方式不同。“VESA 兼容模式”画面与 VESA 模式相同，只在显卡不支持前者时出现。

## 仍是英文的部分

- 认不清的潦草旁注和涂鸦、签名，以及游戏标志
- 片头、片尾和幕后花絮里的真实人名、公司名，职务和角色名已译

## 反馈问题

请附上补丁版本、所在场景、复现步骤和截图，卡死时说明最后做了什么操作。

## 参与制作

- [构建与打包](docs/BUILDING.md)
- [技术说明](docs/TECHNICAL.md)
- [图片文字](docs/image-text.md)
- [已知问题](docs/KNOWN_ISSUES.md)
- [测试记录](docs/ACCEPTANCE.md)
- [名词表](docs/GLOSSARY.md)
- [中文攻略](docs/walkthrough/WALKTHROUGH.md)（[PDF](docs/walkthrough/幽魂之境中文攻略.pdf)）
- [译文风格](locales/zh-CN/STYLE.md)
- [进度与待办](docs/PROGRESS.md)

## 授权

工具和文档用 [MIT](LICENSE)，译文用 [CC BY-SA 4.0](LICENSE-translations.md)。游戏原文、图像和程序的权利属于原权利人，本补丁需要自备正版游戏。字体和模拟器的来源见[来源与许可](LICENSING.md)。

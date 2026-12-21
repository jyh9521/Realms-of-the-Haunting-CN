"""Assemble an installable package from a build payload.

python tools/package.py <payload dir> <film dir> <texture dir> <package dir> <label>
"""
import hashlib
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ('ROTH.EXE', 'DBASE100.DAT', 'DBASE400.DAT', 'DBASE300.ADD')
PAGE_FONTS = ('longcang', 'mashanzheng', 'notoserifsc', 'notosanssc')

BAT = r'''@echo off
chcp 65001 >nul
net session >nul 2>&1
if errorlevel 1 (
  echo 请右键此文件，选择“以管理员身份运行”。
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" {args}
pause
'''


DOSBOX_DIR = 'dosbox-staging-v0.83.1'
THIRD_PARTY = '''本补丁附带以下第三方软件，均按其原授权再分发：

1. DOSBox Staging v0.83.1（Windows x64 官方发布包，去掉了调试版主程序，其余未修改）
   授权：GNU GPL 2.0 或更高版本，见 payload\\dosbox-staging\\LICENSE.txt 及 doc\\licenses\\
   对应源代码：https://github.com/dosbox-staging/dosbox-staging/tree/v0.83.1
   官方发布包：https://github.com/dosbox-staging/dosbox-staging/releases/tag/v0.83.1

2. GameHanFont 12px（kiler398/GameHanFont）
   授权：SIL Open Font License 1.1，见 font-license\\
   字形已转换并嵌入补丁后的 ROTH.EXE。

3. 文档页、物品特写、关卡贴图和过场视频使用的字体（只用来绘制图片，补丁不附带字体文件）
   龙藏体 Long Cang：https://github.com/google/fonts/tree/main/ofl/longcang
   马善政楷书 Ma Shan Zheng：https://github.com/google/fonts/tree/main/ofl/mashanzheng
   思源宋体 Noto Serif SC：https://github.com/google/fonts/tree/main/ofl/notoserifsc
   思源黑体 Noto Sans SC：https://github.com/google/fonts/tree/main/ofl/notosanssc
   授权：SIL Open Font License 1.1，见 font-license\\pages\\
'''

GUIDE = '''《幽魂之境》简体中文补丁 {label}

安装：先退出游戏，右键“安装汉化.bat”，选择“以管理员身份运行”，完成后照常从 Steam 启动。
      装过旧测试版的可以直接覆盖安装。
卸载：右键“卸载汉化.bat”，选择“以管理员身份运行”，所有文件还原成英文原版。
      安装或卸载中途断开时，重新运行一次即可。

游戏不在 Steam 默认目录时，用管理员身份的 PowerShell 在本目录运行：
  powershell -ExecutionPolicy Bypass -File .\\install.ps1 -GameDir "游戏安装目录"

按键：W/S 前进后退，A/D 左右平移，Q/E 左右转身，空格跳跃，C 下蹲，
      Tab 或 I 打开和关闭物品栏，
      [ 调暗画面，] 调亮画面，F6 切换画面分辨率，Alt+Enter 切换全屏和窗口。

画面分辨率（F6）：每按一次换一种，屏幕上会显示当前是哪一种。
  数值越大，3D 画面越清晰，需要的模拟性能也越高。推荐 640x480，觉得卡顿就往小调。
  320x200（VGA 和 Mode-X 两种）画面一样粗，只是旧显卡的输出方式不同，现在没有必要用。
  400x300 到 800x600 是 VESA 模式；“VESA 兼容模式”画面相同，只在显卡不支持前一种时出现。

这是公测版，开头部分已在游戏里实际测试，其余内容做过离线检查，还没有完整通关测试，重要存档请先备份。
欢迎反馈问题，请附上补丁版本、所在场景、复现步骤和截图。
'''


def main(src, films, textures, dst, label):
    if os.path.exists(dst):
        shutil.rmtree(dst)
    os.makedirs(os.path.join(dst, 'payload'))
    rep = json.load(open(os.path.join(src, 'build-report.json'), encoding='utf-8'))
    outs = {}
    for f in FILES:
        shutil.copy2(os.path.join(src, f), os.path.join(dst, 'payload', f))
        outs[f] = hashlib.sha256(open(os.path.join(dst, 'payload', f), 'rb').read()).hexdigest()
        assert outs[f] == rep['outputs'][f]
    shutil.copytree(os.path.join(films, 'patch'), os.path.join(dst, 'payload', 'gdv'),
                    ignore=shutil.ignore_patterns('*.json'))
    entries = json.load(open(os.path.join(films, 'patch', 'patch.json'), encoding='utf-8'))
    for e in entries:
        out = os.path.join(dst, 'payload', 'gdv', e['name'])
        assert hashlib.sha256(open(out, 'rb').read()).hexdigest() == e['patch_sha256']
    assert len(entries) == len(os.listdir(os.path.join(dst, 'payload', 'gdv')))
    das = json.load(open(os.path.join(textures, 'das.json'), encoding='utf-8'))
    os.makedirs(os.path.join(dst, 'payload', 'das'))
    for d in das:
        d['ranges'] = [v for r in d['ranges'] for v in r]
        out = os.path.join(dst, 'payload', 'das', d['name'] + '.bin')
        shutil.copy2(os.path.join(textures, d['name'] + '.bin'), out)
        assert hashlib.sha256(open(out, 'rb').read()).hexdigest() == d['patch_sha256']
    json.dump(dict(label=label, films=entries, das=das, outputs=outs, inputs=rep['inputs'], pages=rep['dbase300']),
              open(os.path.join(dst, 'payload', 'manifest.json'), 'w', encoding='utf-8'), indent=1)
    ps = open(os.path.join(ROOT, 'installer', 'install.ps1'), encoding='utf-8').read()
    with open(os.path.join(dst, 'install.ps1'), 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write(ps)
    for name, args in (('安装汉化.bat', ''), ('卸载汉化.bat', '-Uninstall')):
        with open(os.path.join(dst, name), 'w', encoding='utf-8', newline='\r\n') as f:
            f.write(BAT.replace('{args}', args))
    with open(os.path.join(dst, '使用说明.txt'), 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write(GUIDE.format(label=label))
    if 'sha256' in rep.get('font', {}):
        fdir = os.path.join(ROOT, 'third_party', 'GameHanFont-12px')
        lic = os.path.join(dst, 'font-license')
        shutil.copytree(os.path.join(fdir, 'LICENSES'), os.path.join(lic, 'LICENSES'))
        shutil.copy2(os.path.join(fdir, 'LICENSE'), os.path.join(lic, 'LICENSE'))
    lic = os.path.join(dst, 'font-license', 'pages')
    os.makedirs(lic)
    for f in PAGE_FONTS:
        shutil.copy2(os.path.join(ROOT, 'third_party', 'page-fonts', f, 'OFL.txt'), os.path.join(lic, f + '-OFL.txt'))
    dbs = os.path.join(ROOT, 'third_party', 'dosbox-staging', DOSBOX_DIR)
    if os.path.isdir(dbs):
        shutil.copytree(dbs, os.path.join(dst, 'payload', 'dosbox-staging'),
                        ignore=shutil.ignore_patterns('dosbox_with_debugger.exe'))
        shutil.copytree(os.path.join(ROOT, 'installer', 'dosbox'), os.path.join(dst, 'payload', 'dosbox'))
        with open(os.path.join(dst, '第三方软件说明.txt'), 'w', encoding='utf-8-sig', newline='\r\n') as f:
            f.write(THIRD_PARTY)
    print('packaged', dst)


if __name__ == '__main__':
    main(*sys.argv[1:6])

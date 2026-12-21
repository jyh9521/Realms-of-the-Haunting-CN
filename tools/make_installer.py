"""把 package.py 生成的补丁目录做成单个 exe 安装器。

python tools/make_installer.py <package dir> <output exe> [版本名]

版本名用来替换补丁目录里记录的名字，例如“公测版”。

安装器源码在 installer/gui/，用 Visual Studio 2022 生成工具编译成 32 位程序（静态链接运行库），
补丁数据用系统自带的 makecab 以 LZX 压缩成 cab，附在 exe 末尾。安装器只依赖 Windows 自带的组件。
"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import package  # noqa: E402

GUI = os.path.join(ROOT, 'installer', 'gui')
WORK = os.path.join(ROOT, 'work', 'installer')
VCVARS = r'C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvarsall.bat'

# 与 installer/install.ps1 相同：Steam 原版 DOSBox 目录里的文件，以及会被替换的两个文件的 SHA-256
DOSBOX_ORIG_FILES = ('DOSBox.exe', 'GOGDOSConfig.exe', 'SDL.dll', 'SDL_net.dll', 'dosbox-0.74.tar.gz', 'stdout.txt')
DOSBOX_ORIG = {
    'DOSBox.exe': 'e09f78e60b5be25a6af0381b71a90b8aa625f2ea42ecd427638edf2abb7130f0',
    'dosboxROTH.conf': 'ff8907119675885c79caf7f1f9af9a3d6ac9b8ef4c65c36f47650e3a92f3908a',
}

GUIDE_HEAD = '''《幽魂之境》简体中文补丁 {label}

安装：先退出游戏，运行安装器，确认游戏目录后点“安装汉化”，完成后照常从 Steam 启动。
      装过旧测试版的可以直接覆盖安装。
卸载：运行安装器，点“卸载汉化”，所有文件还原成英文原版。
      安装或卸载中途断开时，重新运行一次即可。
DOSBox Staging 需要 64 位 Windows 8 或更新版本，Windows 7 上会继续使用 Steam 自带的 DOSBox 0.74。

'''

NOTICE = '''本补丁附带以下第三方软件，均按其原授权再分发：

1. DOSBox Staging v0.83.1（Windows x64 官方发布包，去掉了调试版主程序，其余未修改）
   授权：GNU GPL 2.0 或更高版本，安装后见游戏目录 DOSBOX\\LICENSE.txt 及 DOSBOX\\doc\\licenses\\
   对应源代码：https://github.com/dosbox-staging/dosbox-staging/tree/v0.83.1
   官方发布包：https://github.com/dosbox-staging/dosbox-staging/releases/tag/v0.83.1

2. GameHanFont 12px（kiler398/GameHanFont）
   授权：SIL Open Font License 1.1，安装后见游戏目录 zh-CN-docs\\font-license\\
   字形已转换并嵌入补丁后的 ROTH.EXE。

3. 文档页、物品特写、关卡贴图和过场视频使用的字体（只用来绘制图片，补丁不附带字体文件）
   龙藏体 Long Cang、马善政楷书 Ma Shan Zheng、思源宋体 Noto Serif SC、思源黑体 Noto Sans SC
   授权：SIL Open Font License 1.1，安装后见游戏目录 zh-CN-docs\\font-license\\pages\\
'''


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def stage_payload(pkg, stage):
    if os.path.exists(stage):
        shutil.rmtree(stage)
    pay = os.path.join(pkg, 'payload')
    shutil.copytree(pay, stage, ignore=shutil.ignore_patterns('manifest.json'))
    docs = os.path.join(stage, 'docs')
    os.makedirs(docs)
    if os.path.isdir(os.path.join(pkg, 'font-license')):
        shutil.copytree(os.path.join(pkg, 'font-license'), os.path.join(docs, 'font-license'))
    return docs


def manifest_text(pkg, stage, label, guide, notice):
    m = json.load(open(os.path.join(pkg, 'payload', 'manifest.json'), encoding='utf-8'))
    lines = ['label\t' + label,
             'pages\t%d\t%s\t%s' % (m['pages']['original_size'], m['pages']['original_sha256'], m['pages']['patched_sha256']),
             'add\t' + m['outputs']['DBASE300.ADD']]
    for f in ('ROTH.EXE', 'DBASE100.DAT', 'DBASE400.DAT'):
        lines.append('file\t%s\t%s\t%s' % (f, m['inputs'][f], m['outputs'][f]))
    for f in m['films']:
        lines.append('film\t%s\t%d\t%s\t%s\t%s\t%s' % (f['name'], f['size'], f['sha256'], f['new_sha256'], f['patch_sha256'],
                                                    ' '.join(str(v) for v in f['ops'])))
    for d in m['das']:
        lines.append('das\t%s\t%s\t%s\t%s\t%s' % (d['name'], d['sha256'], d['new_sha256'], d['patch_sha256'],
                                                 ' '.join(str(v) for v in d['ranges'])))
    for f in DOSBOX_ORIG_FILES:
        lines.append('dbfile\t' + f)
    for k, v in DOSBOX_ORIG.items():
        lines.append('dbsha\t%s\t%s' % (k, v))
    if os.path.isdir(os.path.join(stage, 'dosbox-staging')):
        lines.append('staging')
    # 核对附带的文件与清单一致
    for f in ('ROTH.EXE', 'DBASE100.DAT', 'DBASE400.DAT', 'DBASE300.ADD'):
        assert sha(os.path.join(stage, f)) == m['outputs'][f], f
    for f in m['films']:
        assert sha(os.path.join(stage, 'gdv', f['name'])) == f['patch_sha256'], f['name']
    for d in m['das']:
        assert sha(os.path.join(stage, 'das', d['name'] + '.bin')) == d['patch_sha256'], d['name']
    return '\n'.join(lines) + '\n\n[guide]\n' + guide + '\n[notice]\n' + notice


def make_cab(stage, cab):
    files = []
    for root, _, names in os.walk(stage):
        for n in sorted(names):
            p = os.path.join(root, n)
            rel = os.path.relpath(p, stage)
            if not rel.isascii():
                raise SystemExit('cab 里的文件名只能是 ASCII：' + rel)
            files.append((p, rel))
    total = sum(os.path.getsize(p) for p, _ in files)
    ddf = cab + '.ddf'
    with open(ddf, 'w', encoding='ascii') as f:
        f.write('.Set CabinetNameTemplate=%s\n' % os.path.basename(cab))
        f.write('.Set DiskDirectoryTemplate=%s\n' % os.path.dirname(cab))
        f.write('.Set MaxDiskSize=0\n.Set Cabinet=on\n.Set Compress=on\n.Set CompressionType=LZX\n.Set CompressionMemory=21\n')
        f.write('.Set UniqueFiles=on\n.Set FolderSizeThreshold=0\n.Set InfFileName=nul\n.Set RptFileName=nul\n')
        for p, rel in files:
            f.write('"%s" "%s"\n' % (p, rel))
    # 调试界面时设置 ROTH_REUSE_CAB=1 可沿用上次压缩好的 cab
    if os.environ.get('ROTH_REUSE_CAB') and os.path.exists(cab):
        return total, len(files)
    if os.path.exists(cab):
        os.remove(cab)
    subprocess.run(['makecab', '/F', ddf], check=True, stdout=subprocess.DEVNULL)
    return total, len(files)


def make_resources(out):
    from PIL import Image, ImageDraw
    logo = Image.open(os.path.join(GUI, 'logo.png')).convert('RGBA')
    ui = logo.resize((1000, round(1000 * logo.height / logo.width)), Image.LANCZOS)
    ui.save(os.path.join(out, 'logo-ui.png'), optimize=True)
    # 图标：深色圆角底上放标志里的短剑
    box = logo.getbbox()
    blade = logo.crop((1040, 0, 1270, 820))
    size = 256
    icon = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    mask = Image.new('L', (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((8, 8, size - 9, size - 9), radius=56, fill=255)
    bg = Image.new('RGBA', (size, size), (34, 27, 22, 255))
    icon.paste(bg, (0, 0), mask)
    bh = 220
    bw = round(blade.width * bh / blade.height)
    blade = blade.resize((bw, bh), Image.LANCZOS)
    icon.alpha_composite(blade, ((size - bw) // 2, (size - bh) // 2))
    icon.save(os.path.join(out, 'icon.ico'), sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
    assert box


def compile_exe(build):
    for f in ('core.h', 'core.cpp', 'main.cpp', 'installer.rc', 'installer.manifest'):
        shutil.copy2(os.path.join(GUI, f), os.path.join(build, f))
    cmd = ('call "%s" x86 >nul && rc /nologo /c65001 installer.rc && '
           'cl /nologo /O2 /MT /EHsc /utf-8 /W3 /DUNICODE /D_UNICODE /DNOMINMAX /D_WIN32_WINNT=0x0601 /DWINVER=0x0601 /DNTDDI_VERSION=0x06010000 '
           'core.cpp main.cpp installer.res /Fe:installer.exe /link /SUBSYSTEM:WINDOWS,6.01 /MANIFEST:NO' % VCVARS)
    bat = os.path.join(build, 'build.bat')
    with open(bat, 'w', encoding='ascii') as f:
        f.write('@echo off\r\n' + cmd + '\r\n')
    r = subprocess.run(['cmd', '/d', '/c', bat], cwd=build, capture_output=True, text=True, encoding='mbcs', errors='replace')
    if r.returncode:
        print(r.stdout, r.stderr)
        raise SystemExit('编译失败')
    return os.path.join(build, 'installer.exe')


def main(pkg, out, label=None):
    build = os.path.join(WORK, 'build')
    os.makedirs(build, exist_ok=True)
    stage = os.path.join(WORK, 'stage')
    docs = stage_payload(pkg, stage)
    label = label or json.load(open(os.path.join(pkg, 'payload', 'manifest.json'), encoding='utf-8'))['label']
    guide = GUIDE_HEAD.format(label=label) + '按键：' + package.GUIDE.split('按键：', 1)[1]
    with open(os.path.join(docs, 'readme.txt'), 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write(guide)
    with open(os.path.join(docs, 'third-party.txt'), 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write(NOTICE)
    text = manifest_text(pkg, stage, label, guide.replace('\r', ''), NOTICE)
    cab = os.path.join(WORK, 'payload.cab')
    total, count = make_cab(stage, cab)
    make_resources(build)
    exe = compile_exe(build)
    man = text.encode('utf-8')
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, 'wb') as o:
        o.write(open(exe, 'rb').read())
        cab_off = o.tell()
        with open(cab, 'rb') as c:
            shutil.copyfileobj(c, o, 1 << 20)
        cab_len = o.tell() - cab_off
        man_off = o.tell()
        o.write(man)
        o.write(struct.pack('<5Q', cab_off, cab_len, man_off, len(man), total) + b'ROTHCN01')
    print('installer', out, '%.1f MB' % (os.path.getsize(out) / 1e6), '%d files, %.1f MB unpacked' % (count, total / 1e6))


if __name__ == '__main__':
    main(*sys.argv[1:4])

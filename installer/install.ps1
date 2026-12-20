#Requires -Version 5.1
<#
  《幽魂之境》(Realms of the Haunting) 简体中文补丁安装/卸载脚本
  用法（需要管理员权限的 PowerShell）：
    安装：  .\install.ps1 [-GameDir "游戏安装目录"]
    卸载：  .\install.ps1 -Uninstall [-GameDir "游戏安装目录"]
  替换 ROTH 子目录下的 ROTH.EXE、DBASE100.DAT、DBASE400.DAT，原文件备份在 ROTH\zh-CN-backup\。
  中文文档页追加在 DATA\DBASE300.DAT 末尾，原有内容一个字节都不改，卸载时截回原长度即可还原。
  DATA\GDV 里的章节标题和开场视频换成中文版，原版开头部分备份在 zh-CN-backup-gdv\。
  ROTH\M 里的关卡贴图只改带文字的那几张，原来的内容备份在 zh-CN-backup-das\。
  补丁带有 DOSBox Staging 时，同时把 DOSBOX\DOSBox.exe 换成 DOSBox Staging（无边框全屏），
  原版 DOSBox 0.74 和 dosboxROTH.conf 备份在 zh-CN-backup-dosbox\。
#>
param(
    [string]$GameDir = 'C:\Program Files (x86)\Steam\steamapps\common\Realms of the Haunting',
    [switch]$Uninstall
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$payload = Join-Path $here 'payload'
$roth = Join-Path $GameDir 'ROTH'
$backup = Join-Path $roth 'zh-CN-backup'
$files = 'ROTH.EXE', 'DBASE100.DAT', 'DBASE400.DAT'
$pagesFile = Join-Path $GameDir 'DATA\DBASE300.DAT'
$pagesAdd = 'DBASE300.ADD'
$pagesSize = 22012910
$pagesSha = '2c38779ff00a8b3e60aad841d6b30120b9d7bd1f5f90444cb43b9b044edfdbd2'
$orig = @{
    'ROTH.EXE'     = '5b0b4dd594ec6e60ceef8acdbc546eb6fd848dea9f76b6dc0a9ffe34e2ffdbef'
    'DBASE100.DAT' = 'e685f38317fef45080697c6bd164556405e1b28b417f0af20283ba98b806b1bf'
    'DBASE400.DAT' = '8a3af7ec8ee6817ccd48d58f110880e27ec9bd6e9c68b8231cdafa8339f04027'
}
function Get-Sha([string]$p) { if (-not (Test-Path -LiteralPath $p)) { return '' }; (Get-FileHash -Algorithm SHA256 -LiteralPath $p).Hash.ToLowerInvariant() }

if (-not (Test-Path -LiteralPath (Join-Path $roth 'ROTH.EXE'))) {
    throw "找不到 $roth\ROTH.EXE，请用 -GameDir 指定游戏安装目录"
}

# ---- 文档页（DATA\DBASE300.DAT） ----
# 前 $pagesSize 字节必须是原版。后面多出来的只可能是本补丁追加的内容，或上次中断留下的半截
function Assert-PagesOriginal {
    if (-not (Test-Path -LiteralPath $pagesFile)) { throw "找不到 $pagesFile，未做任何修改" }
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $s = [System.IO.File]::Open($pagesFile, 'Open', 'Read', 'Read')
    try {
        if ($s.Length -lt $pagesSize) { throw "$pagesFile 长度不对，不是受支持的原版文件，未做任何修改" }
        $buf = New-Object byte[] 1048576
        $left = $pagesSize
        while ($left -gt 0) {
            $n = $s.Read($buf, 0, [Math]::Min($buf.Length, $left))
            if ($n -le 0) { throw "读取 $pagesFile 失败，未做任何修改" }
            [void]$sha.TransformBlock($buf, 0, $n, $null, 0)
            $left -= $n
        }
        [void]$sha.TransformFinalBlock($buf, 0, 0)
    } finally { $s.Dispose() }
    $hex = -join ($sha.Hash | ForEach-Object { $_.ToString('x2') })
    if ($hex -ne $pagesSha) { throw "$pagesFile 的原版部分校验失败（SHA-256 $hex），未做任何修改" }
}

# 截回原版长度，再接上 $tail（没有则只截断）
function Set-PagesTail([byte[]]$tail) {
    $item = Get-Item -LiteralPath $pagesFile
    if ($item.IsReadOnly) { $item.IsReadOnly = $false }
    try { $s = [System.IO.File]::Open($pagesFile, 'Open', 'ReadWrite', 'None') }
    catch { throw "无法写入 $pagesFile，请先退出游戏，并以管理员身份运行" }
    try {
        $s.SetLength($pagesSize)
        if ($tail) {
            [void]$s.Seek(0, 'End')
            $s.Write($tail, 0, $tail.Length)
        }
        $s.Flush($true)
    } finally { $s.Dispose() }
}


# ---- 过场视频（DATA\GDV） ----
# 补丁只带每个视频改过的几段，其余内容取自玩家自己的文件。
# 备份也只存原版的这几段，旁边的 .map 记录每段的位置；测试版 10 及以前的备份没有 .map，是一整段开头。
# 备份放在单独的目录里，旧测试版的卸载脚本不会误删
$gdvDir = Join-Path $GameDir 'DATA\GDV'
$gdvBackup = Join-Path $GameDir 'zh-CN-backup-gdv'
$gdvTmp = Join-Path $gdvDir 'zh-CN.tmp'

# 把 $parts 里每一段（文件, 位置, 长度；长度 -1 表示到文件末尾）依次写进 $out，返回 SHA-256。$out 为空时只计算
function Join-Film($parts, [string]$out) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    $o = $null
    $open = @{}
    if ($out) { $o = [System.IO.File]::Create($out) }
    try {
        $buf = New-Object byte[] 1048576
        foreach ($part in $parts) {
            if (-not $open.ContainsKey($part.File)) { $open[$part.File] = [System.IO.File]::Open($part.File, 'Open', 'Read', 'Read') }
            $s = $open[$part.File]
            [void]$s.Seek($part.Pos, 'Begin')
            $left = if ($part.Len -ge 0) { $part.Len } else { $s.Length - $part.Pos }
            while ($left -gt 0) {
                $n = $s.Read($buf, 0, [Math]::Min([long]$buf.Length, $left))
                if ($n -le 0) { throw "读取 $($part.File) 失败" }
                [void]$sha.TransformBlock($buf, 0, $n, $null, 0)
                if ($o) { $o.Write($buf, 0, $n) }
                $left -= $n
            }
        }
        [void]$sha.TransformFinalBlock($buf, 0, 0)
        if ($o) { $o.Flush($true) }
    } finally {
        foreach ($s in $open.Values) { $s.Dispose() }
        if ($o) { $o.Dispose() }
    }
    -join ($sha.Hash | ForEach-Object { $_.ToString('x2') })
}

function New-Part([string]$file, [long]$pos, [long]$len) { [pscustomobject]@{ File = $file; Pos = $pos; Len = $len } }

# $ops 每三个数一组：原版里的位置、原版长度、汉化后长度。把 $base 里的这几段换成 $data 里的内容；$back 表示从汉化版换回原版
function Get-FilmParts([string]$base, $ops, [string]$data, [bool]$back) {
    [long]$at = 0; [long]$from = 0; [long]$shift = 0
    for ($i = 0; $i -lt $ops.Count; $i += 3) {
        $old = [long]$ops[$i + 1]; $new = [long]$ops[$i + 2]
        if ($back) { $pos = [long]$ops[$i] + $shift; $out = $new; $in = $old; $shift += $new - $old }
        else { $pos = [long]$ops[$i]; $out = $old; $in = $new }
        if ($pos -gt $at) { New-Part $base $at ($pos - $at) }
        if ($in -gt 0) { New-Part $data $from $in }
        $from += $in
        $at = $pos + $out
    }
    New-Part $base $at -1
}

# 检查每个视频：是原版，或者能用备份还原成原版。只读，不改文件
function Get-FilmPlan($films) {
    foreach ($m in $films) {
        $cur = Join-Path $gdvDir $m.name
        $bak = Join-Path $gdvBackup $m.name
        if (-not (Test-Path -LiteralPath $cur)) { throw "找不到 $cur，未做任何修改" }
        try { $curSha = Get-Sha $cur } catch { throw "无法读取 $cur，请先退出游戏，未做任何修改" }
        $plan = [pscustomobject]@{ Film = $m; Path = $cur; Backup = $bak; Sha = $curSha; Ops = $null }
        if ($curSha -ne $m.sha256) {
            if (-not (Test-Path -LiteralPath $bak)) { throw "$cur 不是受支持的原版文件（SHA-256 $curSha），未做任何修改" }
            if (Test-Path -LiteralPath "$bak.map") {
                $plan.Ops = @([System.IO.File]::ReadAllText("$bak.map").Split(' ') | ForEach-Object { [long]$_ })
            } else {
                $len = (Get-Item -LiteralPath $bak).Length
                $plan.Ops = @([long]0, $len, ((Get-Item -LiteralPath $cur).Length - [long]$m.size + $len))
            }
            $sha = ''
            if (-not ($plan.Ops | Where-Object { $_ -lt 0 })) {
                try { $sha = Join-Film (Get-FilmParts $cur $plan.Ops $bak $true) '' } catch { $sha = '' }
            }
            if ($sha -ne $m.sha256) {
                throw "$cur 已被改动，用备份也无法还原，未做任何修改。可在 Steam 里验证游戏文件完整性后重试"
            }
        }
        $plan
    }
}

function Set-Film($plan, $parts, [string]$want) {
    try {
        if ((Join-Film $parts $gdvTmp) -ne $want) { throw "生成的视频校验失败：$($plan.Path)" }
        $item = Get-Item -LiteralPath $plan.Path
        if ($item.IsReadOnly) { $item.IsReadOnly = $false }
        try { Move-Item -LiteralPath $gdvTmp -Destination $plan.Path -Force }
        catch { throw "无法写入 $($plan.Path)，请先退出游戏，并以管理员身份运行" }
    } finally { if (Test-Path -LiteralPath $gdvTmp) { Remove-Item -LiteralPath $gdvTmp -Force } }
}

function Restore-Film($plan) {
    if ($plan.Sha -eq $plan.Film.sha256) { return }
    Set-Film $plan @(Get-FilmParts $plan.Path $plan.Ops $plan.Backup $true) $plan.Film.sha256
}

function Install-Film($plan) {
    $m = $plan.Film
    if ($plan.Sha -eq $m.new_sha256) { return }
    $new = Join-Path $payload "gdv\$($m.name)"
    if ($plan.Sha -ne $m.sha256) {
        # 另一个测试版的视频：先还原成原版
        Restore-Film $plan
    }
    New-Item -ItemType Directory -Force -Path $gdvBackup | Out-Null
    # 此时视频是原版，旧备份已经用不到。先写临时文件再改名，中断时不会留下半截备份
    $t = "$($plan.Backup).tmp"
    $map = "$($plan.Backup).map"
    foreach ($f in $plan.Backup, $map) { if (Test-Path -LiteralPath $f) { Remove-Item -LiteralPath $f -Force } }
    $cut = @(for ($i = 0; $i -lt $m.ops.Count; $i += 3) { New-Part $plan.Path ([long]$m.ops[$i]) ([long]$m.ops[$i + 1]) })
    [void](Join-Film $cut $t)
    # 把备份拼回原处，结果必须还是原版
    $same = @(for ($i = 0; $i -lt $m.ops.Count; $i += 3) { $m.ops[$i]; $m.ops[$i + 1]; $m.ops[$i + 1] })
    if ((Join-Film (Get-FilmParts $plan.Path $same $t $false) '') -ne $m.sha256) { throw "备份校验失败：$($plan.Path)" }
    [System.IO.File]::WriteAllText($map, ($m.ops -join ' '))
    Move-Item -LiteralPath $t -Destination $plan.Backup -Force
    Set-Film $plan @(Get-FilmParts $plan.Path $m.ops $new $false) $m.new_sha256
}


# ---- DOSBox Staging（可选） ----
$dbDir = Join-Path $GameDir 'DOSBOX'
$dbBackup = Join-Path $GameDir 'zh-CN-backup-dosbox'
$dbConf = Join-Path $GameDir 'dosboxROTH.conf'
$dbOrigFiles = 'DOSBox.exe', 'GOGDOSConfig.exe', 'SDL.dll', 'SDL_net.dll', 'dosbox-0.74.tar.gz', 'stdout.txt'
$dbOrig = @{
    'DOSBox.exe'      = 'e09f78e60b5be25a6af0381b71a90b8aa625f2ea42ecd427638edf2abb7130f0'
    'dosboxROTH.conf' = 'ff8907119675885c79caf7f1f9af9a3d6ac9b8ef4c65c36f47650e3a92f3908a'
}

function Get-DosBoxPath([string]$f) { if ($f -eq 'DOSBox.exe') { Join-Path $dbDir $f } else { $dbConf } }

# 每个文件要么备份完好，要么现在就是原版。只读，不改文件
function Assert-DosBox {
    if (-not (Test-Path -LiteralPath $dbBackup)) { return }
    foreach ($f in 'DOSBox.exe', 'dosboxROTH.conf') {
        if ((Get-Sha (Join-Path $dbBackup $f)) -ne $dbOrig[$f] -and (Get-Sha (Get-DosBoxPath $f)) -ne $dbOrig[$f]) {
            throw "DOSBox 备份缺失或校验失败：$(Join-Path $dbBackup $f)，未做任何修改"
        }
    }
}

# 先改名再删，删到一半断开时不会留下残缺的备份
function Remove-Backup([string]$dir) {
    $old = "$dir.old"
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force }
    if (-not (Test-Path -LiteralPath $dir)) { return }
    Move-Item -LiteralPath $dir -Destination $old -Force
    Remove-Item -LiteralPath $old -Recurse -Force
}

function Restore-DosBox {
    if (-not (Test-Path -LiteralPath $dbBackup)) { Remove-Backup $dbBackup; return }
    Assert-DosBox
    # 删除 DOSBOX 目录里原版以外的所有文件（DOSBox Staging 及其运行时生成的文件）
    Get-ChildItem -LiteralPath $dbDir -Force | Where-Object { $dbOrigFiles -notcontains $_.Name } |
        Remove-Item -Recurse -Force
    foreach ($f in 'DOSBox.exe', 'dosboxROTH.conf') {
        $t = Get-DosBoxPath $f
        if ((Get-Sha $t) -ne $dbOrig[$f]) { Copy-Item -LiteralPath (Join-Path $dbBackup $f) -Destination $t -Force }
        if ((Get-Sha $t) -ne $dbOrig[$f]) { throw "DOSBox 还原后校验失败：$f" }
    }
    Remove-Backup $dbBackup
    Write-Host '已还原原版 DOSBox 0.74。'
}

function Install-DosBox {
    $src = Join-Path $payload 'dosbox-staging'
    if (-not (Test-Path -LiteralPath $src)) { return }
    # 逐个文件补齐备份，上次在备份途中断开也能接着做
    $need = @()
    foreach ($f in 'DOSBox.exe', 'dosboxROTH.conf') {
        if ((Get-Sha (Join-Path $dbBackup $f)) -eq $dbOrig[$f]) { continue }
        $cur = Get-Sha (Get-DosBoxPath $f)
        if ($cur -ne $dbOrig[$f]) {
            Write-Warning "$(Get-DosBoxPath $f) 不是 Steam 原版（SHA-256 $cur），跳过 DOSBox Staging 安装，汉化本身已安装。"
            return
        }
        $need += $f
    }
    New-Item -ItemType Directory -Force -Path $dbBackup | Out-Null
    foreach ($f in $need) {
        Copy-Item -LiteralPath (Get-DosBoxPath $f) -Destination (Join-Path $dbBackup $f) -Force
        if ((Get-Sha (Join-Path $dbBackup $f)) -ne $dbOrig[$f]) { throw "DOSBox 备份校验失败：$f" }
    }
    Copy-Item -Path (Join-Path $src '*') -Destination $dbDir -Recurse -Force
    # Steam 启动的是 DOSBOX\dosbox.exe，Staging 的主程序同名，直接覆盖
    Copy-Item -LiteralPath (Join-Path $payload 'dosbox\dosbox-staging.conf') -Destination (Join-Path $dbDir 'dosbox-staging.conf') -Force
    Copy-Item -LiteralPath (Join-Path $payload 'dosbox\dosboxROTH.conf') -Destination $dbConf -Force
    Write-Host '已换用 DOSBox Staging（无边框全屏，Alt+Enter 切换窗口）。'
}

# ---- 关卡贴图（ROTH\M\*.DAS） ----
# 改过的贴图与原来一样大，原地替换。备份只存被替换的那些字节，连同位置一起记录，任何版本都能还原
$dasDir = Join-Path $roth 'M'
$dasBackup = Join-Path $GameDir 'zh-CN-backup-das'

function Get-ShaBytes([byte[]]$b) {
    -join ([System.Security.Cryptography.SHA256]::Create().ComputeHash($b) | ForEach-Object { $_.ToString('x2') })
}

# 把 $src 里连续存放的内容按 $ranges（位置、长度成对排列）写进 $data，$save 为真时反过来取出
function Copy-Ranges([byte[]]$data, [byte[]]$src, $ranges, [switch]$save) {
    $p = 0
    for ($i = 0; $i -lt $ranges.Count; $i += 2) {
        if ($save) { [Array]::Copy($data, [long]$ranges[$i], $src, $p, [int]$ranges[$i + 1]) }
        else { [Array]::Copy($src, $p, $data, [long]$ranges[$i], [int]$ranges[$i + 1]) }
        $p += [int]$ranges[$i + 1]
    }
}

# 读出当前文件并在内存里还原成原版。只读，不改文件
function Read-DasOriginal([string]$name, [string]$sha) {
    $cur = Join-Path $dasDir $name
    if (-not (Test-Path -LiteralPath $cur)) { throw "找不到 $cur，未做任何修改" }
    try { $data = [System.IO.File]::ReadAllBytes($cur) } catch { throw "无法读取 $cur，请先退出游戏，未做任何修改" }
    if ((Get-ShaBytes $data) -eq $sha) { return , $data }
    $rec = Join-Path $dasBackup "$name.json"
    $bak = Join-Path $dasBackup "$name.bin"
    if ((Test-Path -LiteralPath $rec) -and (Test-Path -LiteralPath $bak)) {
        $r = Get-Content -LiteralPath $rec -Raw -Encoding UTF8 | ConvertFrom-Json
        Copy-Ranges $data ([System.IO.File]::ReadAllBytes($bak)) $r.ranges
        if ((Get-ShaBytes $data) -eq $sha) { return , $data }
    }
    throw "$cur 不是受支持的原版文件，也无法用备份还原，未做任何修改"
}

function Write-Das([string]$name, [byte[]]$data, [string]$sha) {
    $dst = Join-Path $dasDir $name
    $tmp = $dst + '.zh-CN.tmp'
    try {
        [System.IO.File]::WriteAllBytes($tmp, $data)
        if ((Get-Sha $tmp) -ne $sha) { throw "写入校验失败：$name（可重新运行安装或卸载）" }
        $item = Get-Item -LiteralPath $dst
        if ($item.IsReadOnly) { $item.IsReadOnly = $false }
        Move-Item -LiteralPath $tmp -Destination $dst -Force
    } finally { if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force } }
}

function Install-Das($m) {
    $data = Read-DasOriginal $m.name $m.sha256
    $patch = [System.IO.File]::ReadAllBytes((Join-Path $payload "das\$($m.name).bin"))
    $old = New-Object byte[] $patch.Length
    Copy-Ranges $data $old $m.ranges -save
    $new = $data.Clone()
    Copy-Ranges $new $patch $m.ranges
    if ((Get-ShaBytes $new) -ne $m.new_sha256) { throw "贴图补丁与 $($m.name) 不匹配" }
    # 装着别的版本时先写回原版，再换备份，中途断开也总有一份能用
    if ((Get-Sha (Join-Path $dasDir $m.name)) -ne $m.sha256) { Write-Das $m.name $data $m.sha256 }
    New-Item -ItemType Directory -Force -Path $dasBackup | Out-Null
    [System.IO.File]::WriteAllBytes((Join-Path $dasBackup "$($m.name).bin"), $old)
    @{ sha256 = $m.sha256; ranges = @($m.ranges) } | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $dasBackup "$($m.name).json") -Encoding UTF8
    Write-Das $m.name $new $m.new_sha256
}

# 备份里有、但这一版不再修改的贴图也要还原，所以按备份目录列出
function Get-DasNames($list) {
    $names = @($list | ForEach-Object { @{ Name = $_.name; Sha = $_.sha256 } })
    if (Test-Path -LiteralPath $dasBackup) {
        foreach ($j in Get-ChildItem -LiteralPath $dasBackup -Filter '*.json') {
            if ($names.Name -notcontains $j.BaseName) {
                $names += @{ Name = $j.BaseName; Sha = (Get-Content -LiteralPath $j.FullName -Raw -Encoding UTF8 | ConvertFrom-Json).sha256 }
            }
        }
    }
    return $names
}

# 读取补丁清单
$manifest = Get-Content -LiteralPath (Join-Path $payload 'manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json

if ($Uninstall) {
    Assert-PagesOriginal
    $plans = @(Get-FilmPlan $manifest.films)
    $das = @(Get-DasNames $manifest.das)
    foreach ($d in $das) { [void](Read-DasOriginal $d.Name $d.Sha) }
    Assert-DosBox
    foreach ($f in $files) {
        if ((Get-Sha (Join-Path $roth $f)) -eq $orig[$f]) { continue }
        $b = Join-Path $backup $f
        if (-not (Test-Path -LiteralPath $b)) { throw "备份缺失：$b，无法还原" }
        if ((Get-Sha $b) -ne $orig[$f]) { throw "备份文件校验失败：$b" }
    }
    foreach ($p in $plans) { Restore-Film $p }
    foreach ($p in $plans) { if ((Get-Sha $p.Path) -ne $p.Film.sha256) { throw "还原后校验失败：$($p.Path)" } }
    if (Test-Path -LiteralPath $gdvBackup) { Remove-Item -LiteralPath $gdvBackup -Recurse -Force }
    foreach ($d in $das) {
        if ((Get-Sha (Join-Path $dasDir $d.Name)) -ne $d.Sha) { Write-Das $d.Name (Read-DasOriginal $d.Name $d.Sha) $d.Sha }
    }
    if (Test-Path -LiteralPath $dasBackup) { Remove-Item -LiteralPath $dasBackup -Recurse -Force }
    Restore-DosBox
    foreach ($f in $files) { if ((Get-Sha (Join-Path $roth $f)) -ne $orig[$f]) { Copy-Item -LiteralPath (Join-Path $backup $f) -Destination (Join-Path $roth $f) -Force } }
    foreach ($f in $files) { if ((Get-Sha (Join-Path $roth $f)) -ne $orig[$f]) { throw "还原后校验失败：$f" } }
    # DBASE100 已经指回原来的页面，这时才能去掉追加的部分
    Set-PagesTail $null
    if ((Get-Sha $pagesFile) -ne $pagesSha) { throw "还原后校验失败：$pagesFile" }
    Remove-Backup $backup
    Write-Host '已还原英文原版文件。'
    return
}

foreach ($m in $manifest.films) {
    $p = Join-Path $payload "gdv\$($m.name)"
    if ((Get-Sha $p) -ne $m.patch_sha256) { throw "补丁文件损坏：$p" }
}
foreach ($m in $manifest.das) {
    $p = Join-Path $payload "das\$($m.name).bin"
    if ((Get-Sha $p) -ne $m.patch_sha256) { throw "补丁文件损坏：$p" }
}
foreach ($f in $files + $pagesAdd) {
    $p = Join-Path $payload $f
    if ((Get-Sha $p) -ne $manifest.outputs.$f) { throw "补丁文件损坏：$p" }
}

Assert-PagesOriginal
# 游戏从 CONFIG.INI 的 SourcePath 读取 DBASE300.DAT，Steam 版固定是 C:\DATA（即游戏目录下的 DATA）
$ini = Join-Path $roth 'CONFIG.INI'
if (Test-Path -LiteralPath $ini) {
    $src = Get-Content -LiteralPath $ini | Where-Object { $_ -match '^\s*SourcePath\s*=' } | Select-Object -First 1
    if ($src -and ($src -replace '^[^=]*=\s*', '').Trim().TrimEnd('\') -ne 'C:\DATA') {
        throw "CONFIG.INI 里的 $src 不是 Steam 版默认路径，未做任何修改"
    }
}

$plans = @(Get-FilmPlan $manifest.films)
foreach ($m in $manifest.das) { [void](Read-DasOriginal $m.name $m.sha256) }

# 检查现有文件：必须是原版，或者是本补丁某个版本（有完整备份）
$hasBackup = $true
foreach ($f in $files) { if (-not (Test-Path -LiteralPath (Join-Path $backup $f))) { $hasBackup = $false } }
foreach ($f in $files) {
    $cur = Get-Sha (Join-Path $roth $f)
    if ($cur -ne $orig[$f] -and -not $hasBackup) {
        throw "$f 不是受支持的原版文件（SHA-256 $cur），已停止，未做任何修改"
    }
}
if ($hasBackup) {
    foreach ($f in $files) { if ((Get-Sha (Join-Path $backup $f)) -ne $orig[$f]) { throw "已有备份校验失败：$(Join-Path $backup $f)，未做任何修改" } }
}
if (-not $hasBackup) {
    New-Item -ItemType Directory -Force -Path $backup | Out-Null
    foreach ($f in $files) { Copy-Item -LiteralPath (Join-Path $roth $f) -Destination (Join-Path $backup $f) -Force }
    foreach ($f in $files) { if ((Get-Sha (Join-Path $backup $f)) -ne $orig[$f]) { throw "备份校验失败：$f" } }
}
# 先接上中文页面，再换上指向它们的 DBASE100。中途断开时旧文件照常可用，重新运行安装即可
Set-PagesTail ([System.IO.File]::ReadAllBytes((Join-Path $payload $pagesAdd)))
if ((Get-Sha $pagesFile) -ne $manifest.pages.patched_sha256) { throw "安装后校验失败：$pagesFile（可运行卸载还原）" }
foreach ($f in $files) {
    $tmp = Join-Path $roth ($f + '.zh-CN.tmp')
    Copy-Item -LiteralPath (Join-Path $payload $f) -Destination $tmp -Force
    Move-Item -LiteralPath $tmp -Destination (Join-Path $roth $f) -Force
}
foreach ($f in $files) {
    if ((Get-Sha (Join-Path $roth $f)) -ne $manifest.outputs.$f) { throw "安装后校验失败：$f（可运行 -Uninstall 还原）" }
}
foreach ($p in $plans) { Install-Film $p }
foreach ($p in $plans) { if ((Get-Sha $p.Path) -ne $p.Film.new_sha256) { throw "安装后校验失败：$($p.Path)（可运行卸载还原）" } }
foreach ($m in $manifest.das) { Install-Das $m }
Install-DosBox
Write-Host "安装完成（$($manifest.label)）。原版文件备份在 $backup"

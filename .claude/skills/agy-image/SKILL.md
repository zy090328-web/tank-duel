---
name: agy-image
description: 用 agy（Antigravity 命令行）生成游戏美术图片，并按 conversation_id 取回这一次的结果。需要画新的坦克、道具、武器、墙或重画已有素材时使用。
---

# 用 agy 出图

## 出图前
- 先读 `art/STYLE.md`。
- 每晚只能出十来张，失败重试也可能占额度。先写好提示词，一次一张；同类小图可以排成一张网格图，再切开。
- 用户没有要求时，不要自己加画新英雄。

## 命令（PowerShell）
在仓库外的临时文件夹运行，参考图先复制进去。提示词用英文，里面不要有双引号。

```powershell
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.UTF8Encoding]::new($false)
'HTTP_PROXY','HTTPS_PROXY','ALL_PROXY' | ForEach-Object { Remove-Item "env:$_" -ErrorAction SilentlyContinue }

$name = 'hero_frost'
$work = "$env:TEMP\agy-image\$name"
New-Item -ItemType Directory -Force $work | Out-Null
Copy-Item 'art\heroes\heavy.png' "$work\style_ref.png"
$prompt = '...'

Push-Location $work
$out = & "$env:LOCALAPPDATA\agy\bin\agy.exe" -p $prompt --output-format json --print-timeout 100s
Pop-Location

$r = ($out | Where-Object { $_ -like '{*' } | Select-Object -Last 1) | ConvertFrom-Json
if (-not $r.conversation_id) { throw "agy 失败：$($r.error)" }
$dir = "$env:USERPROFILE\.gemini\antigravity-cli\brain\$($r.conversation_id)"
if (-not (Test-Path $dir)) { $dir = "$env:USERPROFILE\.gemini\antigravity\brain\$($r.conversation_id)" }
$img = @(Get-ChildItem $dir -File | Where-Object { $_.Extension -match '^\.(jpg|jpeg|png|webp)$' } | Sort-Object LastWriteTime)
if (-not $img) { throw "没有出图：$($r.response)" }
$img | Select-Object Name, Length, LastWriteTime
```

- 去掉代理变量只影响当前进程。带着它们时 agy 会报 `EOF`。
- `status` 是 `SUCCESS` 不代表有图，必须看文件夹里有没有图片。
- 只取这次 `conversation_id` 的图，不拿别的文件夹里的旧图。有多张时逐张看过再选。

## 提示词要点
1. 开头：`Use your image generation tool to generate one square image named <name>, passing the file style_ref.png in the current workspace folder as the reference image. Generate exactly one image; if the tool fails, stop and report the error without retrying. Do not run terminal commands and do not edit any files.`
2. 参考图只借视角、光线、线条和金属质感。写明 `Its hull, tracks and turret must NOT be copied`，再具体描述新车身，否则容易照搬参考图。
3. 视角：`strict top-down orthographic view, barrel pointing straight up, vertically symmetric, centered`。
4. 背景：`plain flat uniform pure magenta #ff00ff, no floor, no shadow, no glow`。深色背景会和深色描边混在一起，抠图会缺块。
5. 结尾：`no text, no numbers, no watermark, no colored outline. After generating, reply with the absolute path of the image file.`

## 常见错误
| 现象 | 处理 |
| --- | --- |
| `EOF` | 去掉代理变量再试 |
| `503 MODEL_CAPACITY_EXHAUSTED` | 服务器忙，稍后重试一次 |
| `429 QUOTA_EXHAUSTED` | 额度用完，告诉用户报错里的恢复时间，不要反复重试或换账号 |

## 出图后
1. 打开图片检查：视角、炮口方向、有没有文字、车身是否和已有英雄重复。
2. 按洋红色抠底：`k = min(R,B) - G`，k 越大越透明；半透明边缘要去掉混进来的洋红色。
3. 按 `art/STYLE.md` 的画布规格导出，在亮色底上检查边缘有没有缺口。
4. 做夜地、雪地、沙地对比图，给用户看。草稿放 `art-drafts/`，通过后才放进 `art/`。

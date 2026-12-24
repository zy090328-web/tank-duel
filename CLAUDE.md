# Tank Duel 项目规则

网页坦克对战游戏。`index.html` 是整个客户端，`server.js` 是联机服务器，玩法说明见 `README.md`。

## 分支
- 美术只在 `art-assets` 分支上做，只推送这个分支。
- 不要推送到 `main`，不要自己建 PR 或合并。`main` 由别的会话维护，可能随时有新提交。
- 没有明确要求时，不改 `index.html` 和 `server.js`。

## 文件夹
- `art/heroes`、`art/weapons`、`art/pickups`：已通过的游戏素材
- `art/unused`：墙和普通子弹，暂不接入游戏
- `art/preview`：对比图；`art/STYLE.md`：画风标准，出图前先读
- `design/muse`：菜单页面和英雄立绘的设计稿，不是战场素材
- `tests`：测试脚本
- 仅在本地、不提交也不删除：`art-drafts/`、重复的 `tank-duel/`、`tank_test.jpg`

## 出图流程
1. 读 `art/STYLE.md`，按 `.claude/skills/agy-image/SKILL.md` 调用 agy。
2. agy 每晚只能出十来张图：先想好提示词，一次一张，不批量试。
3. 抠成透明 PNG，在夜地、雪地、沙地上看 128 像素和游戏实际大小。
4. 草稿放 `art-drafts/`，用户通过后才放进 `art/`。

## 提交
- 按路径逐个 `git add`，不用 `git add .` 或 `git add -A`。
- 提交前检查没有用户名、姓名、邮箱和密钥；作者邮箱用 GitHub 匿名邮箱。
- 路径写 `%USERPROFILE%`、`%LOCALAPPDATA%` 这类变量。Windows 用户名含中文，脚本读写文件和路径一律用 UTF-8。

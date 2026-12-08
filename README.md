# 《出园》（Out of the Compound）· AI 影视短剧全流程开源档案

> **「每一场相遇，都在局中。」**  
> 一名零系统制作经验的 AI 创作小白，从人物白底设定、三视图、生图提示词、镜头编排，到 295 条可灵视频（含全部成片与 181 条真实穿帮/废片）、173 张宣发海报、117 条配音音效，再到 4K 预告片成片的**全过程无保留开源记录**。

<p align="center">
  <img src="outputs/出园_封面海报_20261126/办公室前景全员_2K/烟雾棋局_三层透明PNG/01_上半区%20拷贝.png" alt="《出园》官方主海报" width="380" />
</p>

---

## 🌐 在线预览（GitHub Pages）

- **在线互动预览台**：👉 **[https://09joypromote-sys.github.io/Out-of-the-Compound-AI-Film/](https://09joypromote-sys.github.io/Out-of-the-Compound-AI-Film/)**
  （含 **1080P 预告片在线播放**、**8 位角色白底设定与构建提示词**、**665 条图片与提示词**、**295 条剧情序视频提示词与参考图**、**173 张宣发海报与提示词**、**疑惑解答与小红书主页**）
- **完整原素材包（4K 预告片 + 295 条原始 MP4 + 全量原分辨率图片 + 117 条音频）**：👉 **[GitHub Releases v1.0.0](https://github.com/09joypromote-sys/Out-of-the-Compound-AI-Film/releases/tag/v1.0.0)**
- 本地直接双击打开根目录的 [`index.html`](index.html) 即可离线浏览；将 Releases 压缩包解压至仓库根目录覆盖合并后，刷新 `index.html` 即可解锁全部原画质资产。

---

## 📸 预览台界面一览

| 🎬 项目总览（官方 4K 预告片与主海报） | 🖼️ 图片与提示词（665 条记录 · 参考图与原图对照） |
| :---: | :---: |
| ![项目总览](docs/screenshots/01-overview.png) | ![图片与提示词](docs/screenshots/02-images-and-prompts.png) |

| 🎥 视频：成片 / 穿帮（295 条剧情序 · 1对1 提示词） | 🪧 宣发海报与封面（173 张物料 · 提示词与来源） |
| :---: | :---: |
| ![视频成片与穿帮](docs/screenshots/03-videos-timeline.png) | ![宣发海报与封面](docs/screenshots/04-posters-and-covers.png) |

| 🎧 声音、配音与环境音库（117 条离线试听） | 🗂️ 全量图库检索（1,592 张资产多维检索） |
| :---: | :---: |
| ![声音与配音库](docs/screenshots/05-audio-library.png) | ![全量图库检索](docs/screenshots/06-full-gallery.png) |

---

## 🛠️ 《出园》全流程 8 项制作 Skill（开源自取）

本项目实际创作中沉淀并使用的 **8 个 AI 影视工作流 Skill** 已全部开源在 [`skills/`](skills/) 目录，并同步打包至 Releases，欢迎按需自取：

- **一键打包下载**：👉 **[chuyuan-production-skills-8pack.zip（1.59 MB）](https://github.com/09joypromote-sys/Out-of-the-Compound-AI-Film/releases/download/v1.0.0/chuyuan-production-skills-8pack.zip)**
- **使用方式**：下载解压或克隆仓库后，将任意 Skill 文件夹复制到你的 Agent 技能目录（如 `~/.agents/skills/`、`~/.codex/skills/`、`~/.claude/skills/` 等），即可在 Codex / Claude Code / Antigravity 等 AI 编程与创作工具中直接调用。

| Skill 目录 | 文件数 | 核心用途 |
| :--- | :---: | :--- |
| [`script-writing-studio`](skills/script-writing-studio/) | 42 | 端到端中文剧本创作工作室：大纲、扩写、会诊、资产库、分镜、声音设计 |
| [`story-flow-completion`](skills/story-flow-completion/) | 5 | 小说/漫画忠实电影化补全：处境、选择、行动与情绪铺垫 |
| [`novel-to-kling4-production`](skills/novel-to-kling4-production/) | 43 | 小说/漫画到 Kling 4.0 真人影视全流程：15 列交互镜头表、3–30s 任务拆解与分层验收 |
| [`kling4-video-prompt-writing`](skills/kling4-video-prompt-writing/) | 5 | Kling 4.0 中文视频提示词编写与修订规则（含系统提示词、示例与指南依据） |
| [`cinema-dna-21x9x3`](skills/cinema-dna-21x9x3/) | 21 | CINEMA DNA 3.1.1：画风保真、单帧/三联/九镜连续分镜与视频运镜 |
| [`cinematic-frame-compositing`](skills/cinematic-frame-compositing/) | 4 | 电影视频帧融合：人物与场景参考融图、身份/站位/接触遮挡/光影约束 |
| [`shot-workbench-scene-consistency`](skills/shot-workbench-scene-consistency/) | 3 | 四机位场景一致性：以原图为主锚点补全反打、侧俯 45° 与 90° 垂直俯视 |
| [`three`](skills/three/) | 1 | Three.js / WebGL 确定性运镜预演与 HyperFrames 渲染适配 |

---

## 📦 仓库内容与目录结构

为兼顾 Git 克隆速度与 GitHub Pages 在线体验，本项目采用 **「轻量主仓库 + Releases 完整原片包」** 结构：

### 1. 主仓库（直接 `git clone` 即可获得，约 65 MB）
- `index.html`：纯离线单文件交互式全流程预览台（内置智能降级：在线自动展示压缩缩略图，解压 Releases 后自动升级为原分辨率大图与原画质 MP4）
- `chuyuan-showcase/data/manifest.json` & `manifest.js`：全项目结构化资产索引（人物、665 条图生图记录、295 条视频提示词、173 张海报、117 条音频）
- `chuyuan-showcase/media/thumbs/`：全部 1,855 张 `≤480px` WebP 压缩缩略图与视频封面图
- `chuyuan-showcase/media/videos/trailer_1080p_web.mp4`：官方双语预告片 1080P 在线版
- `outputs/...`：3 张官方定稿主海报原图
- `chuyuan/script/scam_park_escape/`：EP001–EP005 剧本、角色/场景设定、`EP001` 分镜表与《视频提示词编写规则》
- `导演统筹/项目总览与推进底稿.md`：项目统筹记录
- `chuyuan-showcase/scripts/`：数据清洗、参考图提取、缩略图压缩与预览台构建 Python 脚本

### 2. GitHub Releases 完整原素材包（约 6.5 GB，按需下载）
前往本仓库 **Releases (`v1.0.0`)** 页面下载以下压缩包，**全部直接解压到本仓库根目录覆盖合并**，刷新 `index.html` 即可解锁 **4K 双语预告片 + 全部 295 条原始 MP4 + 全部原分辨率图片 + 117 条配音音效**：

| 压缩包文件名 | 体积 / 文件数 | 内容说明 |
| :--- | :---: | :--- |
| `chuyuan-videos-final-and-previs.zip` | 1.64 GB / 124 文件 | 4K 双语预告片、4K 纯净版预告片、全部成片镜头 (`final`)、运镜预演 (`previs`) 与制作录屏 (`archive`) |
| `chuyuan-videos-kling-bloopers.zip` | 137 MB / 181 文件 | 可灵 AI 网页端全量归档的 181 条真实测试/穿帮镜头 (`kling_web`)，还原真实踩坑过程 |
| `chuyuan-images-toapis-and-refs-part1.zip` | 1.84 GB / 631 文件 | ToAPIs 生图成品、Codex/可灵/ToAPIs 全量参考图、人物设定图与宣发封面原图（分卷 1） |
| `chuyuan-images-toapis-and-refs-part2.zip` | 400 MB / 124 文件 | ToAPIs 生图成品与参考图原图（分卷 2） |
| `chuyuan-images-shotworkbench-part1.zip` | 1.84 GB / 436 文件 | 镜头创作台（ShotWorkbench）工程全量原始图片素材（分卷 1） |
| `chuyuan-images-shotworkbench-part2.zip` | 162 MB / 38 文件 | 镜头创作台（ShotWorkbench）工程全量原始图片素材（分卷 2） |
| `chuyuan-outputs-and-audio.zip` | 1.10 GB / 800 文件 | 本地多轮改图 `outputs/` & `output/`、EP001 分镜图、以及全部 117 条配音/音效/Suno 音乐 |

---

## 💡 创作者的话（疑惑解答）

> 我知道大家看完这个项目的制作过程一定存在大量疑问，你可能会问，怎么这么多废片，怎么这么多穿帮，这博主纯纯是大力飞砖砸出来的吧。没错朋友们，你们所看到的就是一名没有从事过系统制作小白到完整成片的一个制作过程，期间我花了大量生成去测试人物站位，和场景一致性，和提示词，你所看到的废片都是我测试的结果，正是在这些繁杂的测试中我才真正懂得了AI视频生成的真正规律，你所看到的每一个废片都是一个小白到成熟创作者的必经之路，但现在，我已经把你们所需要踩得坑都踩了一遍了，接下来我将在我的小红书平台中更新完整创作教程，借此帮助大家迅速度过新手期，我总结得到的Skill和工具后续我也会持续公布，欢迎大家持续关注AI打工人，我在小红书中等着你们！

<p align="center">
  <img src="chuyuan-showcase/media/xhs_ai_dagongren.jpg" alt="AI打工人 小红书主页" width="320" />
</p>

- **小红书账号**：`AI打工人`（小红书号：`2532950669`）

---

## 🛠️ 本地重建预览台数据（可选）

如果你在解压完整素材包后对素材或脚本做了二次修改，可在仓库根目录执行（需 Python 3.10+ 与 `Pillow`）：

```powershell
python .\chuyuan-showcase\scripts\build_showcase.py
```

---

## 📄 开源协议

- **代码与脚本**（`*.html`, `*.py`, `*.js`）：采用 [MIT License](LICENSE) 开源，欢迎自由学习与二次开发。
- **剧本、人物设定、提示词、图片、视频与音频等原创视觉/叙事资产**：采用 **CC BY-NC-SA 4.0** 协议（署名-非商业性使用-相同方式共享），供学习、研究与交流使用；如需商业使用请联系作者（小红书：`AI打工人` / `2532950669`）。

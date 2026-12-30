# Mac Disk Guardian

[简体中文](README.zh-CN.md) | [English](README.md)

**面向 macOS 的安全优先磁盘审计与固定配方清理 skill。**

Mac Disk Guardian 帮助你弄清磁盘空间被什么占用、定位大文件，并通过可审阅、带文件元数据指纹的计划，清理经过审核的常见开发缓存。

> **安全优先：** `scan` 和 `plan` 只读。只有 `apply --plan FILE --plan-id ID` 会修改文件，而且仅限四个固定配方，并且必须在用户明确批准该具体计划之后执行。它不需要管理员权限、从不使用 `sudo`，也不会上传数据。

## 功能

- 默认以**不限深度**审计 17 个常见 macOS 缓存/数据位置，覆盖 Xcode、Homebrew、npm/pnpm/Yarn、pip/uv、CocoaPods、Gradle、Flutter、SwiftPM、Maven、Android 和 Docker 元信息。
- 同时报告**磁盘分配大小**和**逻辑大小**；标记不完整扫描（`partial`）；每个被扫描树内硬链接只计一次；不跟随符号链接。
- 扫描用户明确选择的文件或目录，在限定输出内报告最大文件与最大的直接子项。
- 为每条结果标注风险（`low`/`medium`/`high`/`unknown`）、处理方式（`cleanup_recipe`/`review_only`/`preserve`）、所属工具、建议以及可选的固定 `recipe_id`。
- 生成只读清理计划：包含精确目标、元数据指纹、后果、恢复限制和内容摘要（`plan_id`）。
- 只允许执行四个固定配方：`xcode-derived-data`、`npm-cache-clean`、`pip-cache-purge`、`homebrew-cleanup`。
- 提供可移植的 `SKILL.md` 和按需加载的参考文档，支持 AI Agent，包括 DeepSeek Harness。

## 环境要求

- 主要目标：macOS
- Python 3.10+（仅标准库，无第三方依赖）

## 快速开始

```bash
git clone https://github.com/Junpgle/Mac-Disk-Guardian.git
cd Mac-Disk-Guardian
python3 scripts/disk_guardian.py scan
```

兼容原有调用方式：

```bash
python3 scripts/disk_guardian.py
python3 scripts/disk_guardian.py --json
```

扫描指定目录（只读取元数据），列出大文件和最大的直接子项：

```bash
python3 scripts/disk_guardian.py scan \
  --scan "$HOME/Library/Caches" \
  --top 15 \
  --min-size-mb 50
```

导出 JSON：

```bash
python3 scripts/disk_guardian.py scan --json --output disk-report.json
```

`--output` 会拒绝写入被扫描或清理的路径内部、拒绝符号链接，并且默认不覆盖已有文件；只有显式传入 `--overwrite` 才会原子替换已有普通文件。

运行测试：

```bash
python3 -m unittest discover -s tests -v
```

## 安全清理流程

查看本机可用的固定配方：

```bash
python3 scripts/disk_guardian.py recipes
```

创建只读计划，并把计划保存到所有目标路径之外：

```bash
python3 scripts/disk_guardian.py plan \
  --recipe xcode-derived-data \
  --output plans/xcode-derived-data.json
```

向用户展示计划。**只有用户明确批准该具体 `plan_id` 后**，才执行：

```bash
python3 scripts/disk_guardian.py apply \
  --plan plans/xcode-derived-data.json \
  --plan-id PLAN_ID_FROM_PLAN \
  --json
```

不会自动清理。若 `plan` 与 `apply` 之间文件发生变化，计划会因过期被拒绝；需要重新生成、重新审阅并重新获得批准。`plan_id` 是防止误改和核对已批准计划的内容摘要，不是人类签名的密码学证明；真正的授权边界是对话中的明确审阅与批准。

### 当前版本固定配方

| 配方 | 风险 | 行为 | 重要后果 |
| --- | --- | --- | --- |
| `xcode-derived-data` | low | 只移除经过指纹校验、非符号链接的 `~/Library/Developer/Xcode/DerivedData` 直接子项 | 先退出 Xcode；下次构建会重新生成，耗时可能增加 |
| `npm-cache-clean` | low | 运行 npm 官方命令 `npm cache clean --force`，固定使用 `~/.npm`，并测量 `~/.npm/_cacache` | 后续安装可能需要联网；日志和 `_npx` 不在测量目标内 |
| `pip-cache-purge` | low | 运行 pip 官方缓存清理，固定使用 `~/Library/Caches/pip` | 后续安装可能重新下载包；已安装环境不受影响 |
| `homebrew-cleanup` | medium | 运行 `brew cleanup --prune=all`，固定 `HOMEBREW_CACHE` | Homebrew 可能还会移除测量缓存之外的旧版本，需提前说明 |

精确行为、以及为什么其他发现只能人工处理或应保留，见[固定清理配方](references/recipes.md)。执行器使用固定参数数组与 `shell=False`、不使用 `sudo`、设置超时；直接删除使用不跟随链接的目录描述符，并拒绝以 root 身份执行。

## 安全原则

1. **先审计，再决策。** `scan` 从不删除、移动、截断或修改文件。
2. **不静默清理。** `plan` 只读；`apply` 需要已保存的计划与匹配的 `--plan-id`。
3. **固定白名单，而非任意删除。** 只有经过审阅的配方可以执行。未知路径、`review_only` 和 `preserve` 发现不能通过 `apply` 执行。
4. **解释影响。** 每份计划都说明精确目标或 argv、估算大小、数据用途、后果与恢复限制。
5. **保护用户数据。** Xcode Archives、项目源码、凭据、SSH/ADB 密钥、浏览器数据、应用数据库、备份、本地 Maven 制品以及 Docker 管理的磁盘镜像都应保留或单独审阅，不能当作常规缓存清理。
6. **校验新鲜度与边界。** `apply` 时会重新生成计划；被编辑或已过期的计划会直接失败。符号链接根目录被拒绝、符号链接子项被跳过；直接删除不跟随链接，也不跨越文件系统边界。
7. **如实报告。** 区分 `completed`、`partial`、`failed`。回收字节数是目标变化或估算值，不保证 Finder 的可用空间会等量增加。

完整规则见[安全策略](references/safety-policy.md)。

## AI Agent 接入

本仓库本身就是一个可移植的 skill 目录：根目录包含 `SKILL.md`、脚本和参考资料。Agent 应解析该目录的绝对路径，并用绝对路径调用脚本；不要切换到被扫描目录。

### DeepSeek Harness

DeepSeek Harness 的文件系统 skill provider 会从 `~/.dsh/skills/<name>/SKILL.md`（用户级）或 `<project>/.dsh/skills/<name>/SKILL.md`（项目级）发现目录型 skill。将本仓库安装为 `mac-disk-guardian`：

```bash
mkdir -p "$HOME/.dsh/skills"
git clone https://github.com/Junpgle/Mac-Disk-Guardian.git \
  "$HOME/.dsh/skills/mac-disk-guardian"
```

如果想直接使用已有 checkout，可以链接其绝对路径：

```bash
mkdir -p "$HOME/.dsh/skills"
ln -s "/absolute/path/to/Mac-Disk-Guardian" \
  "$HOME/.dsh/skills/mac-disk-guardian"
```

该 provider 会监听 skill 根目录并刷新目录清单；可以在新会话中确认 skill 已加载。本仓库不会自动修改你的 DSH profile。

Skill 要求 Agent 先扫描并解释结果，展示精确计划，等待用户明确批准该 `plan_id` 后才执行，并如实报告部分失败或失败。文档采用渐进式加载：[SKILL.md](SKILL.md) 是入口，需要时再阅读[安全策略](references/safety-policy.md)、[固定配方](references/recipes.md)和 [JSON 结构](references/report-schema.md)。

## 支持范围

检测基于常见 macOS 路径，属于尽力而为；不存在的目录会被跳过，不跟随符号链接，也不假设所有工具都已安装。

| 分类 | 示例 | 处理方式 |
| --- | --- | --- |
| Xcode | DerivedData、Archives、DeviceSupport、CoreSimulator 设备 | DerivedData 有固定配方；Archives、设备支持文件和模拟器需要审阅或保留 |
| 包管理器 | Homebrew、npm、pnpm、Yarn、pip、uv、CocoaPods | Homebrew/npm/pip 有固定配方；其余仅供人工审阅 |
| 构建工具 | Gradle、Flutter、SwiftPM、Maven | Gradle/Flutter/SwiftPM 人工审阅；Maven 本地仓库保留 |
| 移动开发 / 运行时 | Android 用户数据、Docker Desktop 磁盘镜像 | 保留；仅在另行审阅后通过所属工具管理 |
| 通用 | 用户指定文件/目录、大文件与最大直接子项 | 只读元信息审计，不自动清理 |

## 已知限制

- 大小是当前用户可读元数据的估算值。受保护位置可能出现 `partial`/`unreadable`；工具刻意不请求提权。
- APFS 快照、可清除空间、云端占位文件、压缩、克隆和去重都会使逻辑/分配大小与“系统设置”或真实可回收空间不同。
- 为保证准确，默认遍历不限深度。特别大的目录可能耗时更久；仅在你接受明确报告的截断时使用 `--max-depth`。
- Docker 存储由 Docker Desktop 管理。本工具只报告磁盘镜像元数据，不会清理镜像、容器、卷或该镜像文件本身。
- 固定执行器刻意保持很小。人工清理建议不能通过 `apply` 执行；增加新配方需要代码、测试和安全审阅。

## 参与贡献

欢迎提交 Issue 和 Pull Request，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。保持扫描与计划只读；任何新配方都必须有边界、过期/被篡改计划、符号链接和失败报告的测试。

## 许可证

MIT，详见 [LICENSE](LICENSE)。

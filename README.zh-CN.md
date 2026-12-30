# Mac Disk Guardian

[简体中文](README.zh-CN.md) | [English](README.md)

**面向 macOS 的安全优先磁盘审计与清理辅助工具。**

Mac Disk Guardian 帮助用户弄清磁盘空间被什么占用，识别可能安全的清理机会，并在任何删除动作发生前审阅具体方案。

> **安全优先：** 当前提供的扫描器只读文件系统，不会删除文件、不要求管理员权限，也不会上传任何数据。

## 功能

- 查看磁盘总容量、已用空间和可用空间。
- 检查常见开发工具缓存：Xcode、SwiftPM、CocoaPods、Homebrew、npm、pnpm、Yarn、pip、uv、Gradle、Android、Flutter 等。
- 扫描用户明确指定目录中的大文件和目录。
- 输出人类可读报告或 JSON 报告。
- 通过仓库根目录的 `SKILL.md` 为 AI Agent 提供安全操作规范。

## 快速开始

需要 macOS 和 Python 3.10+。

```bash
git clone https://github.com/Junpgle/Mac-Disk-Guardian.git
cd Mac-Disk-Guardian
python3 scripts/disk_guardian.py
```

扫描指定目录（只读取文件元数据）：

```bash
python3 scripts/disk_guardian.py --scan ~/Library/Caches --max-depth 3
```

导出 JSON：

```bash
python3 scripts/disk_guardian.py --json --output disk-report.json
```

运行测试：

```bash
python3 -m unittest discover -s tests -v
```

## 安全原则

1. **先审计，再决策。** 扫描不会删除、移动、截断或修改文件。
2. **不静默清理。** 项目不会自动执行删除命令。
3. **解释影响。** 每条清理建议都应说明准确路径、占用空间、用途和潜在后果。
4. **保护用户数据。** 不把个人文档、照片、项目源码、凭据、SSH 密钥、浏览器配置、应用数据库或未知文件当作常规清理对象。
5. **优先使用官方工具。** 应用管理的缓存优先通过所属应用提供的官方流程清理。
6. **明确授权。** 未来如增加清理执行器，必须先展示 dry-run 计划，并对每个类别单独征得确认。

详见 [安全策略](references/safety-policy.md)。

## AI Agent 接入

仓库根目录提供可移植的 `SKILL.md`。可以将其交给支持 Agent Skills 的 AI 编程工具，或通过兼容的 Skills 安装器安装。

该 Skill 要求 Agent：
- 先检查，再提出建议；
- 区分缓存与用户数据；
- 未经明确授权不执行破坏性命令；
- 不运行 `rm -rf ~/Library/*` 这类宽泛命令；
- 不确定时明确说明，不猜测。

## 支持范围

| 分类 | 示例 |
| --- | --- |
| Apple 开发工具 | Xcode DerivedData、Archives、设备支持文件、模拟器 |
| Apple / 移动开发 | CocoaPods、SwiftPM、Flutter、Android Gradle |
| JavaScript | npm、pnpm、Yarn |
| Python | pip、uv |
| 构建工具 | Gradle、Maven |
| 包管理器 | Homebrew |
| 容器 | Docker 数据目录元信息（不会执行 prune） |
| 通用 | 用户指定目录和大文件 |

检测基于常见 macOS 路径，属于尽力而为；不存在的目录会自动跳过。

## 已知限制

- 目录大小是当前用户可访问文件的估算值。
- 不跟随符号链接。
- 受系统保护的位置可能无法读取；工具不会请求提权。
- APFS 快照、可清除空间、云端占位文件和文件系统去重可能导致结果与系统设置中的存储统计不同。
- Docker 数据由 Docker Desktop 管理；本工具不会清理镜像、卷或容器。

## 参与贡献

欢迎提交 Issue 和 Pull Request。请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，并保持扫描器只读。

## 许可证

MIT，详见 [LICENSE](LICENSE)。

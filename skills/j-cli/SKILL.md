---
name: j-cli
description: 使用 j-cli 阅读和执行 Python/R notebook、查询内存对象、同步配对文件，以及按需绑定项目环境和迁移会话。
---

# 用 j-cli 操作 Jupyter

先确定任务语言。用户明确指定 Python 或 R 时，直接打开对应指南；新建分析也适用。

| 已有上下文 | 如何选择指南 |
|---|---|
| 继续运行中的会话 | 用 `j-cli --json session list --no-vars` 找到目标，再用 `j-cli --json kernelspec list` 将其 kernel 名称对应到 language。 |
| 阅读已有文件 | 用 `j-cli --json kernelspec inspect-file FILE` 查看 kernel_language 和 kernel_name。语言缺失时结合源码和用户意图判断。 |
| 已绑定项目环境 | 用 `j-cli status NOTEBOOK` 查看状态，再用 `j-cli session ensure NOTEBOOK` 取得对应会话。 |
| 语言或目标仍有歧义 | 问清要用哪种语言或哪个会话。用户要求和现有 kernel 冲突时，先确认目标。 |

- [Python 指南](references/python.md) — IPython、源码摘要、配对编辑、执行和变量。
- [R 指南](references/r.md) — IRkernel、R 语法摘要、配对编辑、执行和对象深查。
- [安装与连接](references/setup.md) — 安装 CLI 和 skill、连接 server、配置 hooks。
- [环境变化与迁移](references/migration.md) — 仅在绑定环境改变且需要保留内存，或用户明确要求迁移时读取。

用 notebook summary 了解磁盘上的源码，用 vars 查看当前 kernel 内存。两者可能处在不同的执行进度。

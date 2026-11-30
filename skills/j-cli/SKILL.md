---
name: j-cli
description: Use this skill whenever the user wants to execute code on a Jupyter server, manage Jupyter sessions or kernels, create, inspect, edit, convert, or run notebooks and Python/R percent files, or interact with Jupyter Lab from the command line. Also use for checking server health, inspecting kernel variables, searching notebook content, reading saved results, and writing execution outputs back to notebooks.
---

# j-cli 工作流

按用户当前目标读取对应参考页。进入另一阶段时再加载相关页。参考路径相对本 skill 目录。

| 当前目标 | 参考页 |
|---|---|
| 创建 notebook 内容和初始配对 | [create](references/create.md) |
| 看源码、搜索内容、读取已有输出 | [view](references/view.md) |
| 编辑现有 notebook 并同步 | [edit](references/edit.md) |
| 显式转换格式、准备 cell ID | [convert](references/convert.md) |
| 运行代码、选择 cell、检查写回及错误 | [exec](references/exec.md) |
| 找回会话、查询对象、中断或重启 | [session](references/session.md) |
| 绑定 Pixi、uv、Conda 或 Mamba 环境、确认漂移、按需迁移 | [environment](references/environment.md) |
| 安装升级、初始化 .envrc、启动连接、配置 hooks | [setup](references/setup.md) |

先根据用户要求和实际 notebook/kernel 确定语言，再使用该页的 Python 或 R 分支。新建任务也按语言选择。

## 共用规则

- 文件的创建、查看、编辑和转换可离线完成。只有执行或读取实时变量时才选择会话。
- 阅读当前 notebook 的相关 cell；已有配对文件时检查双方变更。保留 cell ID，遵循漂移诊断，解决独立修改后再同步。
- agent 直接阅读时优先人类输出；需要程序解析时才用 --json。源码摘要帮助定位，show 提供完整源码。
- 用户要求读取已有结果时，先读取已保存输出；输出截断时继续读取原始 notebook，避免仅为查看而重跑。
- 复用目标 notebook 对应的会话。清理本轮创建的临时会话；重启或关闭用户持久会话需有任务授权。
- SESSION、NOTEBOOK、TEXT、CELL_SPEC 等为占位符，执行前换成真实值。文件路径在客户端解析；会话的 notebook path 相对 Server 根目录。

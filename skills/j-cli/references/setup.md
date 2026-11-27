# 安装与连接

从本地发行目录安装构建好的 wheel，把实际路径传给 uv：

```sh
uv tool install /absolute/path/to/package.whl
j-cli --version
```

升级同名工具时用 `uv tool install --force /absolute/path/to/package.whl`，然后检查 `j-cli --version` 和 `command -v j-cli`。保留包名 `jupyter-jcli` 和命令 `j-cli`。也可将实际 Git 仓库地址和选定的 revision 传给 uv；尚未发布的地址不能当作可安装来源。

若旧 CLI 装在运行 Server 的 Python 环境里，在那个环境中用 `uv pip install --python /actual/server/python --upgrade /absolute/path/to/package.whl` 替换同名包。不要只更新另一个客户端环境后声称 Server 侧也已更新。客户端需要 Python 3.10+；R 执行由 Server 端 IRkernel 完成。

项目绑定与环境迁移还需要同机可调用的 Pixi，以及已经安装好的目标环境和 kernel 依赖。CLI 不会替用户安装分析包；目标缺少必要类型或 R 包时先处理 plan 返回的问题。

## 连接

设置 `JCLI_JUPYTER_SERVER_URL` 和 `JCLI_JUPYTER_SERVER_TOKEN` 为目标服务的地址和 token。用 `j-cli healthcheck` 检查连接，用 `j-cli kernelspec list` 查看实际可用的语言和名称。要启动自己的服务，可在 server 环境中运行 `j-cli serve-cmd --serve-backend server`，检查并执行它打印的命令。

## 安装 skill 与启用同步

源码 skill 位于 `skills/j-cli/`；wheel 安装后位于对应 Python 环境的 `share/jupyter-jcli/skills/j-cli/`。

运行 `j-cli setup skill`，先发现已有项目或用户 skill 位置，将旧目录备份，再链接到当前安装包的 skill。没有已有位置时使用当前项目 `.agents/skills/j-cli/`；发现多个候选时，明确指定 `j-cli setup skill --path /actual/skill/location`。它保留名称 `j-cli` 和全部参考页。uv 原位升级后链接继续指向同一工具目录；移动 uv 工具目录后需重新运行此命令。不要把原有 skill 无备份地覆盖。

新开宿主会话确认 skill 可发现。安装或升级 skill 不等于启用了 hooks；`setup codex` 只配置 hooks。

| 用途 | 项目内命令 |
|---|---|
| Codex 配对编辑 hooks | `j-cli setup codex --project`，按宿主提示检查和信任 hooks |
| Claude Code hooks | `j-cli setup claude --project` |
| DSH 或 OpenCode 集成 | `j-cli setup dsh --project` 或 `j-cli setup opencode --project` |
| Git 提交前同步检查 | `j-cli setup git` |

安装 hooks 前确保宿主能在 PATH 找到同一个 j-cli。没有启用 hooks 时，按语言指南显式运行 convert 即可。

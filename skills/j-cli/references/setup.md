# 安装与连接

从本地发行目录安装构建好的 wheel，把实际路径传给 uv：

```sh
uv tool install /absolute/path/to/package.whl
j-cli --version
```

若同名工具已安装且准备替换，加上 `--force`。客户端需要 Python 3.10 或更高版本。Jupyter Server 所在环境需要可用的 Python 或 R kernelspec。R 会话在服务端使用 IRkernel；客户端可独立解析 R 文件。

## 连接

设置 `JCLI_JUPYTER_SERVER_URL` 和 `JCLI_JUPYTER_SERVER_TOKEN` 为目标服务的地址和 token。用 `j-cli healthcheck` 检查连接，用 `j-cli kernelspec list` 查看实际可用的语言和名称。要启动自己的服务，可在 server 环境中运行 `j-cli serve-cmd --serve-backend server`，检查并执行它打印的命令。

## 安装 skill 与启用同步

源码包里的 skill 位于 `skills/j-cli/`；wheel 安装后位于对应 Python 环境的 `share/jupyter-jcli/skills/j-cli/`。将整个 skill 目录复制到目标项目的 `.agents/skills/j-cli/`，新开 Codex 会话并确认可发现此 skill。参考页需要和入口一起复制。

| 用途 | 项目内命令 |
|---|---|
| Codex 配对编辑 hooks | `j-cli setup codex --project`，按宿主提示检查和信任 hooks |
| Claude Code hooks | `j-cli setup claude --project` |
| DSH 或 OpenCode 集成 | `j-cli setup dsh --project` 或 `j-cli setup opencode --project` |
| Git 提交前同步检查 | `j-cli setup git --project` |

安装 hooks 前确保宿主能在 PATH 找到同一个 j-cli。没有启用 hooks 时，按语言指南显式运行 convert 即可。

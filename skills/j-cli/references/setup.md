# 安装与连接

用 uv 安装本地源码或已发布的实际Git地址，沿用发行包名jupyter-jcli、命令j-cli：

```sh
uv tool install 'git+https://github.com/Deerlu93/jcli-with-r.git@feat/jcli-with-r'
j-cli --version
type -a j-cli
```

也可在本地源码目录执行 `uv tool install .`。已有uv同名工具时加 --force；使用Git来源时传入实际仓库URL及选定revision。wheel也可直接传给uv。若旧CLI位于激活的Python环境，先确认其Python路径，再用 uv pip install --python /actual/python --upgrade SOURCE 原位替换。检查命令与hook子进程都能找到新版。

项目绑定与环境迁移还需要同机可调用的 Pixi，以及已经安装好的目标环境和 kernel 依赖。CLI 不会替用户安装分析包；目标缺少必要类型或 R 包时先处理 plan 返回的问题。

## 首次初始化项目与连接

已经配置好的项目直接使用。首次在Pixi项目中运行 j-cli setup project，可用 --server-url 指定连接地址，用 --jupyter-bin 指定本机Jupyter可执行文件。命令在最近项目根的.envrc写j-cli管理块，保留已有非托管内容；同名连接设置冲突会指出键名，需要先合并，避免产生两个来源。token取已提供的全局 --token 或进程变量，否则首次随机生成，保存在私有.envrc；重复setup保留原值。

.envrc配置JCLI_JUPYTER_SERVER_URL、JCLI_JUPYTER_SERVER_TOKEN、项目.jcli的JUPYTER_PATH及可选JCLI_JUPYTER_BIN。执行direnv allow后配置才进入shell；CLI不会自行执行任意.envrc。使用Git项目时本地exclude排除.envrc。

需要启动Server时，运行 j-cli serve-cmd --serve-backend server --root-dir PROJECT_ROOT，检查并执行打印的命令。它只打印命令，token保留变量引用。项目JUPYTER_PATH需由Server启动时继承。healthcheck核对连接，kernelspec list确认实际可见的kernel。绑定后新spec位于相同项目搜索目录；不能仅凭磁盘存在就认为Server已发现。

已有Server与活跃会话时先核实根目录、连接、搜索路径和实际spec，保留工作内存。纯文件操作无需启动Server。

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

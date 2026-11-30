# 项目环境与按需迁移

本页用于本机 Jupyter Server 的项目环境绑定。NOTEBOOK 是客户端可访问的 notebook 路径，绑定时解析为 Server 相对路径，ENV 是项目中实际存在的 Pixi 环境。Python/R 必须迁移到同一种语言；不替用户转换数据模型。

```sh
j-cli bind NOTEBOOK --env ENV --runtime r
j-cli status NOTEBOOK
j-cli session ensure NOTEBOOK
```

| 已安装环境 | bind 环境参数 |
|---|---|
| Pixi | `--env ENV`，可加 `--manifest-path PATH` |
| uv | `--uv-env .venv --runtime python` |
| Conda | `--conda-env NAME` 或 `--conda-prefix PATH` |
| Mamba | `--mamba-env NAME` 或 `--mamba-prefix PATH` |

用 `--project-root DIR` 显式选择 notebook 所属项目。内核显示名如 `pixi_test_r-test/qc/qc.ipynb`。旧 notebook 重新 bind 后更新显示名。`--to-env` 选择 Pixi 项目中的目标环境。

Python 使用 `--runtime python`；已有明确 kernelspec 时可按 bind 帮助指定 `--kernel`。绑定写项目内 kernelspec，不注册到用户全局。按 bind 返回的实际路径配置 Server 的 `JUPYTER_PATH`，按setup配置项目Server；已有活跃会话时先确认启动配置，保留其内存。不能仅因磁盘上有 spec 就假定运行中的 Server 已能发现它。

一般执行继续使用 ensure 返回的会话。只有绑定的环境实际改变，且旧 kernel 中有需要保留的用户对象时，才说明变化并询问是否迁移。用户已经授权这次迁移时直接执行并报告；用户拒绝就保留原会话。不因普通重连或其他环境的改动反复询问。

```sh
j-cli env reconcile NOTEBOOK
j-cli migrate plan NOTEBOOK --to-env ENV
j-cli migrate run NOTEBOOK --to-env ENV
```

plan/run 默认处理全部用户对象。仅当用户明确选择子集时重复 `--object NAME`；NAME 来自 vars 的真实对象名。plan 中有不支持或目标环境缺失的类型时，先处理原因，不静默丢弃对象后声称完整迁移。

| 内容 | 迁移边界 |
|---|---|
| R | `--format auto` 在双方均有 qs2 时优先压缩以减少磁盘占用，否则用未压缩原生格式；也可明确选 `--format r-native` 或 `--format r-qs2`。 |
| Python | JSON、普通数值 ndarray、受支持的 SciPy 稀疏类型、普通 DataFrame/Series、可无损写入 H5AD 的 AnnData；使用各类型原生格式，不使用 pickle。 |
| 外部数据 | ArchR Arrow 等用户数据保持原路径；迁移文件不是外部数据副本，不移动或删除用户文件。 |

类型名称不是对任意子类的兼容承诺。NumPy object/结构化 dtype、pandas MultiIndex/嵌套对象列、AnnData 中会被 H5AD 改型的 list/tuple 等由 plan 明确拒绝；按返回的对象名与原因处理，不能为了通过迁移静默删字段。AnnData 导出不自动把源表字符串转成 categorical。

qs2 不保证更快，压缩速度取决于数据和压缩成本。需要优先降低序列化耗时时可明确用 `--format r-native`；指定的格式在任一端不可用就报错，不悄悄替换。续恢复沿用已经保存的格式，不再传 `--format`。

默认先保存、在目标 kernel 导入并校验，再切换 notebook 路径；旧会话仍可用其 ID 访问。只有用户明确授权降低内存峰值时，才给 run 加 `--release-source-after-save`，在恢复文件保存成功后释放源 kernel。此时后续失败需要靠该恢复文件续恢复，不能承诺旧内存仍在。

失败时保留并报告唯一恢复文件及续恢复入口，不另造多个备份。成功后立即删除本次迁移临时目录。保留用户原有数据、其他迁移文件和仍需使用的会话。续恢复的实际参数以 `j-cli migrate --help` 和失败结果给出的命令为准。

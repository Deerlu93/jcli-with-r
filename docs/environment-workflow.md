# 项目环境绑定与内存迁移

## 目的与边界

在同一台机器的 Jupyter Server 上，将 notebook 绑定到已有的 Pixi、uv、Conda 或 Mamba 环境。只有选定环境实际变化时才报告漂移；需要保留旧 kernel 的用户对象时，显式执行同语言迁移。不安装分析包，不重写 notebook 的分析流程，不全局注册 kernel，不移动用户的 Arrow 等外部数据。同一项目中的相同 notebook 相对路径不能覆盖另一个 Server 根目录的绑定。

| 层 | 职责 |
|---|---|
| `project.py` | Server 相对路径、项目级 kernelspec、选定环境快照、绑定和漂移状态。 |
| `migration/providers.py` 与语言片段 | 检查对象、保存单个恢复文件、恢复并报告对象；不切换或关闭会话。 |
| `migration/lifecycle.py` | 迁移计划、候选会话、验证后路径切换、授权释放、失败恢复和本次临时文件清理。 |
| CLI/skill | 提供可直接执行的入口；普通重连复用绑定，不重复询问迁移。 |

## 切换约束

Jupyter Server 在 PATCH session 的 kernel 时会关闭旧 kernel。默认流程因此使用独立候选会话：保存对象 → 候选恢复与验证 → 源会话改为保留路径 → 候选占用原 notebook 路径。源会话仍可按 ID 访问；路径交接失败时恢复原路径。

`--release-source-after-save` 是用户对降低内存峰值的明确授权：恢复文件保存且校验成功后才关闭源会话，再启动目标。后续失败保留唯一恢复文件，`migrate run --resume` 从该文件继续。默认流程不能因为内存不足就自行关闭源会话。

R 的 `--format auto` 在双方有 qs2 时优先压缩以减少磁盘占用，否则用未压缩原生格式；`--format r-native|r-qs2` 可明确选择，速度依数据而异，不承诺 qs2 更快。Python 使用 JSON、NumPy、SciPy、pandas 和 AnnData 的类型格式归档；不使用 pickle。外部数据保留原路径及访问条件，不复制或删除其内容。IRkernel/pbdZMQ 创建的运行时绑定按其真实调用帧来源识别，不当作用户内存，也不能覆盖目标运行时；用户隐藏变量仍参与迁移。

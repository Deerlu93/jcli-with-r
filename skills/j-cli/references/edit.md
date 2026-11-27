# 编辑和同步

先用 summary 定位，show 读完整源码，并读取当前 notebook 的目标部分。已有 TEXT/NOTEBOOK 配对时先用 notebook map FILE 查看对应关系和变更。不要仅凭旧对话或历史cell编号编辑。

| 语言 | 导出当前 notebook | 显式同步文本修改 |
|---|---|---|
| Python | j-cli convert ipynb-to-py NOTEBOOK TEXT | j-cli convert py-to-ipynb TEXT |
| R | j-cli convert ipynb-to-r NOTEBOOK TEXT | j-cli convert r-to-ipynb TEXT |

通过文本编辑器修改percent文件，保留已有 id 标记。已启用post-edit hook时检查其同步结果；未启用时显式转换。双方都有独立修改时先比较并合并；不要反向转换覆盖另一侧。

同步主要更新源码，默认保留输出。代码已改而未重跑时旧输出可能过时。完成编辑后重新summary/show核对目标，按用户任务决定是否执行；需要执行时只选改动和必要依赖，见 exec。保持 notebook 顶层元数据与项目绑定。

Pre-edit hook报告自动合并后，重新读取目标文本再编辑。Post-edit摘要中的 ~、+、- 分别标识修改、插入和删除；摘要说明有省略时，按提示运行summary并阅读相关cell。

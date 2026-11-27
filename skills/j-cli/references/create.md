# 创建 notebook

仅创建内容无需 Server。先确定语言，再创建包含 # %% 标记的文本文件；Markdown cell 使用 # %% [markdown]，正文各行以 # 注释。按分析步骤划分 cell，保留可复现参数与必要说明。

| 语言 | 文本格式 | 创建初始 notebook |
|---|---|---|
| Python | .py，代码 cell 为普通 Python | j-cli convert py-to-ipynb TEXT |
| R | .R，代码 cell 为普通 R | j-cli convert r-to-ipynb TEXT |

转换后用 notebook summary NOTEBOOK 检查 cell。需要指定 kernelspec 时，从实际可用 spec 的 language 选择名称；文件元数据与运行 kernel 必须一致。已有环境绑定使用 session ensure，见 environment。

首次执行 percent 文件也会创建缺失的同名 notebook，随后逐 cell 保存真实输出。若用户只要创建内容，转换后即可完成。不要为新 notebook 伪造执行计数或输出。

需要编辑既有文件时读 edit；需要运行时读 exec。

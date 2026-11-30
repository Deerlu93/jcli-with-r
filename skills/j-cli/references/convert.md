# 文件转换

转换是客户端文件操作，无需 Server。TEXT为目标或源percent文件，NOTEBOOK为.ipynb。

| 操作 | Python | R |
|---|---|---|
| notebook导出文本 | convert ipynb-to-py NOTEBOOK TEXT | convert ipynb-to-r NOTEBOOK TEXT |
| 文本同步至notebook | convert py-to-ipynb TEXT | convert r-to-ipynb TEXT |
| 修复缺失cell ID | convert assign-ids TEXT | convert assign-ids TEXT |

表中命令前加 j-cli。Python导出必须给目标TEXT，R可省略而使用同名.R。混合有/无ID时按诊断修复，避免人为重建所有ID。转换的 --outputs preserve/clear-edited/clear-all 控制保留或清除旧输出，按实际命令帮助选择；转换本身不产生新执行结果。

R使用Jupytext percent格式，支持普通R及Markdown cell；混合语言magic或无法安全往返的源码会报错。遇到错误核对具体源码差异，保留原notebook后修正，禁止强制生成损坏代码。Rmd不在当前转换范围。

规范配对的同步可刷新Git基线；自定义目标路径用于导出。需要处理双侧修改时读 edit。

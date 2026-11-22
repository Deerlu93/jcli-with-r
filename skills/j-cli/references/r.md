# R 与 IRkernel

## 选择或创建会话

运行 `j-cli healthcheck`、`j-cli kernelspec list` 和 `j-cli session list --no-vars`。复用已有分析的 session；新建时选 language 为 R 的实际 kernelspec。以下假设名称为 ir：

```sh
j-cli --json session create --kernel ir --path analysis.ipynb
```

路径相对 server 根目录。下文以 SESSION 表示返回的 session_selector。文件命令使用客户端路径。

## 阅读和编辑

已有 notebook 可用 `j-cli convert ipynb-to-r analysis.ipynb` 生成配对脚本。下面是一个 analysis.R 示例，使用服务器端 SeuratObject 包的内置数据：

```r
# %%
obj <- SeuratObject::pbmc_small
dim(obj)
```

1. 用 `j-cli --json notebook summary analysis.R` 浏览各 cell 的包加载、函数定义、赋值及调用。普通 R 脚本也可查看摘要。用 `j-cli notebook show analysis.R --cell 0` 阅读原文。
2. 编辑文本时保留已有 cell ID。已启用配对 hooks 时检查同步结果；手动同步用 `j-cli convert r-to-ipynb analysis.R`。双侧有冲突时先用 `j-cli notebook map analysis.R` 检查对应关系。
3. 用 `j-cli exec SESSION --file analysis.R --cell 0 --timeout 60` 执行并更新配对 notebook。cell 从 0 开始；源码同步保留的旧输出需要重跑。临时查询可用 `j-cli exec SESSION --code 'dim(obj)'`。表格和图形由 IRkernel 原生输出。

## 从变量走到成员

| 想看什么 | 命令 |
|---|---|
| 当前变量与对象摘要 | `j-cli vars SESSION`，再用 `j-cli --json vars SESSION --name obj` |
| 根对象有哪些成员 | `j-cli --json vars SESSION --name obj --children` |
| assays 里有哪些成员 | `j-cli --json vars SESSION --name obj --path slot:assays --children` |
| 查看 RNA assay | `j-cli --json vars SESSION --name obj --path slot:assays --path name:RNA` |
| 读取前 5 个细胞的 metadata | `j-cli --json vars SESSION --name obj --path slot:meta.data --start 1 --limit 5` |

按上一步返回的真实名称继续查询。list 可用 index:1 选择第一项。成员或表格从 1 开始分页，每次最多 1000 项。普通 data.frame 可直接用 --name 配合 --start 和 --limit。返回结果只包含所选层或页。对象摘要中的 size_bytes 是 R 对整个选中对象的大小估算，大对象查询可能需要更长时间。

超时后用 `j-cli exec SESSION --code '1 + 1'` 验证恢复。需要中断计算时用 `j-cli kernel interrupt SESSION`。重启会丢失内存对象，先确认再用 `j-cli kernel restart SESSION`。保留用户的持久会话。

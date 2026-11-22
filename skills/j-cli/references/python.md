# Python 与 IPython

## 选择或创建会话

运行 `j-cli healthcheck`、`j-cli kernelspec list` 和 `j-cli session list --no-vars`。继续已有分析时复用目标 session。创建会话时用实际 Python kernelspec 名称和相对 server 根目录的 notebook 路径：

```sh
j-cli --json session create --kernel python3 --path analysis.ipynb
```

下文以 SESSION 表示返回的 session_selector。文件命令接收客户端路径。

## 阅读和编辑

已有 notebook 可用 `j-cli convert ipynb-to-py analysis.ipynb analysis.py` 生成配对脚本。新分析可创建以下 analysis.py：

```python
# %%
score = 6 * 7
score
```

1. 用 `j-cli --json notebook summary analysis.py` 查看每个 cell 的导入、定义、赋值和调用。用 `j-cli notebook show analysis.py --cell 0` 查看源码。
2. 编辑文本并保留已有 cell ID。启用配对 hooks 时检查同步结果；手动同步用 `j-cli convert py-to-ipynb analysis.py`。
3. 双侧均有改动时用 `j-cli notebook map analysis.py` 查看对应关系，解决冲突后再同步。同步源码后要重新执行才能更新旧输出。

## 执行与检查

```sh
j-cli exec SESSION --file analysis.py --cell 0
j-cli --json vars SESSION --name score
```

此例的值为 42。文件执行把结果写入配对 notebook；普通无 percent 标记的 Python 脚本可直接执行。cell 从 0 开始，范围 0:3 包括前三个 cell。临时计算可用 `j-cli exec SESSION --code 'score + 1'`。默认显示最后一个表达式；IPython 可用 `--display-mode all` 显示多个表达式。

`j-cli vars SESSION` 列出内存变量；支持调试协议的 kernel 可用 `--name score --rich` 检查对象。超时后用简短表达式验证同一会话能否继续。需要主动中断时用 `j-cli kernel interrupt SESSION`。重启会清空内存，先确认再用 `j-cli kernel restart SESSION`。后续分析可继续复用会话。

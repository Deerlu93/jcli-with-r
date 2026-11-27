# 执行与输出写回

先用 summary/show 读当前目标cell，明确用户需要的计算及依赖。SESSION来自目标notebook的实际会话，见 session/environment。设置合理时间预算；短查询和耗时分析使用不同预算。

```sh
j-cli exec SESSION --file FILE --cell CELL_SPEC --timeout SECONDS
j-cli exec SESSION --code 'EXPRESSION' --timeout SECONDS
```

--file执行磁盘源码。NOTEBOOK写回自己，percent文本写回配对.ipynb；每个完成的cell立即保存输出和execution_count。报错cell保存错误并停止后续cell。普通无percent标记Python脚本执行时不创建notebook；R文本按R percent codec处理。

--code在同一内存会话里执行临时表达式，返回结果但没有notebook写回目标。需要记录和复现的分析代码放入cell。执行后核对实际输出、计数和预期变量；不能以退出码成功代替内容检查。

## 语言显示

| Python / IPython | R / IRkernel |
|---|---|
| 默认 last_expr 显示最后表达式；all显示所有顶层表达式；last_expr_or_assign也显示最后赋值。用 --help核对可选值。 | 使用R原生表达式显示、warning/error、表格和绘图MIME。非默认IPython display mode会拒绝。 |
| 表或图变量作为cell末尾表达式可显示对象；循环中根据库的实际API显示。 | 普通顶层表达式可显示对象；函数/循环中的ggplot通常需要显式print。按包的公开API决定。 |

## 超时、中断与错误

省略 --timeout 时默认每cell10秒；显式设置时是本次所选cells共享的总预算。到期后中断正在执行的kernel并等待idle，报告TIMEOUT。此前变量和会话仍可查询；已执行语句可能已改变对象，先检查再决定重跑范围。

INTERRUPT_FAILED表示恢复尚未确认，先查session状态；需要时显式interrupt。重启丢失内存，仅在获授权时使用。普通执行错误应阅读完整错误和已保存结果，修正原因后继续，不能自动重启掩盖问题。

文件执行的 --json 输出为逐cell JSONL，成功末尾有汇总；失败会缺少成功汇总并返回非零。直接阅读优先人类输出。保存结果读取见 view，实时状态查询见 session。

执行返回的图片输出可包含临时文件path，直接用图片查看工具读取该路径。需要完整原始MIME时读保存的notebook。图片查看结束后仅清理本轮临时文件。

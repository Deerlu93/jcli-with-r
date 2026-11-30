# 查看、搜索与读取已有结果

这些操作无需活跃 kernel。先根据问题选择源代码、保存输出或实时变量；实时变量见 session。

## 源码定位

j-cli notebook summary FILE 给出 cell 索引、源码预览以及代码结构摘要。Python 和 R 都提取 imports、defines、writes、calls；R 的包加载来自静态语法。动态名称和运行后状态需要实际检查。

j-cli notebook show FILE --cell CELL_SPEC 读取完整源码，支持 code、markdown、raw cell。索引从0开始，3:7代表3、4、5、6。

## 搜索

将 SKILL_DIR 设置为本 skill 的真实绝对目录；先检查目标，再搜索，避免默认扫描整个磁盘：

```sh
rg --pre "$SKILL_DIR/scripts/rg_ipynb_preprocessor.py" -g '*.ipynb' 'PATTERN' TARGET
```

预处理器展示源码和已保存的文本输出，图片等二进制只显示说明。

## 保存输出

当前CLI的 notebook show 只显示源码。使用 nbformat 在客户端直接读当前 .ipynb 的 cells[INDEX].outputs 和 execution_count，不连接kernel。保留 output_type、data 中的 MIME 和 metadata；文本可能是分段数组。按问题读取有限cell和MIME，完整结果较大时分段查看。

HTML/SVG可按原文检查；查看PNG时从现有 image/png 数据解码为临时图片并用图片查看工具打开。保存输出可能早于最新源码，用执行计数和源码变更判断。检查结束清理本轮解码文件。

本版本没有 notebook outputs、notebook output、output show 或 output_manifest 接口。不要照用其他版本的这些命令；读取现有nbformat输出即可。

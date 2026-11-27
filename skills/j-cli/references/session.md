# 会话、kernel 与通用对象查询

## 选择目标会话

文件只读无需kernel。执行任务先确认用户意图和语言；用 session list --no-vars 查看名称、path、kernel、状态。绑定notebook用 session ensure NOTEBOOK；已有未绑定会话可按准确ID、唯一短ID或唯一名称选择。相同kernelspec不能证明是同一notebook。

已有文件用 j-cli kernelspec inspect-file FILE 查看声明的kernel_name和kernel_language，再与kernelspec list及目标会话核对。

需要新会话时，用 session create --kernel KERNEL --path SERVER_RELATIVE_NOTEBOOK；KERNEL来自kernelspec list的实际名称。--path相对Server根目录，重连同一path可复用。客户端FILE路径与Server path分别核对。

## 通用查询顺序

1. vars SESSION查看当前变量；--name NAME查询真实对象名。名称按字面值处理。
2. 查看类型/类、维度、摘要，按问题选择必要数据。大型对象避免完整print或转dense。
3. 特定包对象先确认class和包版本，再查已安装帮助/源码，使用公开accessor。未知成员不能凭包名猜结构。
4. 有界取值足以回答问题时停止；需要保留的调查计算放入notebook。

| 查询 | Python | R |
|---|---|---|
| 类型与结构表达式 | type(x)、getattr(x, "shape", None)、有限keys或切片 | class(x)、typeof(x)、names(x)、dim(x)、length(x) |
| 对象成员 | vars --name NAME；支持DAP的kernel可加 --rich | vars --name NAME --children 返回直接slot/list成员及可继续使用的path |
| 深层对象 | 用经核实的属性或公开API，通过exec --code执行有界表达式 | 重复 --path slot:MEMBER、name:MEMBER 或 index:POSITION；沿children返回值继续 |
| 表分页 | 根据实际库用有限行列切片；当前vars无Python行分页 | data.frame用 --start START --limit LIMIT；同样可用于嵌套data.frame |
| 自定义类 | 查类定义和公开方法，再有界调用 | S3/S4都先查类及公开方法；slot结构用于理解内部，accessor用于包语义操作 |
| 外部存储 | 检查实际路径、后端及有限数据读取 | 同样通过后端API有界读取，保留稀疏/延迟表示 |

表内表达式使用 exec --code；x替换为真实对象名。这是执行R/Python代码，可能触发自定义方法或惰性求值，按实际成本决定。R --name不求值active binding。R --rich返回普通对象信息。

R路径index和分页从1开始，默认每页100，上限1000。重名list成员按index查询。page.rows按列位置排列，保留重名列；NA为null，NaN/Inf等结合列类型解释。complex/list/custom列分页明确拒绝。size_bytes为R对整个选中对象的估算，大对象摘要也可能耗时。变量顺序不代表修改时间。

## 管理运行状态

kernel interrupt SESSION中断计算；kernel restart SESSION重启并清内存；session kill SESSION关闭会话。只清理任务授权的会话。超时后先在同一session做短查询验证并检查对象，再继续。

检查连接和启动见 setup；绑定环境变化见 environment。

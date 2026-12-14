# PV2-05a 最终暂存差异审查补充

此前 release-checks.json 的 diff_check=PASS 对应未暂存的已跟踪文档检查；最终暂存后，新文件也进入检查范围。

默认 git diff --cached --check 报告两项：dynamic_frontier_planner_v2.py:94、dynamic_frontier_planner_v3.py:73 各有末尾空行。它们是格式提示，不是安全或执行缺陷。为保留真实模型验收使用的冻结源码 SHA，明确接受为非阻断例外；未事后编辑 Prompt 或重新计算冻结 SHA。

单独检查其它空白问题通过（单次命令显式排除已审查的 blank-at-eof 项）。没有修改 Git 持久配置、测试断言、Gate 或阈值。默认检查结果保存在 final-diff-review.json，不宣称默认暂存检查无提示。其余受审改动均为本轮独立实现、测试、synthetic 证据和文档，旧 Runtime、Prompt、migrations 与历史资产未改。

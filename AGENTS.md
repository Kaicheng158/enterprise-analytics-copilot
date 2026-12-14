# Enterprise Analytics Copilot 开发规范

## 工作环境与目标

- AI Agent Engineering 优先，其次是 Analytics Copilot 的可操作产品闭环。沿用已有 Runtime，按实际价值引入框架。
- 在原始本地仓库和既有 Python、Docker、隔离 PostgreSQL 环境开发。模型迁移不改变环境。先查 Git 状态、实际代码、最新验收记录、冻结资产和预算 Ledger。保护未提交工作，禁止用长期副本代替原仓库。
- 相关低风险工作可合并推进。遇到真实阻断、重大架构决策、付费或生产风险再请求用户决定。

## 工程与验收

- LLM 只提出计划和解释。服务端授权、语义验证、执行控制，确定性工具计算。区分控制依赖与数据依赖，验证 Typed Result Reference、Dataset Revision 和 Receipt。
- 保留 Checkpoint、CAS、Fencing、Lease、Heartbeat、幂等性、人工协调与累计预算。用户澄清和未知调用协调分开处理。未知结果不得自动重发，重启、换版本、换分支不得重置预算。
- 版本化 Prompt、Schema、Plan、Policy、Evaluation 和 Evidence。保留历史 FAIL/BLOCKED。不得删测试、降低断言、关闭保护或用 Mock 证明真实模型能力。
- 默认使用合成数据，生产开关关闭。不得提交密钥、环境文件或真实客户数据。付费调用先冻结范围、请求数与预算并单独获得授权。生产发布另行授权。

## 每个有独立意义的步骤

1. 执行相关测试、失败归因、修复、必要回归与安全审查。涉及持久化、恢复和并发时必须验证隔离 PostgreSQL。保留测试命令、结果与限制。
2. 同步受影响的 README、Architecture、Product Roadmap、阶段设计、Evaluation 和验收文档。记录实现与动机、代码位置、执行链路、风险、Learning Gate 和下一步。
3. 检查暂存差异、敏感信息和 git diff --cached --check。提交信息用 build、add 或 complete 开头。提交并推送至原始 GitHub 仓库。阻断或未完成时使用持久化开发分支，明确标为检查点。
4. 阶段全部相关验收通过后同步 main。禁止强推或覆盖他人改动。核对 HEAD、当前分支、远端分支、origin/main 和工作区。网络或权限阻断时明确记录未推送状态，恢复后先核对远端再继续。

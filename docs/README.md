# ALDS 文档导航

[多人工作台首版范围](multi-user/README.md) · [技术设计](multi-user/design.md) · [实施与验收](multi-user/release.md)（已完成本地验收，内网未放行多人使用）

## 当前使用与交付

| 需要做什么 | 入口 |
|---|---|
| 了解临床业务 | [产品指南](product-guide.md) · [产品指南 PDF](ALDS-product-guide.pdf) · [页面与入口](architecture/frontend-pages.md) |
| 维护业务数据 | [主数据契约](data-contracts/dataset-contracts.md) · [初始化核对清单](data-contracts/主数据初始化核对清单.csv) · [模板](template/) |
| 核对选箱、报价和人工调整 | [业务规则](business-rules/business-review.md) · [三维装箱](packing3d.md) · [模拟与人工调整](business-rules/simulation-and-manual-adjustment.md) · [导出规范](delivery/export-spec.md) |
| 排查现行临床实现 | [应用边界](architecture/dual-workbench.md) · [持久化](architecture/persistence.md) · [API 契约](data-contracts/api-contracts.md) · [安全约束](delivery/security.md) |
| 构建和发布 UAT | [仓库入口](../README.md) · [离线部署](../packaging/offline/README.md) · [测试](../tests/README.md) · [发布自检](delivery/release-checklist.md) |
| 双分支开发 | [临床同步与独立发布](migration/clinical-sync.md) · [UAT 与原路线的差异](migration/dual-workbench.md) |

## 版本和历史依据

- [临床迁移 P1](migration/uat-clinical-p1.md)和[领域迁移](migration/domain-migration.md)记录代码来源。旧迁移编号与多人实施阶段相互独立。
- [v1.0 基线](v1.0-baseline.md)按历史提交阅读。[12-15 临床访谈与需求](requirements-archived/)保留讨论原文及当时取舍，不能直接用作当前验收条件。
- [12-19 商业化访谈需求](12-19%20物流约车系统逻辑与数据对接（需求清单）.md)和[新版商业化规划](business-rules/commercial-planning.md)用于后续商业化演进。UAT 当前仍运行[原商业化应用](../commercial-logistics/README.md)。

# 文档索引

本目录集中维护项目说明、业务术语、架构决策、数据库约定、接口协议和参考模板。

## 推荐阅读顺序

1. [项目了解路线图](guides/PROJECT_ONBOARDING.md)：先建立整体骨架和阅读顺序。
2. [代码详解](guides/CODEBASE_GUIDE.md)：按分层阅读模块、职责和数据流。
3. [业务术语表](GLOSSARY.md)：统一业务概念和使用边界。
4. [ADR 索引](adr/README.md)：查看已经确认的正式架构决策。
5. 按需要查阅数据库约定、设备协议和报告 CSV 参考。

## 目录分类

```text
docs/
├── README.md                         本索引
├── GLOSSARY.md                       业务术语表
├── guides/
│   ├── PROJECT_ONBOARDING.md         项目了解路线图
│   └── CODEBASE_GUIDE.md             代码与架构详解
├── adr/                              正式架构决策记录与索引
├── database/
│   ├── MES数据库总设计_外键统一代理键版 (1).xlsx（历史设计参考）
│   ├── 测试报告数据库约定.md
│   ├── 产品流转数据库约定.md
│   ├── 工艺配置数据库约定.md
│   ├── 功能模块配置数据库约定.md
│   └── 工位与看板状态数据库约定.md
├── protocols/
│   ├── 设备端API文档.md               设备端接口与调用顺序
│   ├── MES上传接口文档.md             V1.4 测试结果上传协议
│   └── mesUploadTestDataFormat.json  V1.4 请求体字段示例
└── report-csv/
    ├── database-to-csv-protocol.md    CSV 模板占位符与规则
    └── 示例模板.csv                   可直接参考的报告模板
```

## 各类文档负责什么

| 分类 | 负责内容 | 不负责内容 |
| --- | --- | --- |
| `guides/` | 项目定位、阅读路线、分层、目录、关键模块和业务流程 | 不重复保存正式 ADR 全文 |
| `GLOSSARY.md` | 业务术语、规范用词和避免使用的近义词 | 不写 API 路径和数据库表结构 |
| `adr/` | 难以逆转、需要解释原因的长期架构决策 | 不记录日常界面调整和临时实现细节 |
| `database/` | 当前表职责、字段顺序、当前态与历史边界、数据关系；历史 xlsx 仅作参考，不再作为事实源 | 不维护接口业务码 |
| `protocols/` | 设备端调用、上传协议、请求响应和幂等规则 | 不定义内部表结构细节 |
| `report-csv/` | 模板格式、字段占位符、计算规则和示例 | 不直接访问数据库 |

## 维护规则

- 正式架构取舍写入 `docs/adr/`，新编号递增，并同步 [ADR 索引](adr/README.md)。
- 术语变化同步 [业务术语表](GLOSSARY.md)。
- 数据库结构或字段变化同步 `database/` 对应文档。
- 设备接口或上传报文变化同步 `protocols/` 对应文档和示例 JSON。
- 页面入口、分层、关键流程变化同步 guides、根 README 和 `.context/architecture.md`。
- 具体实现踩坑放在 `.context/gotchas.md`，接口细节放在 `.context/api_notes.md`，不复制进正式文档。

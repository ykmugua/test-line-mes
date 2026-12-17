# ADR-0011 分层职责与依赖方向

## 状态

Accepted

## 背景

随着设备接口、管理页面、上报、入站、解锁和统计逻辑增多，如果路由、业务规则和 SQL 混在同一层，会形成难以测试和复用的耦合。

## 决策

系统按以下方向组织依赖：

```text
api/routers -> services -> application -> domain
                     \-> repositories -> engine -> SQLite
```

- `api/` 负责协议参数、请求模型、响应转换和异常映射，不承载业务流程或 SQL。
- `services/` 是业务入口与输入校验层，组合应用用例和仓储调用。
- `application/` 编排多步骤业务用例与事务边界。
- `domain/` 只保留不依赖框架和数据库的稳定业务规则。
- `repositories/` 是唯一允许构造和执行 SQL 的目录；`engine.py` 维护表定义和连接。
- 页面通过同源 HTTP/WebSocket 访问后端，不直接依赖服务或仓储。

## 后果

- 业务规则可以独立测试，数据库实现和 HTTP 协议变化不会直接扩散到领域层。
- 新增流程卡控需按性质归位：协议校验放 API，外部状态检查放 services/application，稳定规则才放 domain。
- 架构测试约束 SQL 只出现在 repositories/engine，避免边界退化。

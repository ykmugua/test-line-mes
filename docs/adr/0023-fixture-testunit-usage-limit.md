# ADR-0023 治具测试单元使用次数与次数上限

## 状态

Accepted

## 背景

一个治具包含多个测试单元，每个测试单元在实际使用中都有独立的寿命和更换周期。现场需要记录每个测试单元的累计使用次数，并在达到上限后阻止继续进站使用；同时根据此前约定，禁用或不可用状态只在进站校验中拦截，不应阻断测试开始、测试结束和测试报告上传。

现有 `test_records` 可以追溯每条测试报告，但不足以直接表达当前维护周期内的使用次数；需要为每个治具测试单元保存可维护的计数和次数上限。

## 决策

- 在 `fixture_testunit_states` 增加：
  - `usage_count INTEGER NOT NULL DEFAULT 0`
  - `max_usage_count INTEGER NULL`
  - 约束：`usage_count >= 0`；`max_usage_count IS NULL OR max_usage_count > 0`；`max_usage_count` 为空表示不限次数。
- 使用次数按 `fixture_id + fixture_unit_no` 独立统计，不按治具整体合并。
- 每次成功写入一条新的 `/api/v1/test-results` 报告时，对报告对应的 `fixture_id + fixture_unit_no` 增加 1 次；PASS/FAIL 都计入，一条整单报告只计 1 次，不按 `details` 明细条数重复计数。重复幂等上传不增加。
- 报告上传不因测试单元达到使用次数上限而拦截；上限只阻止新的进站使用。
- 达到上限的判定为 `max_usage_count IS NOT NULL AND usage_count >= max_usage_count`。该状态只在 `/api/workpiece/check-in` 拦截，不自动修改 `fixture_testunit_states.enabled`；`test-start`、`test-end`、`/api/v1/test-results` 不做使用次数拦截。
- `fixture_testunit_states.enabled` 仍表示人工启停状态，`fixtures.enabled` 表示治具主数据总开关；使用次数上限是独立的派生限制状态。
- 页面接口：
  - `GET /api/ui/master` 的 `fixtures[].testunit_states` 返回 `fixture_unit_no / enabled / usage_count / max_usage_count / usage_limit_reached`。
  - `PATCH /api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/usage-limit` 设置或清除次数上限。
  - `POST /api/ui/fixtures/{fixture_code}/testunits/{fixture_unit_no}/usage/reset` 将使用次数重置为 0，保留启用状态和上限。
- 工艺与资源 → 治具列表显示各测试单元使用次数合计和达到上限单元数量；设置单元弹窗显示每个测试单元的已用次数、上限输入框和重置按钮。重置与限制维护沿用 `admin/engineer` 编辑权限。
- `fixtures.unit_count` 缩小时沿用测试单元状态清理规则，删除超出范围的 `fixture_testunit_states` 行及其使用次数/上限；重新增加单元时从 0 次、不限次数开始，历史测试报告仍保留在 `test_records`。

## 后果

- 每个治具测试单元都有独立的寿命计数，可按单元维护和重置。
- 使用次数统计以成功写入的唯一整单报告为准，重复上传不会造成重复计数。
- 达到次数上限后只影响进站校验，不会自动覆盖人工启停状态，也不会阻断设备测试生命周期和报告上传。

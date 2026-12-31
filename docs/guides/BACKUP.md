# MES 数据库备份与恢复

本项目为单一 SQLite 数据库 `data/mes.db` 提供定期备份机制。数据库运行在 WAL 模式，备份使用 SQLite 在线备份 API 生成一致快照，不直接复制正在写入的 `mes.db` 文件。

## 备份策略

- **日级滚动快照**：每天生成 `backups/mes-YYYYMMDD-HHmmss.db`，默认保留 30 天。清理时仅根据文件名中的日期判断，只删除本机制生成的 `mes-YYYYMMDD-HHmmss.db`。
- **月级目录快照**：每月首次备份时创建 `backups/monthly/YYYY-MM/`，永久保留，不参与自动清理。当月目录已存在时不会覆盖。
- 月级快照包含：
  - `mes.db`：由当次生成的日级快照复制而来；
  - `programs/`：程序包目录（存在时复制）；
  - `db_to_csv_template/`：CSV 导出模板目录（存在时复制）。
- 备份目录不会包含 `data/backups/` 自身、SQLite 的 `-wal`/`-shm` 文件、历史 `*.bak` 文件或其它无关文件。
- 月级目录先在同级临时目录中生成，再通过 rename 原子切换为正式目录，避免产生半成品。
- 备份日志会记录当前备份根目录的总占用，但只记录、不按占用清理历史备份。

目录结构示例：

```text
data/
  mes.db
  programs/
  db_to_csv_template/
  backups/
    mes-20261231-020000.db
    mes-20270101-020000.db
    monthly/
      2026-12/
        mes.db
        programs/
        db_to_csv_template/
      2027-01/
        mes.db
        ...
```

## 环境变量

| 环境变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MES_DATA_DIR` | `<项目根>/data` | MES 数据根目录，也是默认备份根目录的上级目录 |
| `MES_DB_PATH` | `<MES_DATA_DIR>/mes.db` | 单一 SQLite 数据库路径 |
| `MES_BACKUP_DIR` | `<MES_DATA_DIR>/backups` | 备份根目录 |
| `MES_BACKUP_KEEP_DAYS` | `30` | 日级快照保留天数，必须为非负整数 |

月级快照会从 `MES_DATA_DIR` 下查找 `programs/` 和 `db_to_csv_template/`；程序目录沿用 `MES_PROGRAM_DIR` 的配置规则。

## 手动备份

在项目根目录执行 PowerShell 封装脚本：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\backup.ps1
```

`scripts/backup.ps1` 会检查 `.venv\Scripts\python.exe`、切换到项目根目录，并透传备份命令的退出码。成功退出码为 `0`，失败为非 `0`。

也可以直接调用 Python 模块：

```powershell
.\.venv\Scripts\python.exe -m py_server.backup
```

需要临时指定其它目录时，可先设置环境变量（示例仅用于临时验证，不要指向正在使用的真实数据库）：

```powershell
$env:MES_BACKUP_DIR = "D:\mes-backups"
$env:MES_BACKUP_KEEP_DAYS = "30"
.\.venv\Scripts\python.exe -m py_server.backup
```

备份成功时，标准输出会给出日级快照路径、`quick_check` 结果、月级快照状态、清理数量和当前备份根占用。

## Windows 任务计划管理

任务管理脚本 `scripts\backup-task.ps1` 需在**管理员 PowerShell** 中手动执行。任务默认名称为 `MES 每日备份`，默认每天 `02:00` 运行，并启用“错过后尽快补跑”（`StartWhenAvailable`）。

```powershell
# 安装；重复安装会覆盖更新，不会产生重复任务
.\scripts\backup-task.ps1 -Action install

# 指定每天运行时间；修改时间时重新 install 即可
.\scripts\backup-task.ps1 -Action install -At "03:30"

# 指定自定义任务名称
.\scripts\backup-task.ps1 -Action install -TaskName "MES 备份"

# 查看任务状态和下次运行时间
.\scripts\backup-task.ps1 -Action status

# 暂停（禁用）备份
.\scripts\backup-task.ps1 -Action disable

# 恢复（启用）备份
.\scripts\backup-task.ps1 -Action enable

# 删除任务
.\scripts\backup-task.ps1 -Action remove
```

安装后的计划任务动作等价于：

```text
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "<项目根>\scripts\backup.ps1"
```

对不存在的任务执行 `status`、`enable`、`disable` 或 `remove` 时，脚本会输出中文提示，不会产生错误退出。

## 日志与完整性检查

- 日志追加写入 `logs/<yyyy-MM-dd>/backup.log`，日期按备份运行时间生成。
- 日志包含：开始/结束状态、日级快照路径与大小、`quick_check` 结果、是否新建月级快照、日级清理删除列表、当前备份根总占用。
- 日级快照写入前先放在临时文件，`PRAGMA quick_check` 必须返回 `ok` 后才原子重命名为正式文件。
- 月级快照复制完成后也会检查 `mes.db` 的 `quick_check`，失败时不会发布当月目录。
- 任意异常都会写入 `backup.log`，备份命令返回非 `0`。

## 恢复步骤

恢复前必须先停止 MES 服务，确保 SQLite 没有活动写入连接，并建议先保留一份当前 `data/` 以便回退。

### 从日级快照恢复

1. 停止服务：

   ```powershell
   .\scripts\stop.ps1
   ```

2. 选择一个完整有效的日级快照，替换 `data\mes.db`，并删除残留的 WAL/SHM 文件：

   ```powershell
   $snapshot = "data\backups\mes-20261231-020000.db"
   Copy-Item -LiteralPath $snapshot -Destination "data\mes.db" -Force
   Remove-Item -LiteralPath "data\mes.db-wal", "data\mes.db-shm" -Force -ErrorAction SilentlyContinue
   ```

3. 启动服务：

   ```powershell
   .\scripts\start.ps1
   ```

4. 验证服务与数据：

   - 访问健康检查和 Web UI；
   - 检查关键业务数据是否存在；
   - 查看 `logs/<yyyy-MM-dd>/` 下的服务日志确认无异常。

### 从月级快照恢复

1. 停止服务：

   ```powershell
   .\scripts\stop.ps1
   ```

2. 将目标月份目录的内容整体拷回 `data\`（包含 `mes.db`、`programs`、`db_to_csv_template`），并删除数据库残留的 WAL/SHM：

   ```powershell
   $monthDir = "data\backups\monthly\2026-12"
   Copy-Item -Path "$monthDir\*" -Destination "data\" -Recurse -Force
   Remove-Item -LiteralPath "data\mes.db-wal", "data\mes.db-shm" -Force -ErrorAction SilentlyContinue
   ```

3. 启动服务并验证：

   ```powershell
   .\scripts\start.ps1
   ```

   然后检查服务健康状态、Web UI 和关键业务数据。

> 注意：恢复时不要只覆盖 `mes.db` 而保留旧服务的 `-wal`/`-shm`，否则 SQLite 可能把旧 WAL 应用到恢复后的数据库。务必在停服务后删除这两个文件。
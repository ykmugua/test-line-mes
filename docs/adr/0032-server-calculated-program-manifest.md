# ADR-0032 服务端计算程序清单与统一 Python 算法

## 状态

Accepted

## 背景

旧流程要求上传方先运行 PowerShell 生成 `manifest-sha256.json`，再由页面解析 JSON 并随程序压缩包提交 `manifestHash`。该流程存在多个不一致来源：上传方可填入任意指纹、PowerShell 与设备端算法容易漂移、页面需要维护额外 JSON 上传交互，且旧 ZIP 与历史程序版本持续扩大兼容面。程序内容指纹应由 MES 服务端根据上传内容统一计算，并与压缩包下载完整性校验值保持分离。

## 决策

程序版本上传协议只接受 `.7z` 压缩包，不兼容旧 ZIP 或带 `manifest_hash` 表单字段的旧协议。上传的 `.7z` 原样保存到 `data/programs`，命名为 `{program_code}_{program_name}_{program_version}.7z`；`program_versions.sha256` 保存上传压缩包本身的 SHA-256。服务端不重打包，也不向压缩包内写入 manifest 文件。压缩包根目录就是程序根目录，不剥离唯一的顶层文件夹。

服务端使用 Python 的 `py7zr` 在临时目录解压 `.7z`，不调用 shell。解压前后都校验危险路径、绝对路径、盘符路径、符号链接或特殊成员，以及单文件不超过 200MB、解压后总大小不超过 500MB、文件数不超过 2000 的限制；无论成功失败都清理临时目录。写入版本和程序文件前完成验证，失败时不留下文件、版本或临时目录。

程序清单算法集中在单文件 `src/py_server/domain/program_manifest.py`，只使用 Python 标准库，供服务端与设备端后续复用。算法递归扫描解压目录：忽略根目录 `manifest-sha256.json`；路径统一为 `/` 的相对路径；每个文件计算大写 SHA-256；按 Python 默认 `sorted()`（区分大小写、按码点）排序；将 `path:sha256` 以 `\n` 连接且末尾无换行；对 UTF-8 字节计算 SHA-256 并大写，得到 `manifestHash`。返回完整 `{fileCount, manifestHash, files}`，并同时写入 `program_versions.manifest_hash` 与 `program_versions.manifest_json`。`/api/ui/master` 只提供文件数，完整清单通过独立接口读取；设备 `GET /api/program` 返回 `manifest` 对象并保留 `manifest_hash`，没有清单的旧版本返回 `manifest: null`。

`scripts/sha256-generator` 改为 Python 生成与校验脚本并复用同一算法文件。旧 PowerShell 生成流程删除；旧版本不迁移、不回填 `manifest_json`，也不做旧版协议兼容。

## 理由

- 服务端以实际收到的压缩包内容为准，避免客户端提交的 `manifestHash` 与压缩包内容不一致。
- 同一份纯标准库算法文件可由服务端、脚本和设备端复用，消除跨语言与跨工具实现差异。
- 原始 `.7z` 不改写，压缩包 SHA-256 与程序内容指纹职责清晰。
- 将解压安全限制集中到服务端入口，避免依赖上传方打包方式或外部解压工具。
- 明确不兼容旧协议，避免继续维护 JSON 上传、ZIP 发布和历史指纹回填分支。

## 后果

- 服务端新增 `py7zr` 运行时依赖，并在上传请求内同步解压和计算清单；超限压缩包由明确错误拒绝。
- `program_versions` 新增 `manifest_json` 列，启动迁移会为已有库补列并重建列顺序；旧记录该列为 `NULL`，`manifest_hash` 保留但不会补算，因此旧版本在设备接口返回 `manifest: null`。
- 页面只接受 `.7z`，移除 manifest-sha256 输入框与 JSON 上传卡片，新增文件数展示和独立清单弹窗。
- 上传方需在程序文件夹内全选后压缩为 `.7z`；若压缩包包含根目录 `manifest-sha256.json`，服务端计算时会忽略，但不会修改压缩包本身。
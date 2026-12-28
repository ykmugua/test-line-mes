# 程序清单生成与校验

这两个脚本直接复用 `src/py_server/domain/program_manifest.py` 的同一套算法，供程序制作者在上传前生成或核对 `manifest-sha256.json`。

## 生成

```powershell
.\.venv\Scripts\python.exe scripts\sha256-generator\generate_manifest.py <程序根目录>
```

默认在程序根目录写出 `manifest-sha256.json`；该根目录清单在上传或再次计算时会被忽略。

## 校验

```powershell
.\.venv\Scripts\python.exe scripts\sha256-generator\verify_manifest.py <程序根目录>
```

也可以显式传入清单路径：

```powershell
.\.venv\Scripts\python.exe scripts\sha256-generator\verify_manifest.py <程序根目录> <manifest-sha256.json>
```

## 打包提示

进入程序文件夹后全选压缩为 `.7z`。压缩包根目录就是程序根目录，服务端不会剥离唯一的顶层文件夹；服务端只接受 `.7z`，并自动计算 `manifestHash`。
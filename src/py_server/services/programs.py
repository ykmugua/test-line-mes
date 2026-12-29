"""程序主数据、版本发布与设备程序可信性查询。"""

from __future__ import annotations

import json

from .. import constants, db
from ..application import feature_modules as _feature_uc
from ..application import report_program_status as _report_program_status_uc
from ..repositories import binding_repo, master_data_repo, program_download_repo, program_files, workpiece_checkin_repo
from ..repositories.base import Conn
from typing import Iterable
from .common import NotFoundError, ServiceError, ValidationError, _clean_sha256, _clean_text, _clean_url, _read, _tx


def _try_binding(conn: Conn, device_id: str, product: str | None):
    """执行 try_binding。"""
    return binding_repo.try_binding(conn, device_id, product)


def _binding_count(conn: Conn, device_id: str) -> int:
    """执行 binding_count。"""
    return binding_repo.binding_count(conn, device_id)


def _binding_or_404(conn: Conn, device_id: str, product: str | None):
    """执行 binding_or_404。"""
    binding = _try_binding(conn, device_id, product)
    if binding is None:
        if not product and _binding_count(conn, device_id) > 1:
            raise ValidationError(f"设备 {device_id} 绑定了多个产品，请指定 product")
        suffix = f"、产品 {product}" if product else ""
        raise NotFoundError(f"设备 {device_id}{suffix} 未配置程序绑定")
    return binding


def _resolve_product(
    conn: Conn, device_id: str, product: str | None, workpiece_product: str | None
) -> str:
    """执行 resolve_product。"""
    if workpiece_product:
        return str(workpiece_product).strip()
    if product:
        return str(product).strip()
    products = binding_repo.binding_products(conn, device_id)
    return products[0] if len(products) == 1 else ""


def list_bindings() -> list[dict]:
    """列出bindings。"""
    return binding_repo.list_bindings()


def replace_bindings(rows: Iterable[dict]) -> int:
    """替换bindings。"""
    cleaned: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for index, raw in enumerate(rows, start=1):
        device_id = _clean_text(raw.get("device_id"), f"第 {index} 行设备标识")
        product = _clean_text(raw.get("product"), f"第 {index} 行产品型号")
        version = _clean_text(
            raw.get("program_version"), f"第 {index} 行程序版本", max_len=64
        )
        download_url = _clean_url(raw.get("download_url"))
        sha256 = _clean_sha256(raw.get("sha256"), f"第 {index} 行 SHA256")
        key = (device_id, product)
        if key in seen:
            raise ValidationError(
                f"第 {index} 行：设备 {device_id} + 产品 {product} 重复"
            )
        seen.add(key)
        cleaned.append(
            {
                "device_id": device_id,
                "component_code": product,
                "program_code": product,
                "product": product,
                "program_version": version,
                "download_url": download_url,
                "sha256": sha256,
            }
        )
    with _tx() as conn:
        binding_repo.replace_bindings(conn, cleaned, db.utc_now_iso())
    return len(cleaned)


def upsert_binding(device_id, product, program_version, download_url, sha256) -> dict:
    """新版设计不保存程序绑定，返回兼容记录。"""
    return {
        "device_id": device_id,
        "product": product,
        "program_version": program_version,
        "download_url": download_url,
        "sha256": sha256,
        "updated_at": db.utc_now_iso(),
    }


def create_program(program_code, program_name, enabled=True, remark="") -> dict:
    """新增程序主数据，不创建程序版本。"""
    require_program_manage()
    program_code = _clean_text(program_code, "程序号").strip()
    program_name = _clean_text(program_name, "程序名").strip()
    if not program_code:
        raise ServiceError("程序号不能为空")
    if not program_name:
        raise ServiceError("程序名不能为空")
    with _tx() as conn:
        if master_data_repo.find_program_by_code(conn, program_code) is not None:
            raise ServiceError("程序号已存在")
        master_data_repo.create_program_master(
            conn,
            program_code,
            program_name,
            enabled=enabled,
            remark=remark or "",
        )
    return {"program_code": program_code, "program_name": program_name}


def publish_program_file(
    program_code, program_version, filename, content,
    version_description="", enabled=True,
) -> dict:
    """校验并原样保存 .7z，服务端计算程序清单后写入已有程序的版本。"""
    require_program_manage()
    program_code = _clean_text(program_code, "程序号").strip()
    program_version = _clean_text(program_version, "程序版本").strip()
    if not str(filename or "").lower().endswith(constants.PROGRAM_ARCHIVE_SUFFIX):
        raise ValidationError("程序版本仅支持 .7z 压缩包")
    with _read() as conn:
        program = master_data_repo.find_program_by_code(conn, program_code)
    if program is None:
        raise ServiceError("程序号不存在")
    program_name = program["program_name"]
    try:
        manifest = program_files.calculate_archive_manifest(content)
    except program_files.ProgramFileError as exc:
        raise ValidationError(str(exc)) from exc
    manifest_hash = str(manifest["manifestHash"])
    manifest_json = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
    saved = program_files.save_program_file(
        program_code=program_code,
        program_name=program_name,
        program_version=program_version,
        content=content,
    )
    try:
        with _tx() as conn:
            master_data_repo.upsert_program_version_for_publish(
                conn, program_code, program_version,
                sha256=saved["sha256"],
                manifest_hash=manifest_hash,
                manifest_json=manifest_json,
                download_url=saved["url"],
                version_description=version_description or "",
                enabled=enabled,
            )
    except Exception:
        program_files.restore_program_file(saved)
        raise
    program_files.finalize_program_file(saved)
    saved.pop("_backup_path", None)
    return {
        "program_code": program_code,
        "program_name": program_name,
        "program_version": program_version,
        "stored_path": saved["stored_path"],
        "url": saved["url"],
        "sha256": saved["sha256"],
        "manifest_hash": manifest_hash,
        "file_count": manifest["fileCount"],
    }


def get_program_version_manifest(version_id: int) -> dict:
    """读取程序版本的完整清单；旧版本没有 manifest_json 时返回 404。"""
    with _read() as conn:
        row = master_data_repo.find_program_version_by_id(conn, int(version_id))
    if row is None:
        raise NotFoundError(f"程序版本 {version_id} 不存在")
    raw = row.get("manifest_json")
    if not raw:
        raise NotFoundError(f"程序版本 {version_id} 暂无程序清单")
    try:
        manifest = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise ServiceError("程序清单数据无效") from exc
    if not isinstance(manifest, dict):
        raise ServiceError("程序清单数据无效")
    return manifest


def _parse_manifest_json(raw) -> dict | None:
    """解析已存储的程序清单；旧版本无数据或数据损坏时按无清单处理。"""
    if not raw:
        return None
    try:
        manifest = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return manifest if isinstance(manifest, dict) else None


def record_program_pull(device_id: str, product: str | None) -> dict:
    """兼容旧调用：返回当前程序信息。"""
    return get_program_for_device(device_id, product)


def require_program_manage() -> None:
    """程序管理写接口与版本上传的能力门禁。"""
    _feature_uc.assert_feature_enabled("program_manage")


def _program_response(device_id: str, product: str | None, row: dict | None) -> dict:
    """把程序候选行规范为设备端 /api/program 响应体（旧字段 + 新字段）。"""
    if row is None:
        return {
            "device_id": device_id,
            "product": product or "",
            "program_code": "",
            "program_plan_name": "",
            "program_version": "",
            "sha256": "",
            "manifest_hash": "",
            "manifest": None,
            "download_url": "",
        }
    return {
        "device_id": device_id,
        "product": product or row.get("program_name") or "",
        "program_code": row.get("program_code") or "",
        "program_plan_name": row.get("program_plan_name") or "",
        "program_version": row.get("program_version") or "",
        "sha256": row.get("sha256") or "",
        "manifest_hash": row.get("manifest_hash") or "",
        "manifest": _parse_manifest_json(row.get("manifest_json")),
        "download_url": row.get("download_url") or "",
    }


def _resolve_explicit_program(
    conn: Conn,
    *,
    enabled_only: bool,
    program_code: str | None,
    program_version: str | None,
    program_plan_name: str | None,
) -> dict:
    rows = program_download_repo.list_version_candidates(
        conn,
        enabled_only=enabled_only,
        program_code=(program_code or "").strip() or None,
        program_version=(program_version or "").strip() or None,
        program_plan_name=(program_plan_name or "").strip() or None,
    )
    if not rows:
        raise ValidationError("未找到匹配的程序、版本或程序计划")
    if len(rows) > 1:
        raise ValidationError("匹配到多个程序版本，请提供更明确的程序号、版本或程序计划")
    return rows[0]


def get_program_for_device(
    device_id: str,
    product: str | None = None,
    *,
    component_code: str | None = None,
    process_code: str | None = None,
    step_no: str | None = None,
    barcode: str | None = None,
    program_code: str | None = None,
    program_version: str | None = None,
    program_plan_name: str | None = None,
) -> dict:
    """读取设备程序信息。

    - ``program.download.resolve_by_binding`` 关闭：保持旧 device_id + product 逻辑，
      product 过滤 programs.program_name 并取最新版本；
    - 开启：按显式程序标识 → 设备型号 + 组件 + 工艺/工序绑定 → barcode 当前流程
      → 设备型号/组件唯一绑定的顺序解析，无匹配或多匹配返回明确业务错误。
    """
    device_id = _clean_text(device_id, "设备标识")
    _feature_uc.assert_feature_enabled("program_download")

    requested_process = str(process_code or "").strip()
    requested_step = str(step_no or "").strip()
    requested_component = str(component_code or "").strip()

    with _read() as conn:
        initial_modules = _feature_uc.resolve_feature_modules(
            process_code=requested_process,
            step_no=requested_step,
            conn=conn,
        )
        flow_enabled = bool(initial_modules["flow"].effective)
        resolved_component = requested_component
        resolved_process = requested_process
        resolved_step = requested_step
        barcode_value = str(barcode or "").strip()

        # barcode 只在 flow 开启时读取当前流转流程；它可补充组件/工艺/工序上下文。
        if barcode_value and flow_enabled and (not resolved_component or not resolved_process or not resolved_step):
            active = workpiece_checkin_repo.find_active_product(conn, barcode_value)
            if active is not None:
                resolved_component = resolved_component or str(active.get("componentcode") or "")
                resolved_process = resolved_process or str(active.get("process_code") or "")
                resolved_step = resolved_step or str(active.get("current_step") or "")

        modules = _feature_uc.resolve_feature_modules(
            process_code=resolved_process,
            step_no=resolved_step,
            conn=conn,
        )
        enabled_only = bool(modules["program.download.enabled_only"].effective)
        resolve_by_binding = bool(
            modules["program.download.resolve_by_binding"].effective
        )

        if not resolve_by_binding:
            # 旧逻辑继续按 product 过滤 programs.program_name，并取最新启用版本。
            rows = master_data_repo.list_program_versions_for_device(
                conn, product, enabled_only=enabled_only
            )
            return _program_response(device_id, product, rows[0] if rows else None)

        explicit = any(
            str(value or "").strip()
            for value in (program_code, program_version, program_plan_name)
        )
        if explicit:
            row = _resolve_explicit_program(
                conn,
                enabled_only=enabled_only,
                program_code=program_code,
                program_version=program_version,
                program_plan_name=program_plan_name,
            )
            return _program_response(device_id, product, row)

        if barcode_value and not flow_enabled and not resolved_component and not requested_process and not requested_step:
            raise ValidationError("工件流转功能已关闭，无法按 barcode 当前流程解析程序")

        device = master_data_repo.find_device_by_code(conn, device_id)
        if device is None or int(device.get("deleted") or 0) != 0:
            raise ValidationError(f"设备 {device_id} 未注册")
        device_model = str(device.get("device_model") or "").strip()
        if not device_model:
            raise ValidationError(f"设备 {device_id} 缺少设备型号配置")

        if not resolved_component:
            raise ValidationError("按绑定解析程序需要 component_code 或 barcode 当前流程")

        if resolved_process and resolved_step:
            rows = program_download_repo.list_binding_candidates(
                conn,
                device_model=device_model,
                component_code=resolved_component,
                process_code=resolved_process,
                step_no=resolved_step,
                enabled_only=enabled_only,
            )
            if not rows:
                raise ValidationError(
                    f"未找到组件 {resolved_component} 在工艺 {resolved_process} 工序 {resolved_step} 设备型号 {device_model} 下的程序绑定"
                )
            if len(rows) > 1:
                raise ValidationError("当前工序匹配到多个组件程序绑定")
            return _program_response(device_id, product, rows[0])

        rows = program_download_repo.list_binding_candidates(
            conn,
            device_model=device_model,
            component_code=resolved_component,
            enabled_only=enabled_only,
        )
        if not rows:
            raise ValidationError(
                f"未找到设备型号 {device_model} 组件 {resolved_component} 的程序绑定"
            )
        if len(rows) > 1:
            raise ValidationError("匹配到多个组件程序绑定，请提供工艺和工序")
        return _program_response(device_id, product, rows[0])


def resolve_program_download(filename: str):
    """校验文件名属于未删除且启用的程序版本后，解析磁盘文件路径。"""
    _feature_uc.assert_feature_enabled("program_download")
    safe_name = str(filename or "").strip()
    if not safe_name:
        raise NotFoundError("程序文件不存在")
    with _read() as conn:
        row = program_download_repo.find_downloadable_version_by_filename(conn, safe_name)
    if row is None:
        raise NotFoundError("程序文件不存在或版本不可用")
    target = program_files.resolve_download(safe_name)
    if target is None:
        raise NotFoundError("程序文件不存在")
    return target


def report_program_status(
    device_id, product, reported_version, reported_manifest_hash=None, sha256_ok=None
) -> dict:
    """上报program_status。"""
    device_id = _clean_text(device_id, "设备标识")
    version = (reported_version or "").strip()
    manifest_hash = (reported_manifest_hash or "").strip().upper()
    now = db.utc_now_iso()
    with _read() as conn:
        binding = _try_binding(conn, device_id, product)
        count = _binding_count(conn, device_id)
    trusted, reasons, resolved_product = (
        _report_program_status_uc.evaluate_program_status(
            binding=binding,
            binding_count=count,
            product=product,
            reported_version=reported_version,
            reported_manifest_hash=manifest_hash,
            sha256_ok=sha256_ok,
        )
    )
    return _report_program_status_uc.execute(
        device_id=device_id,
        product=product,
        reported_version=reported_version,
        reported_manifest_hash=manifest_hash,
        sha256_ok=sha256_ok,
        binding=binding,
        binding_count=count,
        reasons=reasons,
        trusted=trusted,
        resolved_product=resolved_product,
        version=version,
        manifest_hash=manifest_hash,
        now=now,
    )


def program_drift() -> list[dict]:
    """执行 program_drift。"""
    rows = binding_repo.program_drift()
    drifts: list[dict] = []
    for row in rows:
        item = dict(row)
        reasons: list[str] = []
        if not item["reported_version"]:
            reasons.append("设备未上报程序版本")
        elif item["reported_version"] != item["program_version"]:
            reasons.append(
                f"版本 {item['reported_version']} ≠ 绑定 {item['program_version']}"
            )
        if (
            item["reported_sha256"]
            and item["reported_sha256"].lower() != item["sha256"].lower()
        ):
            reasons.append("校验和不一致")
        if item["program_ok"] == 0:
            reasons.append("设备自检校验失败")
        item["drift_reason"] = "；".join(reasons) or "设备上报异常"
        drifts.append(item)
    return drifts


def list_program_pulls(limit: int = 50) -> list[dict]:
    """列出program_pulls。"""
    return binding_repo.list_pull_logs(limit=limit)


def list_program_status_logs(limit: int = 50) -> list[dict]:
    """列出program_status_logs。"""
    return binding_repo.list_status_logs(limit=limit)

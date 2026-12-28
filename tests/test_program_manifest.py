"""服务端程序清单算法、上传安全限制、设备协议与迁移回归测试。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from sqlalchemy import create_engine, text

from py_server import config
from py_server.domain.program_manifest import calculate_manifest
from py_server.repositories import program_files, schema_migration_repo
from py_server.repositories.base import Conn, with_read_conn
from tests.helpers import make_7z


def _expected_manifest(entries: dict[str, bytes | str]) -> dict:
    """按需求公式独立计算期望清单，忽略根目录 manifest-sha256.json。"""
    files = []
    for path, content in entries.items():
        if path == "manifest-sha256.json":
            continue
        payload = content.encode("utf-8") if isinstance(content, str) else content
        files.append({"path": path, "sha256": hashlib.sha256(payload).hexdigest().upper()})
    files.sort(key=lambda item: item["path"])
    concat = "\n".join(f"{item['path']}:{item['sha256']}" for item in files)
    return {
        "fileCount": len(files),
        "manifestHash": hashlib.sha256(concat.encode("utf-8")).hexdigest().upper(),
        "files": files,
    }


def _create_program(client, code: str, name: str) -> None:
    created = client.post(
        "/api/ui/programs",
        data={"program_code": code, "program_name": name, "enabled": "true", "remark": ""},
    )
    assert created.status_code == 200, created.text


def _upload(client, *, code: str, version: str, archive: bytes, filename: str = "program.7z"):
    return client.post(
        "/api/ui/program-versions",
        data={
            "program_code": code,
            "program_version": version,
            "version_description": f"{version} 说明",
            "enabled": "true",
        },
        files={"file": (filename, archive, "application/x-7z-compressed")},
    )


def _version_count(code: str) -> int:
    with with_read_conn() as conn:
        row = conn.execute(
            text(
                "SELECT COUNT(*) FROM program_versions pv "
                "JOIN programs p ON p.id = pv.program_id "
                "WHERE p.program_code = :code"
            ),
            {"code": code},
        ).fetchone()
    return int(row[0])


def _set_tempdir(monkeypatch, temp_root: Path) -> None:
    temp_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(program_files.tempfile, "tempdir", str(temp_root))


def test_calculate_manifest_ignores_root_manifest_and_sorts_paths(tmp_path):
    """根目录 manifest 被忽略，嵌套同名文件保留，路径按 Python 默认 sorted() 排序。"""
    program_dir = tmp_path / "program"
    entries = {
        "Z.txt": b"upper",
        "a.txt": b"lower",
        "dir/a.txt": b"nested-a",
        "dir/manifest-sha256.json": b"nested-manifest",
        "dir/z.txt": b"nested-z",
        "中文.txt": "内容".encode("utf-8"),
    }
    for relative, content in entries.items():
        path = program_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    (program_dir / "manifest-sha256.json").write_bytes(b"{}")

    manifest = calculate_manifest(program_dir)

    assert manifest == _expected_manifest(entries)
    assert [item["path"] for item in manifest["files"]] == [
        "Z.txt",
        "a.txt",
        "dir/a.txt",
        "dir/manifest-sha256.json",
        "dir/z.txt",
        "中文.txt",
    ]


def test_publish_7z_computes_and_exposes_manifest_without_master_leak(client):
    """合法 .7z 原样保存，服务端计算清单；master 只给文件数，独立接口与设备接口给完整清单。"""
    _create_program(client, "PROG-MANIFEST", "P1")
    entries = {
        "folder/a.txt": b"hello",
        "folder/sub/b.txt": b"world",
        "manifest-sha256.json": b"ignored",
    }
    archive = make_7z(entries)
    expected = _expected_manifest(entries)
    archive_sha256 = hashlib.sha256(archive).hexdigest()

    published = _upload(client, code="PROG-MANIFEST", version="v1.0.0", archive=archive)
    assert published.status_code == 200, published.text
    result = published.json()
    assert result["manifest_hash"] == expected["manifestHash"]
    assert result["file_count"] == expected["fileCount"]
    stored = Path(result["stored_path"])
    assert stored.name == "PROG-MANIFEST_P1_v1.0.0.7z"
    assert stored.read_bytes() == archive
    assert result["sha256"] == archive_sha256

    with with_read_conn() as conn:
        row = conn.execute(
            text(
                "SELECT sha256, manifest_hash, manifest_json FROM program_versions "
                "WHERE program_version = 'v1.0.0'"
            )
        ).fetchone()
    assert row["sha256"] == archive_sha256
    assert row["manifest_hash"] == expected["manifestHash"]
    assert json.loads(row["manifest_json"]) == expected

    master = client.get("/api/ui/master").json()
    version = next(
        item for item in master["program_versions"]
        if item["program_code"] == "PROG-MANIFEST"
    )
    assert version["file_count"] == expected["fileCount"]
    assert version["manifest_hash"] == expected["manifestHash"]
    assert "manifest_json" not in version
    assert "folder/a.txt" not in json.dumps(master, ensure_ascii=False)

    manifest_response = client.get(f"/api/ui/program-versions/{version['id']}/manifest")
    assert manifest_response.status_code == 200, manifest_response.text
    assert manifest_response.json() == expected

    device_response = client.get(
        "/api/program",
        params={"device_id": "DEV-1", "product": "P1"},
    )
    assert device_response.status_code == 200, device_response.text
    data = device_response.json()["data"]
    assert data["manifest"] == expected
    assert data["manifest_hash"] == expected["manifestHash"]
    assert data["sha256"] == archive_sha256


def test_legacy_program_returns_null_manifest_and_manifest_endpoint_404(
    client, seeded_master
):
    """旧版本不补 manifest_json；设备返回 manifest:null，独立清单接口返回 404。"""
    master = client.get("/api/ui/master").json()
    version = next(
        item for item in master["program_versions"]
        if item["program_name"] == "FINAL_CHECK"
    )
    assert version["file_count"] is None
    assert "manifest_json" not in version

    program = client.get(
        "/api/program",
        params={"device_id": "DEV-LEGACY", "product": "FINAL_CHECK"},
    )
    assert program.status_code == 200, program.text
    data = program.json()["data"]
    assert data["manifest"] is None
    assert data["manifest_hash"] == "MA"

    missing_manifest = client.get(f"/api/ui/program-versions/{version['id']}/manifest")
    assert missing_manifest.status_code == 404
    assert "清单" in missing_manifest.json()["detail"]
    missing_version = client.get("/api/ui/program-versions/999999/manifest")
    assert missing_version.status_code == 404


def test_upload_rejects_zip_and_invalid_7z_without_residue(
    client, monkeypatch, tmp_path
):
    """非 .7z 与损坏 .7z 都失败，且不留下压缩包、版本或临时目录。"""
    _create_program(client, "PROG-REJECT", "P2")
    temp_root = tmp_path / "upload-tmp"
    _set_tempdir(monkeypatch, temp_root)
    program_dir = config.program_dir()

    zip_upload = _upload(
        client,
        code="PROG-REJECT",
        version="v-zip",
        archive=b"PK\x03\x04not-a-7z",
        filename="program.zip",
    )
    assert zip_upload.status_code == 400
    assert ".7z" in zip_upload.json()["detail"]

    invalid_7z = _upload(
        client,
        code="PROG-REJECT",
        version="v-invalid",
        archive=b"not-a-7z",
    )
    assert invalid_7z.status_code == 400
    assert "7z" in invalid_7z.json()["detail"]

    assert list(program_dir.iterdir()) == []
    assert list(temp_root.iterdir()) == []
    assert _version_count("PROG-REJECT") == 0


def test_upload_rejects_dangerous_members_without_residue(client, monkeypatch, tmp_path):
    """危险路径、盘符路径与符号链接在解压前被拒绝，且无残留。"""
    _create_program(client, "PROG-DANGER", "P3")
    temp_root = tmp_path / "danger-tmp"
    _set_tempdir(monkeypatch, temp_root)
    program_dir = config.program_dir()
    cases = [
        ("parent", make_7z({"../evil.txt": b"evil"}, unsafe_names=True), "危险路径"),
        ("absolute", make_7z({"/abs.txt": b"evil"}, unsafe_names=True), "绝对路径"),
        ("drive", make_7z({"C:/drive.txt": b"evil"}, unsafe_names=True), "盘符"),
        (
            "symlink",
            make_7z({"target.txt": b"ok"}, symlinks={"link.txt": "target.txt"}),
            "符号链接",
        ),
    ]
    for name, archive, expected_message in cases:
        response = _upload(
            client,
            code="PROG-DANGER",
            version=f"v-{name}",
            archive=archive,
        )
        assert response.status_code == 400, response.text
        assert expected_message in response.json()["detail"]
        assert list(program_dir.iterdir()) == []
        assert list(temp_root.iterdir()) == []
    assert not (tmp_path / "evil.txt").exists()
    assert _version_count("PROG-DANGER") == 0


def test_upload_enforces_limits_without_residue(client, monkeypatch, tmp_path):
    """文件数、单文件和总大小超限都明确报错，且不留下文件、版本或临时目录。"""
    assert program_files.MAX_EXTRACTED_FILES == 2000
    assert program_files.MAX_EXTRACTED_FILE_BYTES == 200 * 1024 * 1024
    assert program_files.MAX_EXTRACTED_TOTAL_BYTES == 500 * 1024 * 1024

    _create_program(client, "PROG-LIMIT", "P4")
    temp_root = tmp_path / "limit-tmp"
    _set_tempdir(monkeypatch, temp_root)
    program_dir = config.program_dir()

    monkeypatch.setattr(program_files, "MAX_EXTRACTED_FILES", 1)
    too_many = _upload(
        client,
        code="PROG-LIMIT",
        version="v-files",
        archive=make_7z({"a.txt": b"1", "b.txt": b"2"}),
    )
    assert too_many.status_code == 400
    assert "文件数" in too_many.json()["detail"]

    monkeypatch.setattr(program_files, "MAX_EXTRACTED_FILES", 10)
    monkeypatch.setattr(program_files, "MAX_EXTRACTED_FILE_BYTES", 3)
    too_large = _upload(
        client,
        code="PROG-LIMIT",
        version="v-file-size",
        archive=make_7z({"a.txt": b"1234"}),
    )
    assert too_large.status_code == 400
    assert "单个程序文件" in too_large.json()["detail"]

    monkeypatch.setattr(program_files, "MAX_EXTRACTED_FILE_BYTES", 100)
    monkeypatch.setattr(program_files, "MAX_EXTRACTED_TOTAL_BYTES", 5)
    total_too_large = _upload(
        client,
        code="PROG-LIMIT",
        version="v-total-size",
        archive=make_7z({"a.txt": b"123", "b.txt": b"456"}),
    )
    assert total_too_large.status_code == 400
    assert "总大小" in total_too_large.json()["detail"]

    assert list(program_dir.iterdir()) == []
    assert list(temp_root.iterdir()) == []
    assert _version_count("PROG-LIMIT") == 0


def test_duplicate_upload_overwrites_archive_and_manifest(client, monkeypatch, tmp_path):
    """同一程序号+版本重复上传覆盖压缩包与清单，版本记录不重复。"""
    _create_program(client, "PROG-DUP", "P5")
    temp_root = tmp_path / "dup-tmp"
    _set_tempdir(monkeypatch, temp_root)
    entries_one = {"a.txt": b"one"}
    entries_two = {"b.txt": b"two"}
    archive_one = make_7z(entries_one)
    archive_two = make_7z(entries_two)

    first = _upload(client, code="PROG-DUP", version="v1.0.0", archive=archive_one)
    assert first.status_code == 200, first.text
    first_data = first.json()
    after_first = client.get("/api/ui/master").json()
    first_id = next(
        item["id"] for item in after_first["program_versions"]
        if item["program_code"] == "PROG-DUP"
    )
    second = _upload(client, code="PROG-DUP", version="v1.0.0", archive=archive_two)
    assert second.status_code == 200, second.text
    second_data = second.json()

    assert first_data["stored_path"] == second_data["stored_path"]
    assert first_data["manifest_hash"] != second_data["manifest_hash"]
    assert Path(second_data["stored_path"]).read_bytes() == archive_two
    assert second_data["sha256"] == hashlib.sha256(archive_two).hexdigest()
    assert sorted(path.name for path in config.program_dir().iterdir()) == [
        "PROG-DUP_P5_v1.0.0.7z"
    ]
    assert list(temp_root.iterdir()) == []

    master = client.get("/api/ui/master").json()
    versions = [
        item for item in master["program_versions"]
        if item["program_code"] == "PROG-DUP"
    ]
    assert len(versions) == 1
    assert versions[0]["id"] == first_id
    assert versions[0]["manifest_hash"] == second_data["manifest_hash"]
    assert versions[0]["file_count"] == 1

    manifest = client.get(f"/api/ui/program-versions/{versions[0]['id']}/manifest")
    assert manifest.status_code == 200
    assert manifest.json() == _expected_manifest(entries_two)


def test_program_version_migration_adds_manifest_json_without_backfill():
    """旧库补 manifest_json 列并重建列顺序，旧 manifest_hash 保留但不回填。"""
    from py_server import engine as eg

    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.begin() as raw:
        raw.execute(text(
            "CREATE TABLE programs ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "program_code TEXT NOT NULL UNIQUE, "
            "program_name TEXT NOT NULL, "
            "enabled INTEGER NOT NULL DEFAULT 1, "
            "remark TEXT NOT NULL DEFAULT '', "
            "deleted INTEGER NOT NULL DEFAULT 0)"
        ))
        raw.execute(text(
            "CREATE TABLE program_versions ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "program_id INTEGER NOT NULL, "
            "program_version TEXT NOT NULL, "
            "manifest_hash TEXT, "
            "version_description TEXT, "
            "download_url TEXT, "
            "sha256 TEXT, "
            "enabled INTEGER NOT NULL DEFAULT 1, "
            "created_at TEXT NOT NULL DEFAULT '', "
            "deleted INTEGER NOT NULL DEFAULT 0, "
            "UNIQUE(program_id, program_version), "
            "FOREIGN KEY(program_id) REFERENCES programs(id))"
        ))
        raw.execute(text("INSERT INTO programs (program_code, program_name) VALUES ('P1', 'P1')"))
        raw.execute(text(
            "INSERT INTO program_versions (program_id, program_version, manifest_hash) "
            "VALUES (1, 'v1', 'OLDHASH')"
        ))
        changed = schema_migration_repo.ensure_program_fields(conn=Conn(raw))
        columns = [
            str(row[1])
            for row in raw.execute(text("PRAGMA table_info(program_versions)")).fetchall()
        ]
        row = raw.execute(text(
            "SELECT manifest_hash, manifest_json FROM program_versions WHERE program_version = 'v1'"
        )).fetchone()
        second_changed = schema_migration_repo.ensure_program_fields(conn=Conn(raw))

    assert changed is True
    assert second_changed is False
    assert columns == [column.name for column in eg.program_versions.columns]
    assert row[0] == "OLDHASH"
    assert row[1] is None
def test_program_version_migration_preserves_child_foreign_keys(tmp_path, monkeypatch):
    """重建 program_versions 列顺序时不能把子表外键改写成旧临时表名。"""
    import sqlite3

    from py_server import db

    db_path = tmp_path / "legacy.db"
    monkeypatch.setenv("MES_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MES_DB_PATH", str(db_path))
    db.reset_for_tests()
    con = sqlite3.connect(db_path)
    con.executescript("""
        PRAGMA foreign_keys=ON;
        CREATE TABLE programs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            program_code TEXT NOT NULL UNIQUE,
            program_name TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1,
            remark TEXT NOT NULL DEFAULT '',
            deleted INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE program_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            program_id INTEGER NOT NULL,
            program_version TEXT NOT NULL,
            manifest_hash TEXT,
            version_description TEXT,
            download_url TEXT,
            sha256 TEXT,
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT '',
            deleted INTEGER NOT NULL DEFAULT 0,
            UNIQUE(program_id, program_version),
            FOREIGN KEY(program_id) REFERENCES programs(id)
        );
        CREATE TABLE program_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            program_version_id INTEGER NOT NULL,
            program_plan_name TEXT NOT NULL,
            deleted INTEGER NOT NULL DEFAULT 0,
            UNIQUE(program_version_id, program_plan_name),
            FOREIGN KEY(program_version_id) REFERENCES program_versions(id) ON DELETE RESTRICT
        );
        INSERT INTO programs (program_code, program_name) VALUES ('P1', 'P1');
        INSERT INTO program_versions (program_id, program_version, manifest_hash) VALUES (1, 'v1', 'OLDHASH');
        INSERT INTO program_plans (program_version_id, program_plan_name) VALUES (1, 'PLAN-A');
    """)
    con.commit()
    con.close()
    db.reset_for_tests()
    try:
        changed = schema_migration_repo.ensure_program_fields()
        con = sqlite3.connect(db_path)
        fk_rows = con.execute("PRAGMA foreign_key_list(program_plans)").fetchall()
        columns = [row[1] for row in con.execute("PRAGMA table_info(program_versions)").fetchall()]
        assert changed is True
        assert "manifest_json" in columns
        assert any(row[2] == "program_versions" for row in fk_rows)
        assert not any(row[2] == "program_versions_old_order" for row in fk_rows)
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        con.close()
    finally:
        db.reset_for_tests()


def test_repair_dangling_program_version_foreign_keys(tmp_path, monkeypatch):
    """修复历史迁移遗留的 program_versions_old_order 引用并保留数据。"""
    import sqlite3

    from py_server import db

    db_path = tmp_path / "broken.db"
    monkeypatch.setenv("MES_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MES_DB_PATH", str(db_path))
    db.reset_for_tests()
    con = sqlite3.connect(db_path)
    con.executescript("""
        PRAGMA foreign_keys=OFF;
        CREATE TABLE program_versions (id INTEGER PRIMARY KEY AUTOINCREMENT);
        INSERT INTO program_versions (id) VALUES (1);
        CREATE TABLE program_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            program_version_id INTEGER NOT NULL,
            program_plan_name TEXT NOT NULL,
            deleted INTEGER NOT NULL DEFAULT 0,
            UNIQUE(program_version_id, program_plan_name),
            FOREIGN KEY(program_version_id) REFERENCES program_versions_old_order(id) ON DELETE RESTRICT
        );
        INSERT INTO program_plans (program_version_id, program_plan_name) VALUES (1, 'PLAN-A');
    """)
    con.commit()
    con.close()
    db.reset_for_tests()
    try:
        repaired = schema_migration_repo.repair_dangling_program_version_refs()
        con = sqlite3.connect(db_path)
        fk_rows = con.execute("PRAGMA foreign_key_list(program_plans)").fetchall()
        names = [row[0] for row in con.execute("SELECT program_plan_name FROM program_plans").fetchall()]
        assert repaired == 1
        assert names == ["PLAN-A"]
        assert any(row[2] == "program_versions" for row in fk_rows)
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        con.close()
    finally:
        db.reset_for_tests()


def test_upload_failure_restores_program_file_and_leaves_no_version(monkeypatch, isolated):
    """数据库写入失败时：新版本不落文件，覆盖旧版本时恢复旧文件并清理临时文件。"""
    from py_server import services
    from py_server.repositories import master_data_repo

    services.create_program("PROG-DB-FAIL", "P6")
    archive_one = make_7z({"a.txt": b"one"})
    archive_two = make_7z({"b.txt": b"two"})
    first = services.publish_program_file(
        "PROG-DB-FAIL", "v1", "program.7z", archive_one
    )
    stored = Path(first["stored_path"])
    assert stored.read_bytes() == archive_one

    def boom(*args, **kwargs):
        raise RuntimeError("db write failed")

    monkeypatch.setattr(master_data_repo, "upsert_program_version_for_publish", boom)

    with pytest.raises(RuntimeError):
        services.publish_program_file("PROG-DB-FAIL", "v2", "program.7z", archive_two)
    assert sorted(path.name for path in config.program_dir().iterdir()) == ["PROG-DB-FAIL_P6_v1.7z"]
    assert _version_count("PROG-DB-FAIL") == 1

    with pytest.raises(RuntimeError):
        services.publish_program_file("PROG-DB-FAIL", "v1", "program.7z", archive_two)
    assert stored.read_bytes() == archive_one
    assert sorted(path.name for path in config.program_dir().iterdir()) == ["PROG-DB-FAIL_P6_v1.7z"]
    assert _version_count("PROG-DB-FAIL") == 1

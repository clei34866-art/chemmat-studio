from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from typing import Any

from app.schemas.models import (
    AnalysisRunCreate,
    AnalysisRunRecord,
    SampleCreate,
    SampleDetail,
    SampleFileRecord,
    SampleUpdate,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _default_data_dir() -> Path:
    env_db = os.getenv("CHEMMAT_LIBRARY_DB", "").strip()
    if env_db:
        return Path(env_db).resolve().parent
    return Path(__file__).resolve().parents[2] / "data"


def get_db_path() -> Path:
    env_db = os.getenv("CHEMMAT_LIBRARY_DB", "").strip()
    if env_db:
        p = Path(env_db).resolve()
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    d = _default_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "chemmat_library.db"


def get_blobs_dir() -> Path:
    d = get_db_path().parent / "blobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_library_db() -> None:
    with _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL DEFAULT '',
                formula TEXT NOT NULL DEFAULT '',
                doping_value REAL,
                doping_unit TEXT NOT NULL DEFAULT 'at.%',
                calcination_temp_c REAL,
                variable_name TEXT NOT NULL DEFAULT '',
                variable_value REAL,
                synthesis_notes TEXT NOT NULL DEFAULT '',
                tags_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sample_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
                filename TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                module TEXT NOT NULL,
                sub_type TEXT,
                storage_path TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                uploaded_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS analysis_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sample_id INTEGER NOT NULL REFERENCES samples(id) ON DELETE CASCADE,
                file_id INTEGER REFERENCES sample_files(id) ON DELETE SET NULL,
                module TEXT NOT NULL,
                sub_type TEXT,
                recipe_json TEXT NOT NULL DEFAULT '{}',
                primary_metric_name TEXT NOT NULL DEFAULT '',
                primary_metric_value REAL,
                fit_se REAL,
                selection_se REAL,
                r_squared REAL,
                sensitivity_report TEXT NOT NULL DEFAULT '',
                warning_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )


def _row_to_sample(conn: sqlite3.Connection, row: sqlite3.Row) -> SampleDetail:
    sid = int(row["id"])
    f_rows = conn.execute(
        "SELECT * FROM sample_files WHERE sample_id = ? ORDER BY uploaded_at DESC, id DESC", (sid,)
    ).fetchall()
    r_rows = conn.execute(
        "SELECT * FROM analysis_runs WHERE sample_id = ? ORDER BY created_at DESC, id DESC", (sid,)
    ).fetchall()

    files = [
        SampleFileRecord(
            id=int(fr["id"]),
            sample_id=sid,
            filename=str(fr["filename"]),
            sha256=str(fr["sha256"]),
            module=str(fr["module"]),
            sub_type=fr["sub_type"],
            size_bytes=int(fr["size_bytes"]),
            uploaded_at=str(fr["uploaded_at"]),
        )
        for fr in f_rows
    ]
    runs = [
        AnalysisRunRecord(
            id=int(rr["id"]),
            sample_id=sid,
            file_id=int(rr["file_id"]) if rr["file_id"] is not None else None,
            module=str(rr["module"]),
            sub_type=rr["sub_type"],
            recipe=json.loads(rr["recipe_json"] or "{}"),
            primary_metric_name=str(rr["primary_metric_name"] or ""),
            primary_metric_value=rr["primary_metric_value"],
            fit_se=rr["fit_se"],
            selection_se=rr["selection_se"],
            r_squared=rr["r_squared"],
            sensitivity_report=str(rr["sensitivity_report"] or ""),
            warning_count=int(rr["warning_count"] or 0),
            created_at=str(rr["created_at"]),
        )
        for rr in r_rows
    ]
    return SampleDetail(
        id=sid,
        code=str(row["code"]),
        name=str(row["name"] or ""),
        formula=str(row["formula"] or ""),
        doping_value=row["doping_value"],
        doping_unit=str(row["doping_unit"] or "at.%"),
        calcination_temp_c=row["calcination_temp_c"],
        variable_name=str(row["variable_name"] or ""),
        variable_value=row["variable_value"],
        synthesis_notes=str(row["synthesis_notes"] or ""),
        tags=json.loads(row["tags_json"] or "[]"),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        files=files,
        runs=runs,
    )


def list_samples(query: str | None = None, tag: str | None = None) -> list[SampleDetail]:
    init_library_db()
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM samples ORDER BY updated_at DESC, id DESC").fetchall()
        out = [_row_to_sample(conn, r) for r in rows]
    if query and query.strip():
        q = query.strip().lower()
        out = [
            s for s in out
            if q in s.code.lower()
            or q in s.name.lower()
            or q in s.formula.lower()
            or q in s.synthesis_notes.lower()
            or any(q in t.lower() for t in s.tags)
        ]
    if tag and tag.strip():
        tl = tag.strip().lower()
        out = [s for s in out if any(t.lower() == tl for t in s.tags)]
    return out


def get_sample(sample_id: int) -> SampleDetail | None:
    init_library_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM samples WHERE id = ?", (sample_id,)).fetchone()
        if row is None:
            return None
        return _row_to_sample(conn, row)


def create_sample(payload: SampleCreate) -> SampleDetail:
    init_library_db()
    code = payload.code.strip()
    if not code:
        raise ValueError("样品编号 code 不能为空。")
    now = _utc_now()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO samples (
                code, name, formula, doping_value, doping_unit, calcination_temp_c,
                variable_name, variable_value, synthesis_notes, tags_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code,
                payload.name.strip(),
                payload.formula.strip(),
                payload.doping_value,
                payload.doping_unit.strip() or "at.%",
                payload.calcination_temp_c,
                payload.variable_name.strip(),
                payload.variable_value,
                payload.synthesis_notes.strip(),
                json.dumps([t.strip() for t in payload.tags if t.strip()], ensure_ascii=False),
                now,
                now,
            ),
        )
        sid = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM samples WHERE id = ?", (sid,)).fetchone()
        return _row_to_sample(conn, row)


def update_sample(sample_id: int, payload: SampleUpdate) -> SampleDetail | None:
    init_library_db()
    updates: list[str] = []
    values: list[Any] = []
    data = payload.model_dump(exclude_unset=True)
    for field in ("code", "name", "formula", "doping_value", "doping_unit", "calcination_temp_c", "variable_name", "variable_value", "synthesis_notes"):
        if field in data:
            val = data[field]
            updates.append(f"{field} = ?")
            values.append(val.strip() if isinstance(val, str) else val)
    if "tags" in data and data["tags"] is not None:
        updates.append("tags_json = ?")
        values.append(json.dumps([t.strip() for t in data["tags"] if t.strip()], ensure_ascii=False))

    if not updates:
        return get_sample(sample_id)

    updates.append("updated_at = ?")
    values.append(_utc_now())
    values.append(sample_id)

    with _connect() as conn:
        cur = conn.execute(f"UPDATE samples SET {', '.join(updates)} WHERE id = ?", values)
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM samples WHERE id = ?", (sample_id,)).fetchone()
        return _row_to_sample(conn, row)


def delete_sample(sample_id: int) -> bool:
    init_library_db()
    with _connect() as conn:
        f_rows = conn.execute("SELECT storage_path FROM sample_files WHERE sample_id = ?", (sample_id,)).fetchall()
        cur = conn.execute("DELETE FROM samples WHERE id = ?", (sample_id,))
        if cur.rowcount == 0:
            return False
        for fr in f_rows:
            _cleanup_blob_if_unused(conn, str(fr["storage_path"]))
        return True


def _cleanup_blob_if_unused(conn: sqlite3.Connection, storage_path: str) -> None:
    cnt = conn.execute("SELECT COUNT(*) FROM sample_files WHERE storage_path = ?", (storage_path,)).fetchone()[0]
    if cnt == 0:
        p = Path(storage_path)
        if p.exists() and p.is_file():
            try:
                p.unlink()
            except OSError:
                pass


def attach_sample_file(
    sample_id: int,
    *,
    filename: str,
    content: bytes,
    module: str,
    sub_type: str | None = None,
) -> SampleFileRecord:
    init_library_db()
    sha = hashlib.sha256(content).hexdigest()
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(filename).name)[:80] or "data.csv"
    blob_path = get_blobs_dir() / f"{sha[:16]}_{safe_name}"
    if not blob_path.exists():
        blob_path.write_bytes(content)

    now = _utc_now()
    with _connect() as conn:
        if conn.execute("SELECT 1 FROM samples WHERE id = ?", (sample_id,)).fetchone() is None:
            raise ValueError(f"Sample id={sample_id} not found.")
        cur = conn.execute(
            """
            INSERT INTO sample_files (sample_id, filename, sha256, module, sub_type, storage_path, size_bytes, uploaded_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (sample_id, filename, sha, module, sub_type, str(blob_path), len(content), now),
        )
        conn.execute("UPDATE samples SET updated_at = ? WHERE id = ?", (now, sample_id))
        fid = int(cur.lastrowid)
    return SampleFileRecord(
        id=fid,
        sample_id=sample_id,
        filename=filename,
        sha256=sha,
        module=module,
        sub_type=sub_type,
        size_bytes=len(content),
        uploaded_at=now,
    )


def read_sample_file(file_id: int) -> tuple[SampleFileRecord, bytes] | None:
    init_library_db()
    with _connect() as conn:
        fr = conn.execute("SELECT * FROM sample_files WHERE id = ?", (file_id,)).fetchone()
        if fr is None:
            return None
        p = Path(str(fr["storage_path"]))
        if not p.exists():
            return None
        rec = SampleFileRecord(
            id=int(fr["id"]),
            sample_id=int(fr["sample_id"]),
            filename=str(fr["filename"]),
            sha256=str(fr["sha256"]),
            module=str(fr["module"]),
            sub_type=fr["sub_type"],
            size_bytes=int(fr["size_bytes"]),
            uploaded_at=str(fr["uploaded_at"]),
        )
        return rec, p.read_bytes()


def delete_sample_file(file_id: int) -> bool:
    init_library_db()
    with _connect() as conn:
        fr = conn.execute("SELECT storage_path FROM sample_files WHERE id = ?", (file_id,)).fetchone()
        if fr is None:
            return False
        conn.execute("DELETE FROM sample_files WHERE id = ?", (file_id,))
        _cleanup_blob_if_unused(conn, str(fr["storage_path"]))
        return True


def create_analysis_run(payload: AnalysisRunCreate) -> AnalysisRunRecord:
    init_library_db()
    now = _utc_now()
    with _connect() as conn:
        if conn.execute("SELECT 1 FROM samples WHERE id = ?", (payload.sample_id,)).fetchone() is None:
            raise ValueError(f"Sample id={payload.sample_id} not found.")
        cur = conn.execute(
            """
            INSERT INTO analysis_runs (
                sample_id, file_id, module, sub_type, recipe_json,
                primary_metric_name, primary_metric_value, fit_se, selection_se,
                r_squared, sensitivity_report, warning_count, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.sample_id,
                payload.file_id,
                payload.module,
                payload.sub_type,
                json.dumps(payload.recipe, ensure_ascii=False),
                payload.primary_metric_name,
                payload.primary_metric_value,
                payload.fit_se,
                payload.selection_se,
                payload.r_squared,
                payload.sensitivity_report,
                payload.warning_count,
                now,
            ),
        )
        conn.execute("UPDATE samples SET updated_at = ? WHERE id = ?", (now, payload.sample_id))
        rid = int(cur.lastrowid)
    return AnalysisRunRecord(
        id=rid,
        sample_id=payload.sample_id,
        file_id=payload.file_id,
        module=payload.module,
        sub_type=payload.sub_type,
        recipe=payload.recipe,
        primary_metric_name=payload.primary_metric_name,
        primary_metric_value=payload.primary_metric_value,
        fit_se=payload.fit_se,
        selection_se=payload.selection_se,
        r_squared=payload.r_squared,
        sensitivity_report=payload.sensitivity_report,
        warning_count=payload.warning_count,
        created_at=now,
    )


def delete_analysis_run(run_id: int) -> bool:
    init_library_db()
    with _connect() as conn:
        cur = conn.execute("DELETE FROM analysis_runs WHERE id = ?", (run_id,))
        return cur.rowcount > 0

"""
Trace 存储 — 基于 SQLite 的轻量级持久化

设计决策：用 SQLite 而不是 JSON 文件，因为需要支持按时间/类型/状态查询，
同时保持零外部依赖（SQLite 是 Python 标准库）。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import Trace, Span


class TraceStore:
    """SQLite-backed Trace 存储"""

    def __init__(self, db_path: str | Path = "traces.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS traces (
                trace_id TEXT PRIMARY KEY,
                name TEXT,
                start_time TEXT NOT NULL,
                end_time TEXT,
                duration_ms REAL,
                status TEXT DEFAULT 'running',
                metadata TEXT DEFAULT '{}',
                data TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_traces_start
                ON traces(start_time DESC);
            CREATE INDEX IF NOT EXISTS idx_traces_status
                ON traces(status);
            CREATE INDEX IF NOT EXISTS idx_traces_name
                ON traces(name);
        """)
        self._conn.commit()

    def save(self, trace: Trace):
        """保存或更新 Trace"""
        data = json.dumps(trace.to_dict(), ensure_ascii=False)
        self._conn.execute(
            """INSERT OR REPLACE INTO traces
               (trace_id, name, start_time, end_time, duration_ms, status, metadata, data)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                trace.trace_id,
                trace.name,
                trace.start_time.isoformat(),
                trace.end_time.isoformat() if trace.end_time else None,
                trace.duration_ms,
                trace.status,
                json.dumps(trace.metadata, ensure_ascii=False),
                data,
            ),
        )
        self._conn.commit()

    def get(self, trace_id: str) -> Trace | None:
        """按 ID 获取 Trace"""
        row = self._conn.execute(
            "SELECT data FROM traces WHERE trace_id = ?", (trace_id,)
        ).fetchone()
        if row:
            return Trace.from_dict(json.loads(row["data"]))
        return None

    def list_traces(
        self,
        status: str | None = None,
        name_contains: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """列出 Trace（返回摘要信息，不含完整 spans）"""
        conditions = []
        params: list[Any] = []

        if status:
            conditions.append("status = ?")
            params.append(status)
        if name_contains:
            conditions.append("name LIKE ?")
            params.append(f"%{name_contains}%")

        where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        params.extend([limit, offset])

        rows = self._conn.execute(
            f"SELECT trace_id, name, start_time, end_time, duration_ms, status "
            f"FROM traces {where} ORDER BY start_time DESC LIMIT ? OFFSET ?",
            params,
        ).fetchall()

        return [dict(row) for row in rows]

    def delete(self, trace_id: str) -> bool:
        """删除 Trace"""
        cursor = self._conn.execute(
            "DELETE FROM traces WHERE trace_id = ?", (trace_id,)
        )
        self._conn.commit()
        return cursor.rowcount > 0

    def count(self, status: str | None = None) -> int:
        """统计 Trace 数量"""
        if status:
            row = self._conn.execute(
                "SELECT COUNT(*) as c FROM traces WHERE status = ?", (status,)
            ).fetchone()
        else:
            row = self._conn.execute("SELECT COUNT(*) as c FROM traces").fetchone()
        return row["c"]

    def close(self):
        self._conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

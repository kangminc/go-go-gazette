from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS issues (
    ebook_no INTEGER NOT NULL,
    ebook_gubun TEXT NOT NULL,
    ebook_seq TEXT,
    ebook_date TEXT NOT NULL,
    title TEXT,
    file_size INTEGER,
    discovered_at TEXT NOT NULL,
    documents_fetched INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (ebook_no, ebook_gubun)
);

CREATE INDEX IF NOT EXISTS idx_issues_date ON issues (ebook_date);
CREATE INDEX IF NOT EXISTS idx_issues_pending_discovery ON issues (documents_fetched);

CREATE TABLE IF NOT EXISTS documents (
    search_key TEXT PRIMARY KEY,
    ebook_no INTEGER NOT NULL,
    ebook_gubun TEXT NOT NULL,
    category_order INTEGER,
    category_name TEXT,
    subject TEXT,
    organ_name TEXT,
    laword_nm TEXT,
    regdate TEXT,
    page_no TEXT,
    page_url TEXT,
    pdf_url TEXT,
    file_size TEXT,
    raw_json TEXT,
    pdf_local_path TEXT,
    download_status TEXT NOT NULL DEFAULT 'pending',
    download_attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    discovered_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_status ON documents (download_status);
CREATE INDEX IF NOT EXISTS idx_documents_category ON documents (category_name);
CREATE INDEX IF NOT EXISTS idx_documents_regdate ON documents (regdate);
CREATE INDEX IF NOT EXISTS idx_documents_issue ON documents (ebook_no, ebook_gubun);

CREATE TABLE IF NOT EXISTS crawl_checkpoints (
    stage TEXT PRIMARY KEY,
    last_date TEXT,
    updated_at TEXT NOT NULL
);
"""


def connect(db_path: str | Path) -> sqlite3.Connection:
    if str(db_path) != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, column_type: str) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {column_type}")


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    _ensure_column(conn, "documents", "laword_nm", "TEXT")
    _ensure_column(conn, "documents", "raw_json", "TEXT")
    conn.commit()


def upsert_issue(
    conn: sqlite3.Connection,
    *,
    ebook_no: int,
    ebook_gubun: str,
    ebook_seq: str | None,
    ebook_date: str,
    title: str | None,
    file_size: int | None,
    discovered_at: str,
) -> None:
    conn.execute(
        """
        INSERT INTO issues (ebook_no, ebook_gubun, ebook_seq, ebook_date, title, file_size, discovered_at)
        VALUES (:ebook_no, :ebook_gubun, :ebook_seq, :ebook_date, :title, :file_size, :discovered_at)
        ON CONFLICT (ebook_no, ebook_gubun) DO UPDATE SET
            ebook_seq = excluded.ebook_seq,
            ebook_date = excluded.ebook_date,
            title = excluded.title,
            file_size = excluded.file_size
        """,
        {
            "ebook_no": ebook_no,
            "ebook_gubun": ebook_gubun,
            "ebook_seq": ebook_seq,
            "ebook_date": ebook_date,
            "title": title,
            "file_size": file_size,
            "discovered_at": discovered_at,
        },
    )


def mark_issue_documents_fetched(conn: sqlite3.Connection, *, ebook_no: int, ebook_gubun: str) -> None:
    conn.execute(
        "UPDATE issues SET documents_fetched = 1 WHERE ebook_no = ? AND ebook_gubun = ?",
        (ebook_no, ebook_gubun),
    )


def get_issues_for_discovery(
    conn: sqlite3.Connection,
    limit: int | None = None,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    force: bool = False,
) -> list[sqlite3.Row]:
    clauses = [] if force else ["documents_fetched = 0"]
    params: list[Any] = []

    if start_date is not None:
        clauses.append("ebook_date >= ?")
        params.append(start_date)
    if end_date is not None:
        clauses.append("ebook_date <= ?")
        params.append(end_date)

    query = "SELECT * FROM issues"
    if clauses:
        query += f" WHERE {' AND '.join(clauses)}"
    query += " ORDER BY ebook_date"
    if limit is not None:
        query += f" LIMIT {int(limit)}"
    return conn.execute(query, params).fetchall()


def get_latest_issue_date(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT MAX(ebook_date) AS max_date FROM issues").fetchone()
    return row["max_date"] if row else None


def upsert_document(conn: sqlite3.Connection, document: dict[str, Any]) -> None:
    conn.execute(
        """
        INSERT INTO documents (
            search_key, ebook_no, ebook_gubun, category_order, category_name,
            subject, organ_name, laword_nm, regdate, page_no, page_url, pdf_url,
            file_size, raw_json, discovered_at
        )
        VALUES (
            :search_key, :ebook_no, :ebook_gubun, :category_order, :category_name,
            :subject, :organ_name, :laword_nm, :regdate, :page_no, :page_url, :pdf_url,
            :file_size, :raw_json, :discovered_at
        )
        ON CONFLICT (search_key) DO UPDATE SET
            category_order = excluded.category_order,
            category_name = excluded.category_name,
            subject = excluded.subject,
            organ_name = excluded.organ_name,
            laword_nm = excluded.laword_nm,
            regdate = excluded.regdate,
            page_no = excluded.page_no,
            page_url = excluded.page_url,
            pdf_url = excluded.pdf_url,
            file_size = excluded.file_size,
            raw_json = excluded.raw_json
        """,
        document,
    )


def upsert_documents(conn: sqlite3.Connection, documents: Iterable[dict[str, Any]]) -> None:
    for document in documents:
        upsert_document(conn, document)


def get_pending_downloads(
    conn: sqlite3.Connection,
    *,
    category_name: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int | None = None,
) -> list[sqlite3.Row]:
    clauses = ["download_status = 'pending'"]
    params: list[Any] = []

    if category_name is not None:
        clauses.append("category_name = ?")
        params.append(category_name)
    if start_date is not None:
        clauses.append("regdate >= ?")
        params.append(start_date)
    if end_date is not None:
        clauses.append("regdate <= ?")
        params.append(end_date)

    query = f"SELECT * FROM documents WHERE {' AND '.join(clauses)} ORDER BY regdate"
    if limit is not None:
        query += f" LIMIT {int(limit)}"
    return conn.execute(query, params).fetchall()


def mark_document_downloaded(conn: sqlite3.Connection, search_key: str, local_path: str) -> None:
    conn.execute(
        """
        UPDATE documents
        SET download_status = 'downloaded', pdf_local_path = ?, last_error = NULL
        WHERE search_key = ?
        """,
        (local_path, search_key),
    )


def mark_document_failed(conn: sqlite3.Connection, search_key: str, error: str) -> None:
    conn.execute(
        """
        UPDATE documents
        SET download_status = 'failed', download_attempts = download_attempts + 1, last_error = ?
        WHERE search_key = ?
        """,
        (error, search_key),
    )


def get_checkpoint(conn: sqlite3.Connection, stage: str) -> str | None:
    row = conn.execute("SELECT last_date FROM crawl_checkpoints WHERE stage = ?", (stage,)).fetchone()
    return row["last_date"] if row else None


def set_checkpoint(conn: sqlite3.Connection, stage: str, last_date: str, updated_at: str) -> None:
    conn.execute(
        """
        INSERT INTO crawl_checkpoints (stage, last_date, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT (stage) DO UPDATE SET last_date = excluded.last_date, updated_at = excluded.updated_at
        """,
        (stage, last_date, updated_at),
    )

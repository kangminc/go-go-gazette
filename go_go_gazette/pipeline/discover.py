from __future__ import annotations

import datetime
import sqlite3

import httpx

from go_go_gazette import api, db, query


def _discover_volume(
    conn: sqlite3.Connection,
    client: httpx.Client,
    *,
    ebook_no: int,
    ebook_gubun: str,
    ebook_date: str,
    ebook_seq: str | None,
    title: str,
    now: str,
) -> int:
    response = api.search(
        client,
        "daily",
        query.build_daily_query(ebook_date, field_key=title),
        list_size=10000,
        sort="",
    )
    documents = [
        api.normalize_document_item(item, ebook_no=ebook_no, ebook_gubun=ebook_gubun, discovered_at=now)
        for item in api.iter_documents(response)
    ]
    db.upsert_issue(
        conn,
        ebook_no=ebook_no,
        ebook_gubun=ebook_gubun,
        ebook_seq=ebook_seq,
        ebook_date=ebook_date,
        title=title,
        file_size=None,
        discovered_at=now,
    )
    db.upsert_documents(conn, documents)
    db.mark_issue_documents_fetched(conn, ebook_no=ebook_no, ebook_gubun=ebook_gubun)
    return len(documents)


def discover_date(conn: sqlite3.Connection, client: httpx.Client, *, ebook_no: int, ebook_date: str) -> int:
    now = datetime.datetime.now().isoformat()
    base_info = api.get_daily_base_info(client, ebook_date, "GZT001")
    volumes = base_info.get("ofcttTitleInfo") or []

    if not volumes:
        db.upsert_issue(
            conn,
            ebook_no=ebook_no,
            ebook_gubun="GZT001",
            ebook_seq=None,
            ebook_date=ebook_date,
            title=None,
            file_size=None,
            discovered_at=now,
        )
        db.mark_issue_documents_fetched(conn, ebook_no=ebook_no, ebook_gubun="GZT001")
        return 0

    total_documents = 0
    for volume in volumes:
        gubun = volume["ofcttGubun"]
        title = volume["ofcttTitle"]
        info = base_info if gubun == "GZT001" else api.get_daily_base_info(client, ebook_date, gubun)
        ofctt_info = info.get("ofcttInfo") or []
        ebook_seq = ofctt_info[0]["ebook_seq"] if ofctt_info else None
        total_documents += _discover_volume(
            conn,
            client,
            ebook_no=ebook_no,
            ebook_gubun=gubun,
            ebook_date=ebook_date,
            ebook_seq=ebook_seq,
            title=title,
            now=now,
        )

    return total_documents


def sync(
    conn: sqlite3.Connection,
    client: httpx.Client,
    *,
    limit: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> int:
    pending = db.get_issues_pending_discovery(conn, limit=limit, start_date=start_date, end_date=end_date)
    total_documents = 0
    for issue in pending:
        total_documents += discover_date(conn, client, ebook_no=issue["ebook_no"], ebook_date=issue["ebook_date"])
        conn.commit()
    return total_documents

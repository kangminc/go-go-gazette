from __future__ import annotations

import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from go_go_gazette import client, db
from go_go_gazette.config import BASE_URL, DEFAULT_BACKOFF_FACTOR, DEFAULT_RETRIES


def build_download_request(page_url: str) -> tuple[str, dict[str, str], dict[str, str]]:
    params = parse_qs(urlparse(page_url).query)
    toc_id = params.get("tocId", [None])[0]
    content_id = params.get("contentId", [None])[0]

    headers = {
        "Accept": "*/*",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Origin": BASE_URL,
        "Referer": page_url,
        "X-Requested-With": "XMLHttpRequest",
    }

    if toc_id:
        return f"{BASE_URL}/user/common/ofcttCntntDownload.do", headers, {"cntnt_seq_no": toc_id}
    if content_id:
        return f"{BASE_URL}/user/common/ofcttDownload.do", headers, {"downType": "1", "ofctt_seq_no": content_id}

    raise ValueError(f"missing contentId and tocId in page_url: {page_url}")


def download_document(
    http_client: httpx.Client,
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    pdf_dir: Path,
    *,
    retries: int = DEFAULT_RETRIES,
    backoff_factor: float = DEFAULT_BACKOFF_FACTOR,
) -> bool:
    search_key = row["search_key"]
    destination = pdf_dir / f"{search_key}.pdf"

    if destination.exists():
        db.mark_document_downloaded(conn, search_key, str(destination))
        return True

    try:
        url, headers, data = build_download_request(row["page_url"])
        client.download(
            http_client,
            url,
            destination,
            headers=headers,
            data=data,
            retries=retries,
            backoff_factor=backoff_factor,
        )
    except Exception as exc:
        db.mark_document_failed(conn, search_key, str(exc))
        return False

    db.mark_document_downloaded(conn, search_key, str(destination))
    return True


def sync(
    conn: sqlite3.Connection,
    http_client: httpx.Client,
    pdf_dir: Path,
    *,
    category_name: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int | None = None,
    retries: int = DEFAULT_RETRIES,
    backoff_factor: float = DEFAULT_BACKOFF_FACTOR,
) -> dict[str, int]:
    rows = db.get_pending_downloads(
        conn,
        category_name=category_name,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )

    downloaded = 0
    failed = 0
    for row in rows:
        if download_document(http_client, conn, row, pdf_dir, retries=retries, backoff_factor=backoff_factor):
            downloaded += 1
        else:
            failed += 1
        conn.commit()

    return {"downloaded": downloaded, "failed": failed}

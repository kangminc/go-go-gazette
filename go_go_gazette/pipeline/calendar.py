from __future__ import annotations

import datetime
import sqlite3
from typing import Iterator

import httpx

from go_go_gazette import api, db, query

FIRST_ISSUE_DATE = "19480901"
FACET_LIMIT = 1000
DEFAULT_CHUNK_YEARS = 2
STAGE = "calendar"


def _parse_date(date_str: str) -> datetime.date:
    return datetime.datetime.strptime(date_str, "%Y%m%d").date()


def _format_date(value: datetime.date) -> str:
    return value.strftime("%Y%m%d")


def date_chunks(start_date: str, end_date: str, chunk_years: int = DEFAULT_CHUNK_YEARS) -> Iterator[tuple[str, str]]:
    cursor = _parse_date(start_date)
    end = _parse_date(end_date)
    while cursor <= end:
        try:
            chunk_end = cursor.replace(year=cursor.year + chunk_years) - datetime.timedelta(days=1)
        except ValueError:
            chunk_end = cursor.replace(year=cursor.year + chunk_years, day=28) - datetime.timedelta(days=1)
        chunk_end = min(chunk_end, end)
        yield _format_date(cursor), _format_date(chunk_end)
        cursor = chunk_end + datetime.timedelta(days=1)


def fetch_calendar_range(
    client: httpx.Client,
    start_date: str,
    end_date: str,
    *,
    list_size: int = FACET_LIMIT,
) -> list[dict]:
    response = api.search(
        client,
        "e_num",
        query.build_calendar_query(start_date, end_date),
        list_size=list_size,
        sort="",
    )
    facets = api.parse_calendar_facets(response)

    if len(facets) < list_size or start_date == end_date:
        return facets

    start = _parse_date(start_date)
    end = _parse_date(end_date)
    mid = start + (end - start) // 2
    mid_str = _format_date(mid)
    next_str = _format_date(mid + datetime.timedelta(days=1))
    return fetch_calendar_range(client, start_date, mid_str, list_size=list_size) + fetch_calendar_range(
        client, next_str, end_date, list_size=list_size
    )


def sync(
    conn: sqlite3.Connection,
    client: httpx.Client,
    *,
    end_date: str | None = None,
    chunk_years: int = DEFAULT_CHUNK_YEARS,
) -> int:
    end_date = end_date or _format_date(datetime.date.today())
    checkpoint = db.get_checkpoint(conn, STAGE)
    start_date = _format_date(_parse_date(checkpoint) + datetime.timedelta(days=1)) if checkpoint else FIRST_ISSUE_DATE

    if start_date > end_date:
        return 0

    total = 0
    for chunk_start, chunk_end in date_chunks(start_date, end_date, chunk_years):
        facets = fetch_calendar_range(client, chunk_start, chunk_end)
        now = datetime.datetime.now().isoformat()
        for facet in facets:
            db.upsert_issue(
                conn,
                ebook_no=facet["ebook_no"],
                ebook_gubun="GZT001",
                ebook_seq=None,
                ebook_date=facet["regdate"],
                title=None,
                file_size=None,
                discovered_at=now,
            )
        db.set_checkpoint(conn, STAGE, chunk_end, now)
        conn.commit()
        total += len(facets)

    return total

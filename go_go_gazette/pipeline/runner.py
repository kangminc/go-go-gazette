from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

import httpx

from go_go_gazette.pipeline import calendar, discover
from go_go_gazette.pipeline import download as download_stage


def run(
    conn: sqlite3.Connection,
    http_client: httpx.Client,
    *,
    stages: tuple[str, ...] = ("calendar", "discover"),
    end_date: str | None = None,
    discover_limit: int | None = None,
    include_download: bool = False,
    pdf_dir: Path | None = None,
    download_category: str | None = None,
    download_start_date: str | None = None,
    download_end_date: str | None = None,
    download_limit: int | None = None,
) -> dict[str, Any]:
    results: dict[str, Any] = {}

    if "calendar" in stages:
        try:
            results["calendar"] = {"new_issues": calendar.sync(conn, http_client, end_date=end_date)}
        except Exception as exc:
            results["calendar"] = {"error": str(exc)}
            return results

    if "discover" in stages:
        try:
            results["discover"] = {"new_documents": discover.sync(conn, http_client, limit=discover_limit)}
        except Exception as exc:
            results["discover"] = {"error": str(exc)}
            return results

    if include_download:
        if pdf_dir is None:
            raise ValueError("pdf_dir is required when include_download=True")
        try:
            results["download"] = download_stage.sync(
                conn,
                http_client,
                pdf_dir,
                category_name=download_category,
                start_date=download_start_date,
                end_date=download_end_date,
                limit=download_limit,
            )
        except Exception as exc:
            results["download"] = {"error": str(exc)}

    return results

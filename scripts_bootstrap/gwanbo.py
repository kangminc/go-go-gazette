from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

BASE_URL = "https://www.gwanbo.go.kr"


def get_theme_base_info(tab_type: int = 3) -> dict[str, Any]:
    """Fetch metadata for the specified theme tab."""
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        response = client.post("/user/search/getThemeBaseInfo.do", data={"tabType": str(tab_type)})
        response.raise_for_status()
        return response.json()


def build_theme_query(theme_query: str, category_order: str = "@@ORDER_NUM") -> str:
    return f"unstored_field_subject:({theme_query}) AND keyword_category_order:({category_order})"


def fetch_theme_search_page(query: str, page_no: int = 1, list_size: int = 50, sort: str = "") -> dict[str, Any]:
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        response = client.post(
            "/SearchRestApi.jsp",
            data={
                "mode": "theme",
                "index": "gwanbo",
                "query": query,
                "pQuery_tmp": "",
                "pageNo": str(page_no),
                "listSize": str(list_size),
                "sort": sort,
            },
        )
        response.raise_for_status()
        data = response.json()
        if isinstance(data, dict) and data.get("error"):
            raise RuntimeError(f"Search API error: {data['error']}")
        return data


def normalize_result_item(item: dict[str, Any], category_name: str, category_order: str) -> dict[str, Any]:
    item = dict(item)
    item["category_name"] = category_name
    item["category_order"] = category_order
    item["page_url"] = urljoin(BASE_URL, item.get("stored_field_url", ""))
    pdf_path = item.get("stored_pdf_file_path") or ""
    item["pdf_url"] = urljoin(BASE_URL, pdf_path) if pdf_path else ""
    return item


def parse_theme_response(response: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for category in response.get("data", []):
        category_name = category.get("category_name", "")
        category_order = category.get("category_order", "")
        for item in category.get("list", []) or []:
            result.append(normalize_result_item(item, category_name, category_order))
    return result


def read_items_from_csv(csv_path: str) -> list[dict[str, str]]:
    with open(csv_path, "r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def download_file(
    url: str,
    destination: Path,
    headers: dict[str, str] | None = None,
    data: dict[str, str] | None = None,
    retries: int = 3,
    backoff_factor: float = 0.5,
) -> None:
    last_exc: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            with httpx.Client(timeout=60.0) as client:
                if data is None:
                    response = client.get(url, headers=headers)
                else:
                    response = client.post(url, headers=headers, data=data)
                response.raise_for_status()
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(response.content)
            return
        except Exception as exc:  # keep broad catch to retry on network issues
            last_exc = exc
            if attempt == retries:
                raise
            sleep_for = backoff_factor * (2 ** (attempt - 1))
            print(f"Request failed (attempt {attempt}/{retries}): {exc}; retrying in {sleep_for:.1f}s", file=sys.stderr)
            time.sleep(sleep_for)


def build_download_request_from_row(row: dict[str, str]) -> tuple[str, dict[str, str], dict[str, str] | None]:
    page_url = row.get("stored_field_url") or row.get("page_url", "")
    if page_url.startswith("/"):
        page_url = urljoin(BASE_URL, page_url)

    parsed = urlparse(page_url)
    query = parse_qs(parsed.query)
    toc_id = query.get("tocId", [None])[0]
    content_id = query.get("contentId", [None])[0]

    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "*/*",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Origin": BASE_URL,
        "Referer": page_url,
        "X-Requested-With": "XMLHttpRequest",
    }

    if toc_id:
        return (f"{BASE_URL}/user/common/ofcttCntntDownload.do", headers, {"cntnt_seq_no": toc_id})
    if content_id:
        return (f"{BASE_URL}/user/common/ofcttDownload.do", headers, {"downType": "1", "ofctt_seq_no": content_id})

    raise ValueError("missing contentId and tocId for PDF download")


def download_pdfs_from_csv(
    csv_path: str,
    pdf_dir: str,
    start_seq: int | None = None,
    end_seq: int | None = None,
    retries: int = 3,
    backoff_factor: float = 0.5,
) -> None:
    items = read_items_from_csv(csv_path)
    output_dir = Path(pdf_dir)
    downloaded = 0

    for row in items:
        seq_value = row.get("seq", "").strip()
        if not seq_value:
            continue

        try:
            seq = int(seq_value)
        except ValueError:
            continue

        if start_seq is not None and seq < start_seq:
            continue
        if end_seq is not None and seq > end_seq:
            continue

        try:
            download_url, headers, data = build_download_request_from_row(row)
        except ValueError as exc:
            print(f"Skipping seq {seq}: {exc}", file=sys.stderr)
            continue

        output_path = output_dir / f"{seq}.pdf"
        if output_path.exists():
            print(f"Skipping seq {seq}: already exists", file=sys.stderr)
            continue

        print(f"Downloading seq {seq}: {download_url} ({'POST' if data else 'GET'})", file=sys.stderr)
        try:
            download_file(download_url, output_path, headers=headers, data=data, retries=retries, backoff_factor=backoff_factor)
            downloaded += 1
        except Exception as exc:
            print(f"Failed to download seq {seq}: {exc}", file=sys.stderr)
            # continue with next row so resume is possible via --start-seq
            continue

    print(f"Downloaded {downloaded} PDFs to {output_dir}", file=sys.stderr)


def find_primary_category(response: dict[str, Any]) -> dict[str, Any] | None:
    for category in response.get("data", []):
        if category.get("category_name") == "고시":
            return category
    return None


def collect_nationality_entries(page_size: int = 50, max_pages: int | None = None) -> list[dict[str, Any]]:
    base_info = get_theme_base_info(tab_type=3)
    theme_query = base_info["themeQuery"]
    pquery = build_theme_query(theme_query)
    first_page = fetch_theme_search_page(pquery, page_no=1, list_size=page_size)
    primary_category = find_primary_category(first_page)

    total_count = int(primary_category.get("count", 0)) if primary_category else 0
    pages = 1 if total_count == 0 else math.ceil(total_count / page_size)
    if max_pages is not None:
        pages = min(pages, max_pages)

    results = parse_theme_response(first_page)
    for page_no in range(2, pages + 1):
        page_response = fetch_theme_search_page(pquery, page_no=page_no, list_size=page_size)
        results.extend(parse_theme_response(page_response))

    return results


def write_json(items: list[dict[str, Any]], output_file: str) -> None:
    if output_file == "-":
        json.dump(items, sys.stdout, ensure_ascii=False, indent=2)
        sys.stdout.write("\n")
    else:
        with open(output_file, "w", encoding="utf-8") as handle:
            json.dump(items, handle, ensure_ascii=False, indent=2)


def write_csv(items: list[dict[str, Any]], output_file: str) -> None:
    if not items:
        if output_file == "-":
            return
        with open(output_file, "w", encoding="utf-8", newline="") as handle:
            handle.write("")
        return

    for idx, item in enumerate(items, start=1):
        item["seq"] = idx

    fieldnames = [
        "seq",
        "category_name",
        "category_order",
        "keyword_field_regdate",
        "stored_field_year",
        "stored_field_month",
        "stored_field_day",
        "stored_field_subject",
        "stored_category_name",
        "stored_field_url",
        "pdf_url",
        "page_url",
    ]
    if output_file == "-":
        writer = csv.DictWriter(sys.stdout, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(items)
    else:
        with open(output_file, "w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(items)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect 대한민국 관보 국적·귀화 페이지 목록")
    parser.add_argument("-o", "--output", default="-", help="Output file path, or - for stdout")
    parser.add_argument("--format", choices=["json", "csv"], default="json", help="Output format")
    parser.add_argument("--page-size", type=int, default=100, help="Number of items per request page")
    parser.add_argument("--max-pages", type=int, default=None, help="Maximum number of pages to fetch")
    parser.add_argument("--download-pdfs", action="store_true", help="Download PDFs from an existing CSV list")
    parser.add_argument("--csv-file", default="scripts_bootstrap/nationality_pages.csv", help="Path to the existing CSV file")
    parser.add_argument("--pdf-dir", default="pdfs", help="Directory to save downloaded PDFs")
    parser.add_argument("--start-seq", type=int, default=None, help="Starting seq number to download")
    parser.add_argument("--end-seq", type=int, default=None, help="Ending seq number to download")
    parser.add_argument("--retries", type=int, default=3, help="Number of retries for each download")
    parser.add_argument("--retry-delay", type=float, default=0.5, help="Base backoff delay in seconds")
    args = parser.parse_args(argv)

    if args.download_pdfs:
        download_pdfs_from_csv(
            args.csv_file,
            args.pdf_dir,
            args.start_seq,
            args.end_seq,
            retries=args.retries,
            backoff_factor=args.retry_delay,
        )
        return 0

    items = collect_nationality_entries(page_size=args.page_size, max_pages=args.max_pages)
    print(f"Collected {len(items)} nationality/naturalization entries.", file=sys.stderr)

    if args.format == "json":
        write_json(items, args.output)
    else:
        write_csv(items, args.output)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

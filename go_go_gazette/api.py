from __future__ import annotations

import json
from typing import Any, Iterator
from urllib.parse import urljoin

import httpx

from go_go_gazette.client import post_json
from go_go_gazette.config import BASE_URL


def get_theme_base_info(client: httpx.Client, tab_type: int) -> dict[str, Any]:
    return post_json(client, "/user/search/getThemeBaseInfo.do", {"tabType": str(tab_type)})


def get_daily_base_info(client: httpx.Client, search_date: str, ofctt_gubun: str = "GZT001") -> dict[str, Any]:
    return post_json(
        client,
        "/user/search/getDailyBaseInfo.do",
        {"searchDate": search_date, "ofcttGubun": ofctt_gubun},
    )


def search(
    client: httpx.Client,
    mode: str,
    query: str,
    *,
    index: str = "gwanbo",
    page_no: int = 1,
    list_size: int = 100,
    sort: str = "",
) -> dict[str, Any]:
    response = post_json(
        client,
        "/SearchRestApi.jsp",
        {
            "mode": mode,
            "index": index,
            "query": query,
            "pQuery_tmp": "",
            "pageNo": str(page_no),
            "listSize": str(list_size),
            "sort": sort,
        },
    )
    if isinstance(response, dict) and response.get("error"):
        raise RuntimeError(f"Search API error (mode={mode}): {response['error']}")
    return response


def iter_documents(response: dict[str, Any]) -> Iterator[dict[str, Any]]:
    for category in response.get("data", []) or []:
        for item in category.get("list", []) or []:
            yield item


def normalize_document_item(
    item: dict[str, Any],
    *,
    ebook_no: int,
    ebook_gubun: str,
    discovered_at: str,
) -> dict[str, Any]:
    page_url_path = item.get("stored_field_url") or ""
    pdf_url_path = item.get("stored_pdf_file_path") or ""
    category_order = item.get("stored_category_order")
    return {
        "search_key": item["search_key"],
        "ebook_no": ebook_no,
        "ebook_gubun": ebook_gubun,
        "category_order": int(category_order) if category_order not in (None, "") else None,
        "category_name": item.get("stored_category_name"),
        "subject": item.get("stored_field_subject"),
        "organ_name": item.get("stored_organ_nm"),
        "laword_nm": item.get("stored_laword_nm"),
        "regdate": item.get("keyword_field_regdate"),
        "page_no": item.get("stored_page"),
        "page_url": urljoin(BASE_URL, page_url_path) if page_url_path else None,
        "pdf_url": urljoin(BASE_URL, pdf_url_path) if pdf_url_path else None,
        "file_size": item.get("stored_file_size"),
        "raw_json": json.dumps(item, ensure_ascii=False),
        "discovered_at": discovered_at,
    }


def parse_calendar_facets(response: dict[str, Any]) -> list[dict[str, Any]]:
    data = response.get("data") or []
    if not data:
        return []

    category = data[0].get("category") or []
    if len(category) < 2:
        return []

    ebook_nodes = category[0].get("node_list") or []
    regdate_nodes = category[1].get("node_list") or []

    results = []
    for ebook_node, regdate_node in zip(ebook_nodes, regdate_nodes):
        results.append(
            {
                "ebook_no": int(ebook_node["category_value"]),
                "regdate": regdate_node["category_value"],
                "count": int(ebook_node["category_cnt"]),
            }
        )
    return results

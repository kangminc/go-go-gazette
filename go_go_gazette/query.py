from __future__ import annotations

import re

DEFAULT_CATEGORY_ORDER = "@@ORDER_NUM"

_SPECIAL_CHARS = "-_!@#$%^&*()~+|[]{}:;'\"\\,?<>=`"
_SPECIAL_TRANSLATION = str.maketrans({ch: " " for ch in _SPECIAL_CHARS})


def remove_special(text: str) -> str:
    return re.sub(r" +", " ", text.translate(_SPECIAL_TRANSLATION)).strip()


def build_field_key_clause(field_key: str, operator: str = " AND ") -> str:
    return remove_special(field_key).replace(" ", operator)


def build_theme_query(theme_query: str, category_order: str = DEFAULT_CATEGORY_ORDER) -> str:
    return f"unstored_field_subject:({theme_query}) AND keyword_category_order:({category_order})"


def build_daily_query(
    date: str,
    field_key: str = "관보(정호)",
    category_order: str = DEFAULT_CATEGORY_ORDER,
) -> str:
    field_clause = build_field_key_clause(field_key)
    return (
        f"keyword_field_regdate:[{date} TO {date}] "
        f"AND unstored_field_keyword:({field_clause}) "
        f"AND keyword_category_order:({category_order})"
    )


def build_calendar_query(start_date: str, end_date: str) -> str:
    return f"keyword_field_regdate:[{start_date} TO {end_date}]"

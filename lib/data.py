"""Helpers for reading data from Supabase."""


def fetch_all(make_query, page: int = 1000) -> list:
    """Reads every row, page by page, because Supabase returns at most 1000 rows per request.
    make_query must return a fresh query each time, for example:
        fetch_all(lambda: sb.table("payments").select("*").order("paid_at", desc=True))
    """
    rows, start = [], 0
    while True:
        chunk = make_query().range(start, start + page - 1).execute().data or []
        rows.extend(chunk)
        if len(chunk) < page:
            return rows
        start += page

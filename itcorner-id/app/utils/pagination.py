ADMIN_PER_PAGE = 10


def parse_page_arg(raw_value, default=1):
    """Parse parameter query halaman secara aman menjadi integer >= 1."""
    if raw_value is None:
        return default
    if isinstance(raw_value, bool):
        return default
    if isinstance(raw_value, int):
        return raw_value if raw_value >= 1 else default
    text = str(raw_value).strip()
    if not text.isdigit():
        return default
    value = int(text)
    return value if value >= 1 else default


def build_page_numbers(current_page, total_pages):
    """Susun daftar nomor halaman ringkas dengan elipsis (None) bila halaman > 7."""
    if total_pages <= 1:
        return [1]
    if total_pages <= 7:
        return list(range(1, total_pages + 1))

    window_start = max(1, current_page - 2)
    window_end = min(total_pages, current_page + 2)

    pages = [1]
    if window_start > 2:
        pages.append(None)
    for num in range(max(2, window_start), min(total_pages, window_end + 1)):
        pages.append(num)
    if window_end < total_pages - 1:
        pages.append(None)
    if pages[-1] != total_pages:
        pages.append(total_pages)
    return pages


def paginate_query(query, page, per_page=ADMIN_PER_PAGE):
    """Jalankan pagination server-side (COUNT + OFFSET/LIMIT) pada query SQLAlchemy."""
    safe_per_page = max(1, int(per_page))
    total = int(query.count())
    total_pages = max(1, (total + safe_per_page - 1) // safe_per_page)
    current_page = min(max(1, parse_page_arg(page, default=1)), total_pages)
    offset = (current_page - 1) * safe_per_page
    items = query.offset(offset).limit(safe_per_page).all()

    start_item = offset + 1 if total > 0 else 0
    end_item = min(offset + len(items), total) if total > 0 else 0

    pagination = {
        "page": current_page,
        "per_page": safe_per_page,
        "total": total,
        "pages": total_pages,
        "has_prev": current_page > 1,
        "has_next": current_page < total_pages,
        "prev_page": current_page - 1 if current_page > 1 else None,
        "next_page": current_page + 1 if current_page < total_pages else None,
        "start_item": start_item,
        "end_item": end_item,
        "page_numbers": build_page_numbers(current_page, total_pages),
    }
    return items, pagination

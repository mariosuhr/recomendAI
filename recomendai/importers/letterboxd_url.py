"""Extract Letterboxd film identifiers without making network requests."""

import re
from urllib.parse import urlsplit


def film_slug(url: str, *, canonical_only: bool = False) -> str | None:
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"}:
            return None
        if canonical_only:
            if (
                parsed.netloc not in {"letterboxd.com", "www.letterboxd.com"}
                or parsed.query
                or parsed.fragment
            ):
                return None
        elif parsed.hostname not in {"letterboxd.com", "www.letterboxd.com"}:
            return None
    except ValueError:
        return None

    match = re.fullmatch(r"/film/([a-zA-Z0-9-]+)/?", parsed.path)
    return match[1] if match else None

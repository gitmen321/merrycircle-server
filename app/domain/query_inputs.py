"""Transport-independent validation of discovery filter values."""

from datetime import datetime

from app.core.errors import require


def validate_discovery_filters(theme: str, sort: str, date_from: str, date_to: str):
    require(
        not theme or theme in {"christmas", "new_year", "coffee", "custom"},
        "INVALID_THEME",
        "Choose a valid theme.",
        422,
    )
    require(sort in {"date", "newest", "price"}, "INVALID_SORT", "Choose date, newest or price.", 422)
    try:
        for value in (date_from, date_to):
            if value:
                require(
                    datetime.fromisoformat(value).tzinfo is not None,
                    "INVALID_DATE",
                    "Date filters need a timezone offset.",
                    422,
                )
    except ValueError:
        require(False, "INVALID_DATE", "Use an ISO date with timezone offset.", 422)

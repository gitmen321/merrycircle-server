"""Private API responses are never stored by browsers or shared caches."""


def apply_cache_policy(response):
    response.headers["Cache-Control"] = "private, no-store"

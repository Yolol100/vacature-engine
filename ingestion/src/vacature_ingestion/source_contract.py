"""Shared source identity and execution policy."""

RETIRED_SOURCE_IDS = frozenset({"google-jobs", "serpapi", "searxng"})
RETIRED_ADAPTERS = ("serpapi_google",)

PUBLIC_JOB_HOSTS = {
    "arbeitnow-api": frozenset({"www.arbeitnow.com", "arbeitnow.com", "www.arbeitnow.co.uk"}),
    "remote-landers-api": frozenset({"remotelanders.com"}),
    "remotejobs-org": frozenset({"remotejobs.org"}),
    "working-nomads": frozenset({"www.workingnomads.com"}),
}

PUBLIC_FEED_PROVIDER_IDS = {
    "arbeitnow": "arbeitnow-api",
    "remotejobs": "remotejobs-org",
    "remotelanders": "remote-landers-api",
    "workingnomads": "working-nomads",
}

"""Reserved names of the namespace (§3, §5.6)."""

META = ".stac"
LLMS = "llms.txt"
STATUS = "status.jsonl"
LOG = "log.jsonl"
RESULT_FILES = (
    "filter.json",
    "status.json",
    "count.txt",
    "context.json",
    "results.tsv",
    "results.geojson",
)
NEXT, PREV, PAGES = "@next", "@prev", "@page"
MAX_PAGE = 9999

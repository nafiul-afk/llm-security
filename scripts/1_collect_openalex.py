import json
import os
import time
from pathlib import Path

import requests

API_KEY = os.environ.get("OPENALEX_API_KEY")
if not API_KEY:
    raise SystemExit("Set the OPENALEX_API_KEY environment variable first.")

URL = "https://api.openalex.org/works"
FILTER = (
    'title_and_abstract.search:("large language model" OR LLM OR "language models") '
    'AND (vulnerability OR "prompt injection" OR jailbreak OR "data poisoning" '
    "OR backdoor OR exploit),"
    "publication_year:2018-2026"
)
FIELDS = (
    "id,doi,title,publication_year,publication_date,type,cited_by_count,"
    "abstract_inverted_index,authorships,primary_location,topics"
)

out_path = Path(__file__).resolve().parent.parent / "data/raw/openalex.jsonl"
out_path.parent.mkdir(parents=True, exist_ok=True)

cursor = "*"
total = 0
with out_path.open("w", encoding="utf-8") as f:
    while cursor:
        params = {
            "filter": FILTER,
            "select": FIELDS,
            "per-page": 200,
            "cursor": cursor,
            "api_key": API_KEY,
        }
        r = requests.get(URL, params=params, timeout=60)
        r.raise_for_status()
        data = r.json()
        for work in data["results"]:
            f.write(json.dumps(work, ensure_ascii=False) + "\n")
        total += len(data["results"])
        cursor = data["meta"].get("next_cursor")
        print(f"Saved {total} / {data['meta']['count']} papers")
        time.sleep(0.3)  # be polite

print(f"Done. Raw data saved to {out_path}")

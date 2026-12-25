import time
import xml.etree.ElementTree as ET
from pathlib import Path

import pandas as pd
import requests

URL = "http://export.arxiv.org/api/query"
QUERY = (
    'cat:cs.CR AND (abs:"large language model" OR abs:LLM) '
    "AND submittedDate:[201801010000 TO 202612312359]"
)
BATCH = 100
NS = {
    "a": "http://www.w3.org/2005/Atom",
    "os": "http://a9.com/-/spec/opensearch/1.1/",
    "ax": "http://arxiv.org/schemas/atom",
}


def text(entry, path):
    el = entry.find(path, NS)
    return el.text.strip() if el is not None and el.text else None


rows, start, total = [], 0, None
while total is None or start < total:
    params = {
        "search_query": QUERY,
        "start": start,
        "max_results": BATCH,
        "sortBy": "submittedDate",
        "sortOrder": "ascending",
    }
    r = requests.get(URL, params=params, timeout=60)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    total = int(root.find("os:totalResults", NS).text)
    entries = root.findall("a:entry", NS)
    if not entries:
        break
    for e in entries:
        rows.append(
            {
                "arxiv_url": text(e, "a:id"),
                "title": text(e, "a:title"),
                "abstract": text(e, "a:summary"),
                "published": text(e, "a:published"),
                "updated": text(e, "a:updated"),
                "authors": "; ".join(
                    a.find("a:name", NS).text for a in e.findall("a:author", NS)
                ),
                "primary_category": (
                    e.find("ax:primary_category", NS).get("term")
                    if e.find("ax:primary_category", NS) is not None
                    else None
                ),
                "categories": "; ".join(
                    c.get("term") for c in e.findall("a:category", NS)
                ),
                "doi": text(e, "ax:doi"),
                "journal_ref": text(e, "ax:journal_ref"),
            }
        )
    start += BATCH
    print(f"Collected {len(rows)} / {total}")
    time.sleep(3)  # arXiv asks for at least 3 seconds between requests

out = Path(__file__).resolve().parent.parent / "data/raw/arxiv.csv"
out.parent.mkdir(parents=True, exist_ok=True)
pd.DataFrame(rows).to_csv(out, index=False)
print(f"Done. Raw data saved to {out}")

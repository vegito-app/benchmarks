"""Read the current public GCS generation even while the CDN caches an older index."""
import json
from urllib.parse import quote, urlencode
from urllib.request import urlopen


def latest_index(bucket):
    base = "https://storage.googleapis.com/storage/v1/b/" + quote(bucket, safe="") + "/o"
    key = "vegito-app/benchmarks/index.json"
    query = urlencode({"prefix": key, "fields": "items(name,generation)"})
    with urlopen(base + "?" + query, timeout=15) as response:
        row, = [r for r in json.load(response)["items"] if r["name"] == key]
    generation = int(row["generation"])
    url = base + "/" + quote(key, safe="") + f"?alt=media&generation={generation}"
    with urlopen(url, timeout=15) as response:
        if int(response.headers["x-goog-generation"]) != generation:
            raise ValueError("Unexpected generation")
        return response.read(), url

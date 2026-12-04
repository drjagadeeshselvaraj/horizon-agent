from pathlib import Path
from urllib.request import urlopen

url = "https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned/resolve/main/longmemeval_s_cleaned.json"
out = Path(__file__).with_name("longmemeval_s_cleaned.json")
total = 0
with urlopen(url, timeout=90) as response, out.open("wb") as f:
    expected = response.headers.get("Content-Length")
    while True:
        chunk = response.read(4 * 1024 * 1024)
        if not chunk:
            break
        f.write(chunk)
        total += len(chunk)
        print(f"Downloaded {total:,} bytes" + (f" / {expected}" if expected else ""), flush=True)
print(f"Saved {total:,} bytes to {out}")

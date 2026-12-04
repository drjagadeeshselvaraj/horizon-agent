#!/usr/bin/env bash
# Re-run every LongMemEval-S retrieval script and the paired tests in one command.
# Usage: ./run_all.sh [path/to/longmemeval_s_cleaned.json]
# Without an argument the dataset is downloaded next to this script. Outputs go to results/rerun/
# so the recorded results in results/ are never overwritten.
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
DATA=${1:-longmemeval_s_cleaned.json}
if [ ! -f "$DATA" ]; then
  [ "$#" -eq 0 ] || { echo "Dataset not found: $DATA" >&2; exit 1; }
  $PY download_dataset.py
fi
OUT=results/rerun; mkdir -p "$OUT"
$PY - "$DATA" "$OUT/dataset_sha256.txt" <<'PYEOF'
import hashlib, sys
h = hashlib.sha256()
with open(sys.argv[1], "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
line = f"{h.hexdigest()}  {sys.argv[1]}"
open(sys.argv[2], "w").write(line + "\n"); print("SHA-256:", line)
PYEOF
D=$(dirname "$DATA")
$PY run_bm25_baseline.py "$DATA" > /dev/null
$PY run_improved_retrieval.py "$DATA" > /dev/null
$PY compare_retrievers.py "$DATA" > /dev/null
$PY paired_bootstrap.py "$DATA"
for f in bm25_retrieval_results.json improved_retrieval_comparison.json small_scale_comparison.json; do
  for dir in "$D" .; do [ -f "$dir/$f" ] && mv "$dir/$f" "$OUT/$f" && break; done
done
mv -f per_query_ranks.json paired_bootstrap_results.json "$OUT/" 2>/dev/null || true
echo "Done. Results are in $OUT"

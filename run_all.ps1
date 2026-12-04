# Re-run every LongMemEval-S retrieval script and the paired tests in one command.
# Usage: .\run_all.ps1 [path\to\longmemeval_s_cleaned.json]
# Without an argument the dataset is downloaded next to this script. Outputs go to results\rerun\
# so the recorded results in results\ are never overwritten.
param([string]$Data = "")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if ($Data -eq "") {
  $Data = "longmemeval_s_cleaned.json"
  if (-not (Test-Path $Data)) { python download_dataset.py }
} elseif (-not (Test-Path $Data)) { throw "Dataset not found: $Data" }
$out = "results\rerun"; New-Item -ItemType Directory -Force $out | Out-Null
$hash = (Get-FileHash $Data -Algorithm SHA256).Hash.ToLower()
"$hash  $Data" | Set-Content "$out\dataset_sha256.txt"; Write-Host "SHA-256: $hash"
python run_bm25_baseline.py $Data | Out-Null
python run_improved_retrieval.py $Data | Out-Null
python compare_retrievers.py $Data | Out-Null
python paired_bootstrap.py $Data
$dir = Split-Path -Parent (Resolve-Path $Data)
foreach ($f in "bm25_retrieval_results.json","improved_retrieval_comparison.json","small_scale_comparison.json") {
  foreach ($d in @($dir, ".")) { $p = Join-Path $d $f; if (Test-Path $p) { Move-Item -Force $p "$out\$f"; break } }
}
foreach ($f in "per_query_ranks.json","paired_bootstrap_results.json") { if (Test-Path $f) { Move-Item -Force $f "$out\$f" } }
Write-Host "Done. Results are in $out"

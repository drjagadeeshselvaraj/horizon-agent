# Horizon Agent 0.2.0: release notes and checklist

## Changes

See `CHANGELOG.md`. Version 0.2.0 also rejects malformed permission expiries at grant time and treats conditions as true, false, or unknown; a deny rule is never skipped because its expiry or a fact it needs is missing or malformed. In short: permission context conditions are enforced (fail closed); tools can derive the facts those conditions check; equally specific rules resolve to the most restrictive mode; a replay of the manuscript's worked example (`agent/test_delegation_example.py`) and `replication/paired_bootstrap.py` were added.

## Before tagging

1. From `agent/`, run `python -m unittest test_delegation_example -v` (all tests pass).
2. Done: the paired analysis was run on the official cleaned file and its results are in `replication/results/rerun/`. Section 9.1 and Table 5 report them.
3. Confirm that the manuscript's Declarations and Section 12 match the release you are about to tag.
4. Optional: record the SHA-256 of the dataset file (`run_all` prints it; or `Get-FileHash longmemeval_s_cleaned.json -Algorithm SHA256` in PowerShell, `sha256sum longmemeval_s_cleaned.json` on macOS and Linux) and commit `results/rerun/dataset_sha256.txt`.

## Tag and publish

```text
git add -A
git commit -m "Release 0.2.0"
git tag -a v0.2.0 -m "Horizon Agent 0.2.0"
git push origin main --tags
git rev-parse v0.2.0^{commit}
```

Create a GitHub release from the tag. Section 12 already names the tag `v0.2.0`; adding the printed commit hash there is optional. Post the SSRN preprint and add its link.

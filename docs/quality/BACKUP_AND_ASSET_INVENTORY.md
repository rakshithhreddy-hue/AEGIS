# AEGIS — Backup & Asset Inventory

**Last Updated**: `2026-12-26T18:49+05:30`  
**Verified Runtime Backup**: `.cache/backups/aegis_data_20261226_184521_p26_verified.zip` (`23,030` bytes)  
**SHA-256**: `8CAA9E1C097C7E024C02CA37D3C375A46836C728A1FE88740A9DE26290E619F3`  
**Restore Target**: `.cache/restore_staging_p26_verified` (`PRAGMA integrity_check` = `ok`, `PRAGMA foreign_key_check` = `0` errors)

## Included in `-ExcludeDatasets` Backup
| Asset | Path | Size | Recovery Verification |
|---|---|---|---|
| SQLite database | `data/db/aegis.db` | ~96 KB | Restored & parity-checked (`recommendation_runs: 14`, `reference_models: 4`) |
| Runtime reports | `data/reports/` | ~0.04 MB | Included |
| Saved models | `data/models/` | 0 MB | Included |
| Uploads / exports / derived | `data/uploads/`, `data/exports/`, `data/derived/` | 0 MB | Included |

## Intentionally Excluded from `-ExcludeDatasets` Backup
| Asset | Path | Size | Recovery Procedure |
|---|---|---|---|
| VisA archive | `data/datasets/VisA_20220922.tar` | ~2.5 GB | Preserve original archive separately or re-download from official VisA source (CC BY 4.0) |
| Extracted VisA subsets | `data/datasets/visa_{pcb1,pcb2,candle}*` | ~754 MB | Re-extract deterministically via `scripts/prepare_visa_pcb1.py` |
| Neural weights | `.cache/torch/` | `9.83 MB` (`mobilenet_v3_small-047dcff4.pth`) | Re-fetch via PyTorch/torchvision when authorised |
| Virtualenv & node_modules | `backend/.venv/`, `frontend/node_modules/` | Reproducible | Reinstall from project manifests |

## Preserved Historical / Incomplete Archives
- `.cache/backups/aegis_data_20261220_120617_drill.zip` (`2,792` bytes) — verified with `.sha256`.
- `.cache/backups/aegis_data_20261226_180744_p26_rc.zip` (`2,502,595,372` bytes) — **INCOMPLETE / UNVERIFIED** (no `.sha256`, interrupted before completion; preserved untouched).

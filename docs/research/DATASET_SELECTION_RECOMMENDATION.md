# AEGIS — Dataset Selection Recommendation

**Date**: `2026-12-20`
**Host Free RAM**: `0.99 GB` | **Free Disk (`F:`)**: `180.90 GB`

## Recommended Evaluation Progression

1. **First Real Benchmark (Smallest, Most Permissive)**: **VisA** — single category (e.g., `pcb1` or `candle`, ~80–150 MB).
   - Provides pixel-level ground-truth masks.
   - Tests small defects and multi-instance scenes.
   - Smaller download than MVTec AD and uses CC BY 4.0 (confirm README terms before commercial use).

2. **Standard Academic Comparison**: **MVTec AD** — 1 texture category (e.g., `grid` or `tile`) + 1 object category (e.g., `hazelnut` or `screw`), ~200–500 MB total.
   - Requires explicit user acknowledgement of **CC BY-NC-SA 4.0** (non-commercial research only).
   - Enables direct comparison of `multiscale_texture_v1` vs `mobilenet_v3_small_v1` using Image AUROC, Pixel AUROC, Pixel AP, and AU-PRO.

3. **Structural & Logical Evaluation (Phase 7+)**: **MVTec LOCO AD** — 1 category (e.g., `splicing_connectors` or `screw_bag`).
   - Requires explicit user acknowledgement of **CC BY-NC-SA 4.0**.
   - Directly evaluates `StructuralLayoutChecker` (`EXPERIMENTAL`) separately from texture models.

## How to Run Once Placed in `data/datasets/`
```powershell
& "F:\ENGINEERING PROJECTS\AEGIS\backend\.venv\Scripts\python.exe" `
  "F:\ENGINEERING PROJECTS\AEGIS\scripts\run_benchmark.py" `
  --dataset "F:\ENGINEERING PROJECTS\AEGIS\data\datasets\<category>" `
  --algorithm patchcore_lite `
  --extractor mobilenet_v3_small_v1 `
  --output "F:\ENGINEERING PROJECTS\AEGIS\data\reports\<category>_mobilenet.json" `
  --csv "F:\ENGINEERING PROJECTS\AEGIS\data\reports\<category>_mobilenet.csv"
```

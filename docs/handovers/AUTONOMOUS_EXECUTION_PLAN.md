# AEGIS — Autonomous Execution Plan

| Unit | Description | Status | Notes |
|---|---|---|---|
| P20 | Cold-start API optimisation (`DEF-017`) | VERIFIED | Commit `266474d` (`12,915 ms -> 110.39 ms`) |
| P21 | Novelty calibration helper (`DEF-015`) | VERIFIED | Commit `78f0c5f` (`test_phase21.py`) |
| P22 | VisA `pcb2` generalisation benchmarks | VERIFIED | Commit `b66b852` |
| P23 | VisA `pcb2` accuracy investigation (`DEF-018`) | VERIFIED | Commit `821a268` (`multiscale_texture_v1` `0.9367` test AUROC) |
| P24 | Adaptive feature selection & mask reliability | VERIFIED | Commit `b862454` (`model_selection.py`, `select_extractor.py`) |
| P25 | Recommendation service, API, React tab & tests | VERIFIED | Commits `9e94b58`, `847454d` (`55 passed`, `verify_all.ps1` EXIT 0) |
| P26-BK | Backup & isolated staging restore drill | PENDING | Run `backup.ps1` & `restore.ps1` into `.cache/restore_staging` |
| P26-DOC | Final release readiness, performance & context handover docs | PENDING | `FINAL_CONTEXT_HANDOVER.md`, `FINAL_RELEASE_READINESS_REPORT.md`, `FINAL_MODEL_PERFORMANCE_REPORT.md` |
| P26-E2E | Live Playwright E2E on `Recommendations` tab | DEFERRED | Host free RAM `0.54 GB` (wait for headroom) |
| REQ-07B | Verify `resnet18_v1` (`DEF-010`) | BLOCKED | Requires free RAM > `2.0 GB` |

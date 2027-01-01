# AEGIS — Current Phase

- **Phase**: V6 Complete — Retrained Hard-Negative Stage 1 FPN, Hard-Normal Stage 2 ROI, Fresh V6SEAL External Challenge, Complete Data Archive & 31-Page Report (V2/V3/V4/V5 Immutable; **V3 Retained as Default**)
- **Default Supervised Checkpoint**: `data/models/pcb_defect_detector_v3.pt` (`SHA-256: 50dc450f7d0d7593e3f8f50d372bd3c7a884be6bd423b3200d308a1f0fa83aa1`, `T_roi=0.85`)
- **Preserved V4 Candidate**: `data/models/pcb_defect_detector_v4.pt` (`SHA-256: 9ebfc5af99471e8f871543d2e1120858a698ac9f0c8846a7d2ec3f255889ade3`, `T_roi=1.15`)
- **Preserved V5 Candidate**: `data/models/pcb_defect_detector_v5.pt` (`SHA-256: 7c8da190060ebda4cb24a5a9c041b54fdce47ee74c5809701a49c045b0bd1207`, `T_roi=0.90`, `val_macro_f1=0.8990`)
- **NEW V6 Candidate**: `data/models/pcb_defect_detector_v6.pt` (`SHA-256: a0d7d274eb21adddd0b04e00186c8e8b03b76fa203ece0d6e2c9fb6f5b357dbb`, `T_seg=0.80`, `S1_thr=0.39`, `T_roi=0.90`, `veto=0.475`, `S2_val_mf1=0.8939`; **major Stage 1 localisation & external normal-FPR breakthrough**: VisA pixel AUROC `0.7107→0.9673`, AU-PRO `0.3632→0.7254`, `CHAL` FPR `0.800→0.200`, `SEAL` FPR `0.833→0.417`, `V6SEAL` FPR `0.833→0.444`, `HIST` Recall `0.833→1.000` catching `HIST-05` bent pin, `0` FN on `HIST`/`SEAL`/`V6SEAL`; **not promoted globally over V3** because V3 still leads `v3_clean_test` overall `0.8897` vs `0.8626`, `PCBSPDefect` `0.9390` vs `0.9324`, and external FPR `0.20–0.44` still exceeds `5%` target)
- **Complete Local Data Archive**: `F:\ENGINEERING PROJECTS\AEGIS\data\exports\AEGIS_ALL_DATA_AND_INSPECTION_IMAGES.zip` (`845.4 MB`, `13,644` entries, `integrity=OK`, `SHA-256: a2ae313a36e97db2ba0e957a181e0e9cc3dd8fa024ef3e3436218ec8b45d65d3`)
- **Extracted Review Gallery**: `F:\ENGINEERING PROJECTS\AEGIS\data\exports\AEGIS_ALL_DATA_AND_INSPECTION_IMAGES\index.html`
- **Reports**: `docs/validation/v6_milestone/AEGIS_V6_COMPLETE_PRECISION_RECALL_AND_LOCALISATION_REPORT.pdf` (`31` pages, `25.76 MB`), `docs/validation/v6_milestone/AEGIS_COMPLETE_DATA_ARCHIVE_INVENTORY_REPORT.pdf` (`2` pages, `78.2 KB`)
- **Base Commit**: `05d9ed1` (V5 remediation; V6 local commit follows)
- **Production Readiness**: Academic/Research **GO** · Supervised Local Pilot **CONDITIONAL GO** · Unattended 98% Production **NO-GO** (external FPR `0.20–0.44` vs `≤5%` target and exact defect class accuracy `<90%` remain open)
- **Host Resources**: `7.83 GB` RAM total (`~1.1–1.4 GB` free), GTX 1650 Max-Q `4 GB` VRAM, `196 GB` free on `F:`.

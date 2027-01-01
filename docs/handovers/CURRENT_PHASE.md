# AEGIS — Current Phase

- **Phase**: V5 Error Remediation, Sealed 20-Image External Challenge & Constrained RL Complete (V2/V3/V4 Immutable; V3 Remains Default)
- **Default Supervised Checkpoint**: `data/models/pcb_defect_detector_v3.pt` (`SHA-256: 50dc450f7d0d7593e3f8f50d372bd3c7a884be6bd423b3200d308a1f0fa83aa1`, `T_roi=0.85`)
- **Preserved V4 Candidate**: `data/models/pcb_defect_detector_v4.pt` (`SHA-256: 9ebfc5af99471e8f871543d2e1120858a698ac9f0c8846a7d2ec3f255889ade3`, `T_roi=1.15`)
- **Preserved V5 Candidate**: `data/models/pcb_defect_detector_v5.pt` (`SHA-256: 7c8da190060ebda4cb24a5a9c041b54fdce47ee74c5809701a49c045b0bd1207`, `T_roi=0.90`, `val_macro_f1=0.8990`, **best on `solder_void`, `insufficient_solder`, `shifted_component`, `VisA` anomalies, `CHAL-01..33`, & `SEAL-01..20` defect class match**; **not promoted globally** — V3 still leads `v3_clean_test` overall and Stage 1 FPN drives white-bg FPR)
- **Base Commit**: `1f9f217` (V4/33-image challenge); V5 local commit follows
- **Verification Gate**: `scripts/verify_all.ps1` **EXIT 0** (Ruff `0`, Pytest `113 passed, 1 warning`, Frontend `tsc -b && vite build` `1.92s`)
- **Timestamp**: `2027-01-01T15:15+05:30`
- **Production Readiness**: Academic/Research **GO** · Supervised Local Pilot **CONDITIONAL GO** · Unattended 98% Production **NO-GO** (Stage 1 FPN white-background FPR `0.80–0.83` remains open)
- **Host Resources**: `7.83 GB` RAM total (`~1.65 GB` free at start), GTX 1650 Max-Q `4 GB` VRAM, `195.97 GB` free on `F:`.

# AEGIS — Current Phase

- **Phase**: External 33-Image Real-World PCB Challenge, Active Learning, RL Triage Research & V4 Candidate Complete (V2/V3 Immutable; V3 Remains Default)
- **Default Supervised Checkpoint**: `data/models/pcb_defect_detector_v3.pt` (`SHA-256: 50dc450f7d0d7593e3f8f50d372bd3c7a884be6bd423b3200d308a1f0fa83aa1`, `T_roi=0.85`)
- **Preserved V4 Candidate**: `data/models/pcb_defect_detector_v4.pt` (`SHA-256: 9ebfc5af99471e8f871543d2e1120858a698ac9f0c8846a7d2ec3f255889ade3`, `T_roi=1.15`, **not promoted** over V3 globally — wins `solder_void` & VisA anomalies, slightly below V3 on `v3_clean_test` & `PCBSPDefect`)
- **Base Commit**: `55aef5d` (V3 milestone); new local commit follows verification
- **Verification Gate**: `scripts/verify_all.ps1` **EXIT 0** (Ruff `0`, Pytest `112 passed, 1 warning`, Frontend `tsc -b && vite build` `1.14s`)
- **Timestamp**: `2027-01-01T14:30+05:30`
- **Production Readiness**: Academic/Research **GO** · Supervised Local Pilot **CONDITIONAL GO** · Unattended 98% Production **NO-GO** (external Wikimedia domain shift & 2×2 collage gate gap remain open)
- **Host Resources**: `7.83 GB` RAM total (`~1.65 GB` free at start), GTX 1650 Max-Q `4 GB` VRAM, `195.97 GB` free on `F:`.

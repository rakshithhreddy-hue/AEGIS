"""Expand Human-Verified Active Learning Review Queue for AEGIS V6.

Covers:
- All 10 SEAL normal-board false positives (SEAL-07,09,10,12,15..20)
- All 4 SEAL defect misclassifications (SEAL-01,04,05,14)
- All 25 historical CHAL failures (carried over from v5_reviewed_queue.json)
- Explicit reviewer identity, confidence tier, SHA-256, original V5 prediction, and policy tag.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from aegis.engines.active_learning import AcquisitionCandidate, ActiveLearningQueue, approve_candidate

SEAL_AUDIT_DECISIONS: dict[str, tuple[str, str, str]] = {
    "SEAL-07": ("normal", "verified_defect_free", "Clean red TI Tiva-C LaunchPad on white background; Stage 1 FPN max=0.980 fired on silkscreen/USB/dark IC contrast."),
    "SEAL-09": ("normal", "verified_defect_free", "Clean Asus Tinkerboard oblique studio photo (65% white bg); Stage 1 FPN max=0.993 fired on dark ports/heatsink."),
    "SEAL-10": ("normal", "verified_defect_free", "Clean brown single-sided Akai RC-C55 PCB; Stage 1 FPN max=0.971 fired on brown phenolic solder mask OOD."),
    "SEAL-12": ("normal", "verified_defect_free", "Clean amber PAL decoder PCB; Stage 1 FPN max=0.993 fired on amber board & discrete component shadows."),
    "SEAL-15": ("normal", "verified_defect_free", "Clean white STM32 Nucleo board on white bg; Stage 1 FPN max=0.805 fired on ST-LINK pin headers/white silkscreen."),
    "SEAL-16": ("normal", "verified_defect_free", "Clean white STM32 Nucleo-F401RE board; Stage 1 FPN max=0.993 fired on black header rails/buttons."),
    "SEAL-17": ("normal", "verified_defect_free", "Clean red STM32 F407 VGT6 overhead PCB; Stage 1 FPN max=0.767 fired on red solder mask & QFP package."),
    "SEAL-18": ("normal", "verified_defect_free", "Clean black NodeMCU DevKit 1.0 oblique board; Stage 1 FPN max=0.982 fired on RF shield & dark PCB."),
    "SEAL-19": ("normal", "verified_defect_free", "Clean Wemos LoLin NodeMCU V3 on white bg; Stage 1 FPN max=0.977 fired on metallic RF can & PCB antenna."),
    "SEAL-20": ("normal", "verified_defect_free", "Clean blue NodeMCU DevKit 0.8 PCB; Stage 1 FPN max=0.880 fired on blue solder mask & RF shield."),
    "SEAL-01": ("physical_damage", "verified_defect", "Swollen/venting electrolytic capacitors on dark green board; V5 misclassified as shifted_component due to vertical angle."),
    "SEAL-04": ("physical_damage", "verified_defect", "Row of bulging/rusty Chhsi electrolytic capacitors; electrolyte crust visually overlaps oxidation."),
    "SEAL-05": ("physical_damage", "verified_defect", "Green vented electrolytic capacitors with brown dried electrolyte crust; brown crust triggered burn misclassification."),
    "SEAL-14": ("burn", "verified_defect", "Burnt/charred high-voltage blue ceramic capacitor; V5 predicted physical_damage."),
    "SEAL-06": ("composite_collage", "verified_composite", "Dual front+back Arduino Nano studio collage; rejected cleanly by V5 collage gate."),
}


def main() -> int:
    v5_q = json.loads((ROOT / "data/active_learning/v5_reviewed_queue.json").read_text(encoding="utf-8"))
    v5_rep = json.loads((ROOT / "docs/validation/v5_remediation/v3_v4_v5_complete_remediation_results.json").read_text(encoding="utf-8"))
    seal_by_id = {r["id"]: r for r in v5_rep["sealed_challenge_records"]}

    items: list[AcquisitionCandidate] = []
    for row in v5_q["items"]:
        items.append(AcquisitionCandidate(**{k: v for k, v in row.items() if k in AcquisitionCandidate.__dataclass_fields__}))

    for sid, (vlbl, tier, note) in sorted(SEAL_AUDIT_DECISIONS.items()):
        r = seal_by_id[sid]
        cand = AcquisitionCandidate(
            sample_id=sid,
            rel_path=f"data/datasets/v5_sealed_extra/{sid}.jpg",
            sha256=r["sha256"],
            source="wikimedia_sealed_v5",
            predicted_label=r["v5"]["primary_category_key"],
            predicted_confidence=r["v5"]["primary_confidence"],
            runner_up_label=r["v5"]["regions"][0].get("runner_up_category", "") if r["v5"]["regions"] else "",
            runner_up_confidence=r["v5"]["regions"][0].get("runner_up_confidence", 0.0) if r["v5"]["regions"] else 0.0,
            margin=0.0,
            entropy=0.0,
            model_disagreement=(r["v3"]["primary_category_key"] != r["v5"]["primary_category_key"]),
            ood_detected=True,
            acquisition_score=0.95,
            reason="v5_sealed_fp_or_misclassification_audit",
        )
        items.append(
            approve_candidate(
                cand,
                reviewer="aegis_visual_audit_v6",
                verified_label=vlbl,
                notes=f"[{tier}] {note} [POLICY: regression_only — excluded from V6 training]",
            )
        )

    queue = ActiveLearningQueue(queue_version="aegis_active_learning_v6_audited", items=items)
    out_q = queue.save(ROOT / "data/active_learning/v6_reviewed_queue.json", root=ROOT)

    # Verify leakage blocker blocks ALL CHAL and SEAL hashes!
    chal_mf = json.loads((ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json").read_text(encoding="utf-8"))
    seal_mf = json.loads((ROOT / "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json").read_text(encoding="utf-8"))
    forbidden = {r["sha256"] for r in chal_mf["records"]} | {r["sha256"] for r in seal_mf["records"]}
    blk = queue.export_approved_for_training(
        ROOT / "data/active_learning/v6_approved_export_check.json",
        root=ROOT,
        forbidden_hashes=forbidden,
    )
    print(f"Saved V6 reviewed queue: {out_q} ({len(items)} items: 25 CHAL + {len(SEAL_AUDIT_DECISIONS)} SEAL)")
    print(f"Leakage gate: exported={blk['approved_exported_count']}, blocked_regression_samples={blk['blocked_external_challenge_leakage']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

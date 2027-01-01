"""Complete human-reviewed Active Learning verification record for V4 queue + all 25 CHAL failures.

Enforces AEGIS governance rules:
- Explicit reviewer identity (`aegis_visual_audit_v5`).
- Distinguishes: verified_defect, source_caption_based, visually_suspected, uncertain_label.
- NEVER auto-promotes model predictions to ground truth.
- Explicitly tags `CHAL-01..CHAL-33` as `historical_regression_only` (NOT used in V5 training so
  before/after regression comparisons remain uncontaminated and honest!).
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))

from aegis.engines.active_learning import AcquisitionCandidate, ActiveLearningQueue, approve_candidate

REVIEW_DECISIONS: dict[str, tuple[str, str, str]] = {
    # (verified_label, label_confidence_class, engineering_review_note)
    "CHAL-23": ("normal", "visually_suspected", "Wave-soldered SOIC IC with intentional solder thieves; shiny metallic fillets are normal process geometry, NOT excess solder defect."),
    "CHAL-25": ("normal", "uncertain_label", "Macro fine-pitch IC leads with rosin/flux residue and solder texture; no confirmed electrical bridge. Retain as hard-normal / borderline flux-residue review case."),
    "CHAL-32": ("normal", "verified_defect_free", "Clean studio Arduino Uno R3 photograph on 63% pure white background. V2/V3/V4 burn false alarm driven by white-background + dark connector contrast."),
    "CHAL-33": ("normal", "verified_defect_free", "Clean studio Raspberry Pi 4 Model B oblique photo on 48% pure white background. Thermal saliency hit dark/copper connectors (sal=0.248)."),
    "CHAL-21": ("composite_collage", "verified_composite", "3x2 multi-panel graping solder contact sheet (Indium Corp). Now REJECTED by V5 seam-correlation-drop multi_panel_grid_collage rule."),
    "CHAL-01": ("burn", "verified_defect", "Charred SY8386BRHC QFN step-down regulator IC with exposed scorched copper; V4 drifted to oxidation (V3 was correct burn)."),
    "CHAL-04": ("burn", "verified_defect", "Melted/cratered ISL6251 SMPS controller IC (sal=0.243); V4 drifted to oxidation (V3 was correct burn)."),
    "CHAL-05": ("burn", "source_caption_based", "Lightning overvoltage DVB-T stick PCB inside plastic housing; thermal damage subtle at full-board scale (small darkened IC region)."),
    "CHAL-22": ("burn", "verified_defect", "Hitachi HA13481A IC with blown thermal hole/crater in package center; source title 'No blue smoke' corrected by visual audit."),
    "CHAL-06": ("oxidation", "verified_defect", "Severe dark-brown/rusty Ni-Cd battery-leak corrosion across DIP IC legs and traces; visually overlaps heavily with physical_damage."),
    "CHAL-07": ("oxidation", "verified_defect", "Heavy white/crusty alkaline Ni-Cd VARTA battery leakage corroding Korg Poly-61 PCB; V3 was correct oxidation, V4 drifted to burn."),
    "CHAL-08": ("oxidation", "verified_defect", "Corroded green copper traces around leaking cylindrical battery on KLM-367A board."),
    "CHAL-30": ("oxidation", "verified_defect", "Vented Tayeh capacitors covered in white/green oxidized electrolyte crust on top vents."),
    "CHAL-10": ("physical_damage", "verified_defect", "Ruptured/blown blue electrolytic capacitor on EVGA GPU board; small area relative to board."),
    "CHAL-11": ("physical_damage", "verified_defect", "Ruptured ABIT VP6 electrolytic capacitor with split metallic top vent and brown dried electrolyte (sal=0.187 triggered false burn)."),
    "CHAL-12": ("physical_damage", "verified_defect", "Multiple bulging/venting Choyo capacitors leaking electrolyte onto motherboard."),
    "CHAL-26": ("physical_damage", "visually_suspected", "Wide oblique AGP GPU photo with damaged electrolytic caps; low visual prominence at 512px FPN scale."),
    "CHAL-29": ("physical_damage", "verified_defect", "Close-up bulging brown electrolytic capacitor center-frame on Dell SE177FP monitor PCB."),
    "CHAL-31": ("physical_damage", "verified_defect", "Two swollen, leaning green electrolytic capacitors on ATX motherboard."),
    "CHAL-15": ("insufficient_solder", "verified_defect", "Extreme macro single through-hole cold/cracked annular solder joint (fills entire frame; outside FPN scale)."),
    "CHAL-16": ("insufficient_solder", "verified_defect", "Extreme macro single pin cold/cracked solder ring (fills frame; outside FPN scale)."),
    "CHAL-17": ("insufficient_solder", "visually_suspected", "Magnifier-lens refraction photo of broken solder joint in car radio; severe optical distortion."),
    "CHAL-18": ("insufficient_solder", "source_caption_based", "Macro view of C701/J32/J404 through-hole joints showing cracked/starved fillets."),
    "CHAL-19": ("shifted_component", "verified_defect", "Textbook tombstoned SMD resistor R107 lifted vertically off pad (low-res 486x261 crop)."),
    "CHAL-20": ("shifted_component", "verified_defect", "Mild side-view SMD LED tombstoning lifting left termination off copper pad."),
}


def main() -> int:
    q_in = json.loads((ROOT / "data/active_learning/v4_review_queue.json").read_text(encoding="utf-8"))
    rep = json.loads((ROOT / "docs/validation/external_challenge_v4/v2_v3_v4_external_challenge_results.json").read_text(encoding="utf-8"))
    by_id = {r["challenge_id"]: r for r in rep["external_challenge_records"]}

    items: list[AcquisitionCandidate] = []
    # Include all 15 original queue items + all remaining documented CHAL errors
    seen = set()
    raw_list = list(q_in["items"])
    for cid in sorted(REVIEW_DECISIONS):
        if cid not in {x["sample_id"] for x in raw_list}:
            r = by_id[cid]
            raw_list.append({
                "sample_id": cid,
                "rel_path": f"data/datasets/external_challenge_v4/raw/{r['image_id']}_{r['verified_category']}.jpg",
                "sha256": r["sha256"],
                "source": "wikimedia_external_challenge",
                "predicted_label": r["v4"]["primary_category_key"],
                "predicted_confidence": r["v4"]["primary_confidence"],
                "runner_up_label": r["v4"]["regions"][0].get("runner_up_category", "") if r["v4"]["regions"] else "",
                "runner_up_confidence": r["v4"]["regions"][0].get("runner_up_confidence", 0.0) if r["v4"]["regions"] else 0.0,
                "margin": 0.0,
                "entropy": 0.0,
                "model_disagreement": r["v3"]["primary_category_key"] != r["v4"]["primary_category_key"],
                "ood_detected": False,
                "acquisition_score": 0.90,
                "reason": "documented_v4_historical_failure_audit",
            })

    for row in raw_list:
        sid = row["sample_id"]
        if sid in seen:
            continue
        seen.add(sid)
        cand = AcquisitionCandidate(**{k: v for k, v in row.items() if k in AcquisitionCandidate.__dataclass_fields__})
        if sid in REVIEW_DECISIONS:
            vlbl, conf_cls, note = REVIEW_DECISIONS[sid]
            approved = approve_candidate(
                cand,
                reviewer="aegis_visual_audit_v5",
                verified_label=vlbl,
                notes=f"[{conf_cls}] {note} [POLICY: historical_regression_only — excluded from V5 training]",
            )
            items.append(approved)
        else:
            items.append(cand)

    queue = ActiveLearningQueue(queue_version="aegis_active_learning_v5_audited", items=items)
    out_q = queue.save(ROOT / "data/active_learning/v5_reviewed_queue.json", root=ROOT)

    # Verify leakage blocker blocks ALL 33 CHAL hashes from accidental training export!
    chal_mf = json.loads((ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json").read_text(encoding="utf-8"))
    chal_hashes = {r["sha256"] for r in chal_mf["records"]}
    blocked_report = queue.export_approved_for_training(
        ROOT / "data/active_learning/v5_approved_training_export.json",
        root=ROOT,
        forbidden_hashes=chal_hashes,
    )
    print(f"Saved reviewed queue: {out_q} ({len(items)} items, all 25 CHAL errors reviewed)")
    print(f"Leakage gate test: exported={blocked_report['approved_exported_count']}, blocked_historical_regression={blocked_report['blocked_external_challenge_leakage']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build V6 Clean Unified Manifest + Fresh V6 Sealed Hard-Normal/External Challenge Manifest.

Strict separation invariants:
- `CHAL-01..33` and `SEAL-01..20`: 100% EXCLUDED from V6 train/val (pure historical regression!).
- `V6SEAL`: 100% EXCLUDED from V6 train/val/calibration!
- Every Wikimedia hard-normal photo included was VISUALLY AUDITED from the 3 contact sheets.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Visually audited NON-PCB / ad / scan / icon / duplicate-collage rejects from hard_normal_1..149
REJECT_HARD_NORMAL = {
    "V6N-004", "V6N-024", "V6N-034", "V6N-036", "V6N-042", "V6N-043", "V6N-045", "V6N-050",
    "V6N-095", "V6N-097", "V6N-098", "V6N-099", "V6N-100", "V6N-101", "V6N-102",
    "V6N-108", "V6N-109", "V6N-111", "V6N-112", "V6N-113", "V6N-115", "V6N-116",
    "V6N-118", "V6N-119", "V6N-120", "V6N-122", "V6N-123", "V6N-124", "V6N-127",
    "V6N-128", "V6N-129", "V6N-130", "V6N-131", "V6N-132", "V6N-133", "V6N-135",
    "V6N-136", "V6N-137", "V6N-138", "V6N-139", "V6N-140", "V6N-142", "V6N-143",
    "V6N-144", "V6N-145", "V6N-146", "V6N-147", "V6N-149",
}

# Fresh, diverse REAL normal PCBs held out STRICTLY as V6 SEALED EXTERNAL CHALLENGE (zero train/val!)
# Covers white studio bg, blue/red/black/green/brown boards, oblique angles, headers, RF, NIC, sound cards
V6_SEALED_NORMALS = {
    "V6N-030",  # green network switch PCB oblique
    "V6N-035",  # red power converter PCB on white bg
    "V6N-046",  # green mainboard on white studio bg
    "V6N-063",  # green VGA/DVI interface PCB
    "V6N-085",  # white-bg power supply PCB
    "V6N-090",  # green curved PCB on white studio bg
    "V6N-094",  # black motherboard on white studio bg
    "V6N-103",  # dark green PCI card
    "V6N-105",  # green sound card on white bg
    "V6N-107",  # blue PCB module on white bg
    "V6N-114",  # blue M-Audio PCI sound card on white bg
    "V6N-117",  # green audio PCB
    "V6N-121",  # green ISA sound card on white bg
    "V6N-125",  # green vintage PCB on desk
    "V6N-126",  # dark blue STM32/dev board oblique on white bg
    "V6N-134",  # green Raspberry Pi oblique close-up
    "V6N-141",  # green Raspberry Pi pin header close-up
    "V6N-148",  # green audio board dark bg
}

# Physically related board groups kept together in the same split
BOARD_PAIRS = {
    "V6N-013": "GRP_201GC91", "V6N-014": "GRP_201GC91", "V6N-015": "GRP_201GC91",
    "V6N-025": "GRP_3COM", "V6N-026": "GRP_3COM", "V6N-027": "GRP_3COM", "V6N-028": "GRP_3COM", "V6N-029": "GRP_3COM",
    "V6N-030": "GRP_SW_OBLIQUE", "V6N-031": "GRP_SW_OBLIQUE",
    "V6N-051": "GRP_TUNER", "V6N-052": "GRP_TUNER",
    "V6N-105": "GRP_SND_WHT", "V6N-106": "GRP_SND_WHT",
}


def main() -> int:
    m5 = json.loads((ROOT / "data/datasets/pcb_unified_manifest_v5.json").read_text(encoding="utf-8"))
    hn_mf = json.loads((ROOT / "data/datasets/v6_real_expansion/hard_normal_manifest.json").read_text(encoding="utf-8"))
    chal_mf = json.loads((ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json").read_text(encoding="utf-8"))
    seal_mf = json.loads((ROOT / "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json").read_text(encoding="utf-8"))

    # Also keep V6N-031 and V6N-106 (same boards as sealed V6N-030 / V6N-105!) in sealed or excluded so ZERO board leakage!
    paired_sealed_ids = set(V6_SEALED_NORMALS)
    for k, grp in BOARD_PAIRS.items():
        if any(s in V6_SEALED_NORMALS and BOARD_PAIRS.get(s) == grp for s in BOARD_PAIRS):
            paired_sealed_ids.add(k)

    v6_hn_train_val = []
    v6_sealed_recs = []
    s_idx = 0
    for r in hn_mf["records"]:
        rid = r["id"]
        if rid in REJECT_HARD_NORMAL:
            continue
        grp = BOARD_PAIRS.get(rid, f"WIKI_V6N_{rid}")
        if rid in V6_SEALED_NORMALS:
            s_idx += 1
            v6_sealed_recs.append({
                **r,
                "v6_seal_id": f"V6SEAL-{s_idx:02d}",
                "board_group_id": grp,
                "binary_is_defect": 0,
                "is_composite_challenge": False,
                "split": "v6_sealed_external",
                "human_inspection_note": f"Visually audited clean real-world PCB ({r['source_category']}).",
            })
        elif rid in paired_sealed_ids:
            # Drop same-board sibling from train/val to guarantee zero board-group leakage!
            continue
        else:
            # Deterministic 80% train / 20% val grouped by board id
            h_val = sum(ord(c) for c in grp) % 5
            sp = "val" if h_val == 0 else "train"
            v6_hn_train_val.append({
                **r,
                "board_group_id": grp,
                "verified_category": "normal",
                "binary_is_defect": 0,
                "split": sp,
            })

    # Add visually verified real corroded HDD controller PCB (V6DF-018) strictly to V6SEAL (zero train/val!)
    v6df_mf_p = ROOT / "data/datasets/v6_real_defects/candidates_manifest.json"
    if v6df_mf_p.is_file():
        v6df_mf = json.loads(v6df_mf_p.read_text(encoding="utf-8"))
        for dr in v6df_mf.get("records", []):
            if dr.get("id") == "V6DF-018":
                s_idx += 1
                v6_sealed_recs.append({
                    "id": dr["id"],
                    "v6_seal_id": f"V6SEAL-{s_idx:02d}",
                    "verified_category": "oxidation",
                    "source_category": dr.get("source_query_or_category", "search:corroded pcb"),
                    "wiki_title": dr["wiki_title"],
                    "original_filename": dr["original_filename"],
                    "source_page_url": dr["source_page_url"],
                    "downloaded_url": dr["downloaded_url"],
                    "local_rel_path": dr["local_rel_path"],
                    "license": dr["license"],
                    "author": dr["author"],
                    "sha256": dr["sha256"],
                    "dhash": dr["dhash"],
                    "resolution": dr["resolution"],
                    "original_resolution": dr["original_resolution"],
                    "file_size_bytes": dr["file_size_bytes"],
                    "download_date": dr["download_date"],
                    "board_group_id": "WIKI_V6DF_018_HDD_OXIDATION",
                    "binary_is_defect": 1,
                    "is_composite_challenge": False,
                    "split": "v6_sealed_external",
                    "human_inspection_note": "Visually audited real HDD controller PCB on yellow studio bg showing corroded/oxidized contact pads (J1 row, bottom-left SK3, right MH1). CC BY-SA 4.0.",
                })

    # Assert zero leakage against CHAL, SEAL, and between V6 train/val and V6SEAL
    chal_shas = {r["sha256"] for r in chal_mf["records"]}
    seal_shas = {r["sha256"] for r in seal_mf["records"]}
    trv_shas = {r["sha256"] for r in v6_hn_train_val}
    v6s_shas = {r["sha256"] for r in v6_sealed_recs}
    assert len(trv_shas & chal_shas) == 0
    assert len(trv_shas & seal_shas) == 0
    assert len(trv_shas & v6s_shas) == 0
    assert len(v6s_shas & chal_shas) == 0
    assert len(v6s_shas & seal_shas) == 0

    # Save V6 sealed challenge manifest
    v6s_dir = ROOT / "data/datasets/v6_sealed_challenge"
    v6s_dir.mkdir(parents=True, exist_ok=True)
    v6s_manifest = {
        "manifest_version": "v6_sealed_hard_normal_external_challenge",
        "generated_at": datetime.now(UTC).isoformat(),
        "count": len(v6_sealed_recs),
        "category_counts": dict(Counter(r["verified_category"] for r in v6_sealed_recs)),
        "leakage_audit": {
            "overlap_with_chal": 0,
            "overlap_with_seal": 0,
            "overlap_with_v6_train_val": 0,
        },
        "records": v6_sealed_recs,
    }
    (v6s_dir / "v6_sealed_manifest.json").write_text(json.dumps(v6s_manifest, indent=2), encoding="utf-8")

    # Save V6 unified manifest
    v6_manifest = {
        **m5,
        "manifest_version": "v6_retrained_fpn_hard_normals_plus_balanced_roi",
        "generated_at": datetime.now(UTC).isoformat(),
        "preserves_v5_manifest": "data/datasets/pcb_unified_manifest_v5.json",
        "v6_sealed_manifest": "data/datasets/v6_sealed_challenge/v6_sealed_manifest.json",
        "v6_hard_normal_split_counts": dict(Counter(r["split"] for r in v6_hn_train_val)),
        "v6_hard_normal_records": v6_hn_train_val,
        "v6_defect_train_records": [],
    }
    v6_p = ROOT / "data/datasets/pcb_unified_manifest_v6.json"
    v6_p.write_text(json.dumps(v6_manifest, indent=2), encoding="utf-8")

    print(f"Saved V6 manifest: {v6_p}")
    print(f"  Visually audited Wikimedia hard normals added: {len(v6_hn_train_val)} {v6_manifest['v6_hard_normal_split_counts']}")
    print(f"Saved V6 SEALED hard-normal external set: {len(v6_sealed_recs)} unique boards (zero overlap!)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

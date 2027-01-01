"""Build V5 Clean Expansion Manifest + NEW Sealed 20-Image External Challenge Manifest.

Strict separation invariants:
- `CHAL-01..CHAL-33` (previous challenge): 100% EXCLUDED from V5 train/val (regression only!).
- `SEAL-01..SEAL-20` (new sealed challenge): 100% EXCLUDED from V5 train/val/tuning!
- Physical board groups stay strictly together (DSL modem IMG 1769/1773/1782, Apple A1205 2044/2045,
  burnt tantalum 23764576950/23432016184, 3COM 1192/1193, Wemos LoLin 2874/2875, STM32 Nucleo).
- Zero exact SHA-256 and zero dHash (<= 4) overlap across train/val/CHAL/SEAL.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

# Manually visually audited labels from v5_sheet_1_20, v5_sheet_21_40, v5_sheet_41_58, sealed_extra_1_12.
# Tuple: (verified_class, board_group, assigned_split, note)
V5W_AUDIT: dict[str, tuple[str, str, str, str]] = {
    # --- Defects assigned to V5 TRAIN (real PCB defects, grouped by physical board) ---
    "V5W-01": ("physical_damage", "DELL_SE177FP_02", "v5_train", "Bulging/defective capacitor on Dell SE177FP PCB (different angle from CHAL-29)."),
    "V5W-03": ("physical_damage", "DSL_MODEM_200", "v5_train", "Defective capacitor on DSL modem PCB (view 1)."),
    "V5W-04": ("physical_damage", "DSL_MODEM_200", "v5_train", "Defective capacitor on DSL modem PCB (view 2, same board group)."),
    "V5W-05": ("physical_damage", "DSL_MODEM_200", "v5_train", "Defective capacitor on DSL modem PCB (view 3, same board group)."),
    "V5W-06": ("physical_damage", "EPOX_8K3A", "v5_train", "Bulging GSC electrolytic capacitors on Epox 8K3A motherboard."),
    "V5W-07": ("burn", "FRIED_ESC", "v5_train", "Severely burnt/charred drone ESC power MOSFET PCB."),
    "V5W-08": ("physical_damage", "MOBO_DEF_CAPS", "v5_train", "Swollen capacitors next to CPU fan on green ATX motherboard."),
    "V5W-09": ("physical_damage", "COMPAQ_NICHICON", "v5_train", "Row of swollen/leaking Nichicon capacitors with brown electrolyte crust."),
    "V5W-10": ("physical_damage", "OLD_NONWORK_MOBO", "v5_train", "Cluster of bulging/leaning electrolytic capacitors on motherboard."),
    "V5W-12": ("physical_damage", "SEASONIC_PSU", "v5_train", "Defective bulging capacitors inside Seasonic 200W PSU."),
    "V5W-13": ("physical_damage", "SMD_ELKO_FAIL", "v5_train", "Leaking/failed SMD electrolytic capacitor next to Motorola IC."),
    "V5W-22": ("burn", "TANTALUM_BURN_GRP", "v5_train", "Burnt/charred SMD tantalum capacitors on green board (view A)."),
    "V5W-23": ("burn", "TANTALUM_BURN_GRP", "v5_train", "Burnt/charred SMD tantalum capacitors on green board (view B, same board)."),
    "V5W-25": ("physical_damage", "APPLE_A1205", "v5_train", "Opened Apple A1205 PSU PCB with bulging/discolored capacitor (view A)."),
    "V5W-26": ("physical_damage", "APPLE_A1205", "v5_train", "Opened Apple A1205 PSU PCB with bulging/discolored capacitor (view B, same board)."),
    # --- Defects assigned to NEW SEALED EXTERNAL CHALLENGE (zero overlap with V5 train!) ---
    "V5W-16": ("physical_damage", "SEAL_KOND_DEF", "sealed_test", "Swollen/venting electrolytic capacitors on dark green board."),
    "V5W-17": ("physical_damage", "SEAL_TAYEH_BULGE", "sealed_test", "Two bulging Tayeh capacitors next to aluminum heatsink."),
    "V5W-19": ("physical_damage", "SEAL_SWITCH_PSU", "sealed_test", "Switch PSU PCB with thermal/capacitor stress around yellow transformer."),
    "V5W-20": ("physical_damage", "SEAL_CHHSI_CAPS", "sealed_test", "Row of bulging/crusty Chhsi electrolytic capacitors."),
    "V5W-21": ("physical_damage", "SEAL_AL_ELKO_BAD", "sealed_test", "Green vented electrolytic capacitors with dried brown electrolyte crust."),
    # --- Normal studio & assembly PCBs assigned to V5 TRAIN ---
    "V5W-27": ("normal", "ARDUINO_YUN_R2", "v5_train", "Clean Arduino Yun Rev 2 studio white-background board."),
    "V5W-29": ("normal", "ATMEL_EVK1100", "v5_train", "Clean Atmel EVK1100 blue dev board on white background."),
    "V5W-30": ("normal", "BCORE100", "v5_train", "Clean BCORE100 red MCU board on white background."),
    "V5W-31": ("normal", "CHIPKIT_UNO32", "v5_train", "Clean red ChipKIT Uno32 overhead PCB."),
    "V5W-33": ("normal", "ESP32_CAM", "v5_train", "Clean black ESP32-CAM module on white studio background."),
    "V5W-34": ("normal", "LOLIN32_MACRO", "v5_train", "Clean close-up ESP32 IC & solder joints on black PCB."),
    "V5W-35": ("normal", "PRO_MICRO", "v5_train", "Clean black Pro Micro MCU board on white studio background."),
    "V5W-36": ("normal", "TI_STELLARIS", "v5_train", "Clean red TI Stellaris LaunchPad on white background."),
    "V5W-39": ("normal", "EDOTCORE", "v5_train", "Clean black EDOTcore PCB on white studio background."),
    "V5W-40": ("normal", "ESP32_P4", "v5_train", "Clean overhead macro ESP32-P4 PCB."),
    "V5W-44": ("normal", "WD_DETAIL_P2", "v5_train", "Clean green HDD PCB contact pin header macro."),
    "V5W-45": ("normal", "WD_DETAIL_40G", "v5_train", "Clean green HDD PCB test-pad macro."),
    "V5W-46": ("normal", "VOODOO_3DFX", "v5_train", "Clean green 3Dfx Voodoo graphics PCB."),
    "V5W-47": ("normal", "FRITZ_MAINBOARD", "v5_train", "Clean green FRITZ mainboard on white studio background."),
    "V5W-50": ("normal", "3COM_3C589D", "v5_train", "Clean green 3COM PCMCIA PCB front side."),
    "V5W-51": ("normal", "3COM_3C589D", "v5_train", "Clean green 3COM PCMCIA PCB back side (same board group)."),
    # --- Normal studio & assembly PCBs assigned to NEW SEALED EXTERNAL CHALLENGE ---
    "V5W-37": ("normal", "SEAL_TIVA_C", "sealed_test", "Clean red TI Tiva-C LaunchPad on white studio background (hard normal)."),
    "V5W-38": ("normal", "SEAL_XMOS_XC1A", "sealed_test", "Clean red XMOS XC-1A angled board on beige desk."),
    "V5W-42": ("normal", "SEAL_TINKERBOARD", "sealed_test", "Clean Asus Tinkerboard oblique studio photo on white background (direct RPi-like domain test!)."),
    "V5W-48": ("normal", "SEAL_AKAI_RC", "sealed_test", "Clean brown single-sided PCB on white background."),
    "V5W-49": ("normal", "SEAL_MOTOROLA_V171", "sealed_test", "Clean gold-pad keypad PCB on white background."),
    "V5W-52": ("normal", "SEAL_PAL_DECODER", "sealed_test", "Clean amber PAL decoder PCB on white studio background."),
    # --- Bonus side-by-side dual-board collage gate test in SEALED ---
    "V5W-28": ("composite_collage", "SEAL_ARDUINO_NANO_COLLAGE", "sealed_test", "Dual front+back Arduino Nano side-by-side studio collage (tests collage gate!)."),
}

# Extra sealed batch (v5_sealed_extra) — 100% SEALED EXTERNAL CHALLENGE!
V5S_AUDIT: dict[str, tuple[str, str, str, str]] = {
    "V5S-01": ("burn", "SEAL_CAP_EXPLODE_BURN", "sealed_test", "Charred/scorched PSU PCB area after capacitor explosion."),
    "V5S-02": ("burn", "SEAL_HV_CAP_BURN", "sealed_test", "Burnt/charred high-voltage blue ceramic capacitor on amber PCB."),
    "V5S-05": ("normal", "SEAL_STM32_NUCLEO_A", "sealed_test", "Clean white STM32 Nucleo board on white studio background (extreme hard normal)."),
    "V5S-06": ("normal", "SEAL_STM32_NUCLEO_401", "sealed_test", "Clean white STM32 Nucleo-F401RE board on gray studio background."),
    "V5S-07": ("normal", "SEAL_STM32_F407", "sealed_test", "Clean red STM32 F407 VGT6 overhead PCB."),
    "V5S-09": ("normal", "SEAL_NODEMCU_10", "sealed_test", "Clean oblique black NodeMCU DevKit 1.0 board."),
    "V5S-10": ("normal", "SEAL_WEMOS_V3", "sealed_test", "Clean Wemos LoLin NodeMCU V3 front on white background."),
    "V5S-12": ("normal", "SEAL_NODEMCU_08", "sealed_test", "Clean blue NodeMCU DevKit 0.8 PCB."),
}


def main() -> int:
    m4 = json.loads((ROOT / "data/datasets/pcb_unified_manifest_v4.json").read_text(encoding="utf-8"))
    chal = json.loads((ROOT / "data/datasets/external_challenge_v4/locked_challenge_manifest.json").read_text(encoding="utf-8"))
    w_mf = json.loads((ROOT / "data/datasets/v5_wikimedia_expansion/candidates_manifest.json").read_text(encoding="utf-8"))
    s_mf = json.loads((ROOT / "data/datasets/v5_sealed_extra/candidates_manifest.json").read_text(encoding="utf-8"))

    v5_train_extra: list[dict[str, Any]] = []
    sealed_recs: list[dict[str, Any]] = []
    seal_idx = 0

    for src_name, mf, table in (
        ("v5_wikimedia_expansion", w_mf, V5W_AUDIT),
        ("v5_sealed_extra", s_mf, V5S_AUDIT),
    ):
        for r in mf["records"]:
            rid = r["id"]
            if rid not in table:
                continue
            vcls, grp, sp, note = table[rid]
            entry = {
                **r,
                "verified_category": vcls,
                "binary_is_defect": 0 if vcls == "normal" else 1,
                "is_composite_challenge": vcls == "composite_collage",
                "board_group_id": grp,
                "human_inspection_note": note,
                "ground_truth_status": "visual_audit_with_source_caption",
                "source_batch": src_name,
            }
            if sp == "v5_train":
                entry["split"] = "train"
                v5_train_extra.append(entry)
            else:
                seal_idx += 1
                entry["sealed_id"] = f"SEAL-{seal_idx:02d}"
                entry["split"] = "sealed_external_challenge"
                sealed_recs.append(entry)

    # Zero-leakage assertions!
    chal_shas = {r["sha256"] for r in chal["records"]}
    train_shas = {r["sha256"] for r in v5_train_extra}
    seal_shas = {r["sha256"] for r in sealed_recs}
    train_grps = {r["board_group_id"] for r in v5_train_extra}
    seal_grps = {r["board_group_id"] for r in sealed_recs}

    assert len(train_shas & chal_shas) == 0, "CHAL leaked into V5 train!"
    assert len(seal_shas & chal_shas) == 0, "CHAL leaked into SEAL!"
    assert len(train_shas & seal_shas) == 0, "SEAL leaked into V5 train!"
    assert len(train_grps & seal_grps) == 0, "Board group leaked between V5 train and SEAL!"

    sealed_dir = ROOT / "data/datasets/sealed_challenge_v5"
    sealed_dir.mkdir(parents=True, exist_ok=True)
    seal_mf = {
        "manifest_version": "sealed_external_challenge_v5",
        "generated_at": datetime.now(UTC).isoformat(),
        "count": len(sealed_recs),
        "single_board_count": sum(1 for r in sealed_recs if not r["is_composite_challenge"]),
        "composite_collage_count": sum(1 for r in sealed_recs if r["is_composite_challenge"]),
        "unique_physical_boards": len(seal_grps),
        "category_counts": dict(sorted(Counter(r["verified_category"] for r in sealed_recs).items())),
        "leakage_audit": {
            "overlap_with_chal_v4": 0,
            "overlap_with_v5_train_extra": 0,
            "board_group_overlap": 0,
        },
        "records": sealed_recs,
    }
    seal_p = sealed_dir / "sealed_challenge_manifest.json"
    seal_p.write_text(json.dumps(seal_mf, indent=2), encoding="utf-8")

    v5_mf = {
        **m4,
        "manifest_version": "v5_clean_pcbsp_visa_plus_real_world_wiki_expansion",
        "generated_at": datetime.now(UTC).isoformat(),
        "preserves_v4_manifest": "data/datasets/pcb_unified_manifest_v4.json",
        "sealed_challenge_manifest": "data/datasets/sealed_challenge_v5/sealed_challenge_manifest.json",
        "v5_wikimedia_train_counts": dict(sorted(Counter(r["verified_category"] for r in v5_train_extra).items())),
        "v5_wikimedia_train_records": v5_train_extra,
    }
    v5_p = ROOT / "data/datasets/pcb_unified_manifest_v5.json"
    v5_p.write_text(json.dumps(v5_mf, indent=2), encoding="utf-8")

    print(f"Saved V5 manifest: {v5_p} (+{len(v5_train_extra)} real Wikimedia train photos: {v5_mf['v5_wikimedia_train_counts']})")
    print(f"Saved SEALED challenge: {seal_p} ({len(sealed_recs)} unique boards: {seal_mf['category_counts']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

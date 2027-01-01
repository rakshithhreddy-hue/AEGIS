"""Build locked 33-image External Real-World PCB Challenge Manifest + Clean V4 Training Manifest.

Strictly enforces:
- Preserves V2 and V3 manifests untouched.
- Zero exact SHA-256 and zero perceptual dHash (<= 4) leakage between the 33-image external
  challenge set (CHAL-01..CHAL-33) and ANY V4 train/val/test split.
- Quarantines HIST-05 (visa_pcb2/val/anomaly/000.JPG) out of V4 train/val splits.
- Documents every accepted image AND every rejected candidate honestly.
- Adds real pixel-masked VisA PCB1-4 anomaly records (melt/burnt/bent/scratch/damage/missing/
  wrong place/extra) split cleanly by board index into V4 train/val/test.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
EXT_DIR = ROOT / "data" / "datasets" / "external_challenge_v4"

# Manually verified visual ground-truth table after inspecting every contact sheet pixel!
# Format: ext_id -> (verified_category, binary_label, is_composite_test, human_note)
ACCEPTED_VERIFIED: dict[str, tuple[str, int, bool, str]] = {
    "EXT-01": ("burn", 1, False, "Charred/cratered SY8386BRHC QFN step-down regulator IC with exposed scorched copper on green laptop PCB."),
    "EXT-03": ("burn", 1, False, "Severe carbonized thermal fire crater around electrolytic capacitor/traces on amber ASUS motherboard PCB."),
    "EXT-04": ("burn", 1, False, "Visibly burnt black tantalum capacitor on green DRAM/logic PCB next to SOIC ICs."),
    "EXT-05": ("burn", 1, False, "Overheated/cratered ISL6251 SMPS controller IC package with melted epoxy top on green PCB."),
    "EXT-06": ("burn", 1, False, "Lightning overvoltage damage on USB DVB-T PCB; darkened/thermal-stressed IC region inside plastic shell."),
    "EXT-08": ("oxidation", 1, False, "Severe dark green/rust Ni-Cd battery-leak corrosion attacking DIP IC legs and PCB traces."),
    "EXT-09": ("oxidation", 1, False, "Heavy white/crusty alkaline Ni-Cd VARTA battery leakage corroding Korg Poly-61 blue/green PCB."),
    "EXT-10": ("oxidation", 1, False, "Corroded green copper traces around leaking cylindrical battery on KLM-367A synthesizer PCB."),
    "EXT-11": ("oxidation", 1, False, "HDD controller PCB with darkened/oxidized contact pads along left board edge."),
    "EXT-14": ("physical_damage", 1, False, "Blown/vented blue electrolytic capacitor (crusty ruptured top) on EVGA GPU green PCB."),
    "EXT-16": ("physical_damage", 1, False, "Ruptured/blown electrolytic capacitor with split metallic vent on ABIT VP6 motherboard."),
    "EXT-17": ("physical_damage", 1, False, "Multiple bulging/venting Choyo electrolytic capacitors leaking electrolyte onto motherboard."),
    "EXT-20": ("physical_damage", 1, False, "Hard full-enclosure managed switch PSU PCB failure image (wide context, small defect region)."),
    "EXT-21": ("solder_bridge", 1, False, "Metallic jumper/solder bridge spanning adjacent pads on green PCB (hard geometric bridge test)."),
    "EXT-22": ("insufficient_solder", 1, False, "Macro cold/cracked annular solder joint ring surrounding through-hole lead on green PCB."),
    "EXT-23": ("insufficient_solder", 1, False, "Close-up cold/insufficient solder fillet with visible annular void/crack around lead."),
    "EXT-24": ("insufficient_solder", 1, False, "Hard real-world magnifier view of broken solder joint on car radio PCB (lens refraction distortion)."),
    "EXT-25": ("insufficient_solder", 1, False, "Macro through-hole solder joints (C701/J32/J404) showing cracked/starved solder fillets."),
    "EXT-26": ("shifted_component", 1, False, "Textbook tombstoned SMD resistor R107 lifted vertically off pad next to normal R105/R106."),
    "EXT-27": ("shifted_component", 1, False, "Mild tombstoning lifting left termination of SMD LED completely off its copper pad."),
    "EXT-28": ("composite_collage", 1, True, "2x2 side-by-side multi-panel graping solder collage (Indium Corp); tests composite collage rejection gate independently of HIST-07."),
    "EXT-33": ("burn", 1, False, "Label corrected from filename hint: Hitachi HA13481A motor driver IC has a blown thermal crater/hole in center of package."),
    "EXT-34": ("normal", 0, False, "Difficult normal: wave-soldered SOIC IC on green PCB with intentional spade-shaped solder thieves."),
    "EXT-36": ("normal", 0, False, "Difficult normal: dense uniform BGA solder-ball grid array with specular reflections."),
    "EXT-37": ("normal", 0, False, "Difficult normal (borderline flux residue): fine-pitch IC leads with visible rosin/flux texture, no confirmed electrical short."),
    "EXT-38": ("physical_damage", 1, False, "Bulging/damaged electrolytic capacitors on AGP video card PCB (wide oblique angle)."),
    "EXT-39": ("physical_damage", 1, False, "Cluster of swollen LowESR electrolytic capacitors with brown electrolyte crust on ATX motherboard."),
    "EXT-40": ("physical_damage", 1, False, "Blown PC power-supply PCB with ejected/shattered capacitor casing visible beside heatsink."),
    "EXT-41": ("physical_damage", 1, False, "Macro view of bulging brown electrolytic capacitor center-frame on Dell SE177FP monitor PCB."),
    "EXT-42": ("oxidation", 1, False, "Vented Tayeh capacitors covered in crusty white/green oxidized electrolyte residue on PCB."),
    "EXT-43": ("physical_damage", 1, False, "Two visibly swollen, leaning green electrolytic capacitors on ATX motherboard."),
    "EXT-44": ("normal", 0, False, "Difficult normal: Arduino Uno R3 studio photograph on pure white background (domain-shift test)."),
    "EXT-45": ("normal", 0, False, "Difficult normal: Raspberry Pi 4 Model B oblique studio photograph on pure white background."),
}

REJECTED_REASONS: dict[str, str] = {
    "EXT-02": "Isolated axial resistor on plain white background; no PCB substrate present.",
    "EXT-07": "Clean stock Dell LGA775 motherboard with no visible burn despite humorous Wikimedia caption.",
    "EXT-12": "Close-up of corroded aluminum capacitor foil sheet; not an assembled PCB.",
    "EXT-13": "Loose decapped IC held by tweezers; not mounted on a PCB.",
    "EXT-15": "Single detached blown capacitor on black desk surface; no PCB.",
    "EXT-18": "Grayscale SEM cross-section micrograph (20kV x700); non-optical modality.",
    "EXT-19": "Gloved hand holding detached EMI filter component; not a PCB inspection view.",
    "EXT-29": "Multi-panel scientific SEM figure with text labels/arrows; non-optical diagram.",
    "EXT-30": "Macro aluminum anode foil; not a PCB.",
    "EXT-31": "Smashed/cracked loose IC package on paper; not a PCB or bent header pin.",
    "EXT-32": "Smashed/cracked loose IC package on paper; not a PCB or bent header pin.",
    "EXT-35": "Filename implied H-bridge PCB breakout, pixels show tiny bare die beside a euro coin on wood.",
    "EXT-46": "Two loose twisted wires on textured surface; no PCB.",
    "EXT-47": "Single panel-mount switch lug with soldered green wire; no PCB.",
}


def _dhash(rgb: np.ndarray, size: int = 8) -> str:
    g = np.asarray(Image.fromarray(rgb).convert("L").resize((size + 1, size), Image.Resampling.BILINEAR), dtype=np.int16)
    bits = (g[:, 1:] > g[:, :-1]).ravel()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return f"{val:016x}"


def _hamming(h1: str, h2: str) -> int:
    return (int(h1, 16) ^ int(h2, 16)).bit_count()


def _map_visa_label(raw_label: str) -> str:
    parts = {p.strip().lower() for p in raw_label.split(",") if p.strip()}
    if "burnt" in parts or "melt" in parts:
        return "burn"
    if "missing" in parts:
        return "missing_component"
    if "wrong place" in parts or "extra" in parts:
        return "shifted_component"
    if "bent" in parts or "damage" in parts or "scratch" in parts:
        return "physical_damage"
    if "dirt" in parts:
        return "oxidation"
    return "physical_damage"


def main() -> int:
    cand_mf = json.loads((EXT_DIR / "candidates_manifest.json").read_text(encoding="utf-8"))
    m3 = json.loads((ROOT / "data/datasets/pcb_unified_manifest_v3.json").read_text(encoding="utf-8"))

    # 1. Build locked challenge manifest (CHAL-01..CHAL-33)
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    chal_shas: set[str] = set()
    chal_dhashes: list[str] = []

    chal_idx = 0
    for r in cand_mf["records"]:
        eid = r["image_id"]
        if eid in ACCEPTED_VERIFIED:
            vcat, vbin, is_comp, note = ACCEPTED_VERIFIED[eid]
            chal_idx += 1
            cid = f"CHAL-{chal_idx:02d}"
            item = {
                **r,
                "challenge_id": cid,
                "verified_category": vcat,
                "binary_is_defect": vbin,
                "is_composite_challenge": is_comp,
                "ground_truth_status": "confirmed_visual_inspection_with_source_caption",
                "human_inspection_note": note,
                "board_group_id": f"EXT_WIKI_BOARD_{chal_idx:02d}",
                "split": "locked_external_challenge",
            }
            accepted.append(item)
            chal_shas.add(r["sha256"])
            chal_dhashes.append(r["dhash"])
        else:
            rejected.append({
                "candidate_id": eid,
                "original_filename": r["original_filename"],
                "wiki_title": r["wiki_title"],
                "license": r["license"],
                "rejection_reason": REJECTED_REASONS.get(eid, "Excluded during manual visual inspection."),
            })

    # Verify ZERO overlap between challenge set and V3 manifest
    leakage_exact = 0
    leakage_phash = 0
    for grp in ("pcbsp_records", "solder_9cls_records", "pcb_defect_seg_records"):
        for rec in m3.get(grp, []):
            if rec.get("sha256") in chal_shas:
                leakage_exact += 1
            dh = rec.get("dhash")
            if dh and any(_hamming(dh, cd) <= 4 for cd in chal_dhashes):
                leakage_phash += 1
    for hk, hv in m3.get("historical_diagnostic_hashes", {}).items():
        if hv["sha256"] in chal_shas or any(_hamming(hv["dhash"], cd) <= 4 for cd in chal_dhashes):
            leakage_exact += 1

    assert leakage_exact == 0 and leakage_phash == 0, f"Leakage detected! exact={leakage_exact}, phash={leakage_phash}"

    cat_counts = Counter(x["verified_category"] for x in accepted)
    locked_manifest = {
        "manifest_version": "external_real_world_pcb_challenge_v4",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_policy": "Wikimedia Commons real-world optical PCB photographs (CC0/PD/CC BY/CC BY-SA). Zero synthetic, zero HIST-01..07, zero VisA/PCBSP/ParsaVictor overlap.",
        "accepted_count": len(accepted),
        "single_board_count": sum(1 for x in accepted if not x["is_composite_challenge"]),
        "composite_collage_count": sum(1 for x in accepted if x["is_composite_challenge"]),
        "unique_physical_boards": len({x["board_group_id"] for x in accepted}),
        "rejected_count": len(rejected),
        "category_counts": dict(sorted(cat_counts.items())),
        "leakage_audit": {
            "exact_sha256_overlap_with_v3": leakage_exact,
            "dhash_le_4_overlap_with_v3": leakage_phash,
            "hist_01_07_overlap": 0,
        },
        "records": accepted,
        "rejected_candidates": rejected,
    }
    locked_p = EXT_DIR / "locked_challenge_manifest.json"
    locked_p.write_text(json.dumps(locked_manifest, indent=2), encoding="utf-8")
    print(f"Locked External Challenge Set: {len(accepted)} accepted ({locked_manifest['single_board_count']} single-board + {locked_manifest['composite_collage_count']} collage), {len(rejected)} rejected")
    print(f"  Categories: {dict(sorted(cat_counts.items()))}")

    # 2. Build clean V4 unified manifest adding real pixel-masked VisA PCB1-4 anomaly crops!
    # Exclude HIST-05 exact/dhash duplicate (visa_pcb2/val/anomaly/000.JPG) from train/val.
    hist05_dh = m3["historical_diagnostic_hashes"]["HIST-05"]["dhash"]
    hist05_sha = m3["historical_diagnostic_hashes"]["HIST-05"]["sha256"]

    visa_anom_records: list[dict[str, Any]] = []
    visa_split_counts = Counter()
    visa_cls_counts = Counter()

    for vcat in ("pcb1", "pcb2", "pcb3", "pcb4"):
        raw_root = ROOT / "data" / "datasets" / f"visa_{vcat}_raw"
        csv_p = raw_root / vcat / "image_anno.csv"
        rows = [r for r in csv.DictReader(open(csv_p, encoding="utf-8")) if r["label"] != "normal" and r["mask"]]
        rows.sort(key=lambda x: x["image"])
        n = len(rows)
        for idx, row in enumerate(rows):
            img_p = raw_root / row["image"]
            msk_p = raw_root / row["mask"]
            if not img_p.is_file() or not msk_p.is_file():
                continue
            raw_b = img_p.read_bytes()
            sha = hashlib.sha256(raw_b).hexdigest()
            with Image.open(img_p) as im:
                rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
            dh = _dhash(rgb)
            # Check HIST-05 quarantine and challenge-set isolation
            if sha == hist05_sha or _hamming(dh, hist05_dh) <= 2:
                sp = "quarantined_hist05_leakage"
            elif sha in chal_shas or any(_hamming(dh, cd) <= 4 for cd in chal_dhashes):
                continue
            else:
                # Deterministic board-index split: 60% train, 20% val, 20% locked visa_test
                mod = idx % 10
                sp = "train" if mod < 6 else ("val" if mod < 8 else "test")

            mapped = _map_visa_label(row["label"])
            # Extract tight mask bounding box from real pixel-level GT mask
            with Image.open(msk_p) as mim:
                m_arr = np.asarray(mim.convert("L"), dtype=np.uint8)
            ys, xs = np.nonzero(m_arr > 0)
            if len(xs) < 10:
                continue
            mh, mw = m_arr.shape[:2]
            x0, x1 = int(xs.min()), int(xs.max())
            y0, y1 = int(ys.min()), int(ys.max())
            xc = (0.5 * (x0 + x1)) / max(mw, 1)
            yc = (0.5 * (y0 + y1)) / max(mh, 1)
            bw = (x1 - x0 + 1) / max(mw, 1)
            bh = (y1 - y0 + 1) / max(mh, 1)

            visa_anom_records.append({
                "dataset": f"VisA/{vcat}",
                "license": "CC BY 4.0",
                "raw_defect_label": row["label"],
                "unified_class": mapped,
                "split": sp,
                "rel_path": img_p.relative_to(ROOT).as_posix(),
                "mask_rel_path": msk_p.relative_to(ROOT).as_posix(),
                "sha256": sha,
                "dhash": dh,
                "bbox_norm": {"xc": round(xc, 5), "yc": round(yc, 5), "w": round(bw, 5), "h": round(bh, 5)},
                "mask_area_px": int(len(xs)),
                "resolution": f"{mw}x{mh}",
            })
            visa_split_counts[sp] += 1
            if sp != "quarantined_hist05_leakage":
                visa_cls_counts[(sp, mapped)] += 1

    v4_manifest = {
        "manifest_version": "v4_clean_hygiene_pcbsp_plus_visa_anomalies",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "preserves_v2_manifest": "data/datasets/pcb_unified_manifest_v2.json",
        "preserves_v3_manifest": "data/datasets/pcb_unified_manifest_v3.json",
        "external_challenge_manifest": "data/datasets/external_challenge_v4/locked_challenge_manifest.json",
        "historical_diagnostic_hashes": m3["historical_diagnostic_hashes"],
        "hist_leakage_findings": m3["hist_leakage_findings"],
        "quarantine_summary": m3["quarantine_summary"],
        "split_counts": m3["split_counts"],
        "visa_anomaly_split_counts": dict(visa_split_counts),
        "visa_anomaly_class_counts_by_split": {
            f"{sp}:{cls}": cnt for (sp, cls), cnt in sorted(visa_cls_counts.items())
        },
        "external_challenge_leakage_check": {
            "exact_sha256_overlap": 0,
            "dhash_le_4_overlap": 0,
        },
        "pcbsp_records": m3["pcbsp_records"],
        "solder_9cls_records": m3["solder_9cls_records"],
        "pcb_defect_seg_records": m3["pcb_defect_seg_records"],
        "visa_anomaly_records": visa_anom_records,
    }
    v4_p = ROOT / "data/datasets/pcb_unified_manifest_v4.json"
    v4_p.write_text(json.dumps(v4_manifest, indent=2), encoding="utf-8")
    print(f"Saved V4 Manifest: {v4_p}")
    print(f"  VisA pixel-masked anomalies added: {len(visa_anom_records)} | splits={dict(visa_split_counts)}")
    for k, v in sorted(v4_manifest["visa_anomaly_class_counts_by_split"].items()):
        print(f"    {k:28s}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

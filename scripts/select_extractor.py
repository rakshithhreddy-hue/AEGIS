"""CLI for AEGIS adaptive validation-only feature extractor selection."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from aegis.core.paths import ensure_within_root
from aegis.engines.model_selection import (
    DEFAULT_CANDIDATES,
    SUPPORTED_POLICIES,
    CandidateConfig,
    select_best_extractor,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="AEGIS validation-only adaptive feature extractor selection")
    parser.add_argument("--dataset", required=True, help="Dataset directory inside AEGIS_ROOT")
    parser.add_argument(
        "--candidates",
        nargs="+",
        default=[c.extractor for c in DEFAULT_CANDIDATES],
        help="Candidate extractor names",
    )
    parser.add_argument("--policy", default="balanced", choices=list(SUPPORTED_POLICIES))
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--image-size", type=int, default=512)
    parser.add_argument("--grid-size", type=int, default=32)
    parser.add_argument("--max-memory-patches", type=int, default=4096)
    parser.add_argument("--output", default="", help="Output JSON path inside AEGIS_ROOT")
    parser.add_argument("--csv", default="", help="Output CSV path inside AEGIS_ROOT")
    args = parser.parse_args()

    aegis_root = Path(__file__).resolve().parent.parent
    ds_dir = ensure_within_root(aegis_root / args.dataset, root=aegis_root)
    if not ds_dir.is_dir():
        print(f"Dataset directory not found: {ds_dir}", file=sys.stderr)
        return 1

    cand_cfgs = [
        CandidateConfig(
            extractor=name,
            image_size=args.image_size,
            grid_size=args.grid_size,
            max_memory_patches=args.max_memory_patches,
        )
        for name in args.candidates
    ]

    rec = select_best_extractor(
        ds_dir,
        candidates=cand_cfgs,
        policy_name=args.policy,
        seed=args.seed,
        split="val",
    )

    payload = rec.to_dict()
    if args.output:
        out_json = ensure_within_root(aegis_root / args.output, root=aegis_root)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    if args.csv:
        out_csv = ensure_within_root(aegis_root / args.csv, root=aegis_root)
        out_csv.parent.mkdir(parents=True, exist_ok=True)
        fields = [
            "extractor",
            "status",
            "accepted",
            "auroc",
            "average_precision",
            "f1",
            "precision",
            "recall",
            "fpr",
            "pixel_auroc",
            "pixel_ap",
            "au_pro",
            "mean_latency_ms",
            "rejection_reasons",
        ]
        with out_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            for c in rec.candidates:
                m = c.get("metrics", {})
                writer.writerow(
                    {
                        "extractor": c["extractor"],
                        "status": c["status"],
                        "accepted": c["accepted"],
                        "auroc": m.get("auroc"),
                        "average_precision": m.get("average_precision"),
                        "f1": m.get("f1"),
                        "precision": m.get("precision"),
                        "recall": m.get("recall"),
                        "fpr": m.get("fpr"),
                        "pixel_auroc": m.get("pixel_auroc"),
                        "pixel_ap": m.get("pixel_ap"),
                        "au_pro": m.get("au_pro"),
                        "mean_latency_ms": c.get("mean_latency_ms"),
                        "rejection_reasons": "; ".join(c.get("rejection_reasons", [])),
                    }
                )

    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

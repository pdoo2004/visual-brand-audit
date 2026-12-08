"""Run BrandLens predictions and compare editable, independent CSV references.

Inference reads image_manifest.csv, never cv_labels.csv or subject_labels.csv.
Only the comparison step reads reference decisions and boxes.
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
import sys
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from PIL import Image, ImageOps

CRITERIA = {
    "brightness": "exposure_brightness",
    "contrast": "contrast",
    "palette": "color_palette_fit",
    "framing": "framing_subject_position",
    "sharpness": "sharpness_subject_emphasis",
}
BOX_COLUMNS = ["xmin", "ymin", "xmax", "ymax"]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save_json(path, value):
    Path(path).write_text(
        json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def find_repo(start):
    """Find a parent checkout. Pass REPO_ROOT explicitly for other locations."""
    start = Path(start).resolve()
    for candidate in [start, *start.parents]:
        if (candidate / "src/brandlens/config.py").is_file():
            return candidate
    return None


def _image_path(kit_dir, relative):
    root = Path(kit_dir).resolve()
    path = (root / str(relative)).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Image missing or outside this dataset: {relative}")
    return path


def load_labels(kit_dir, verify_images=True):
    """Validate one row per photo; reject malformed boxes and missing labels."""
    root = Path(kit_dir)
    manifest = pd.read_csv(root / "image_manifest.csv", keep_default_na=False)
    cv = pd.read_csv(root / "cv_labels.csv", keep_default_na=False)
    subject = pd.read_csv(root / "subject_labels.csv", keep_default_na=False)
    expected = set(manifest.image_id)
    for name, frame in [
        ("manifest", manifest),
        ("cv_labels", cv),
        ("subject_labels", subject),
    ]:
        if frame.image_id.duplicated().any() or set(frame.image_id) != expected:
            raise ValueError(
                f"{name}: IDs must match the manifest exactly, without duplicates."
            )
        if "image_file" not in frame:
            raise ValueError(f"{name}: missing image_file column.")
        actual = frame.set_index("image_id").image_file.to_dict()
        for row in manifest.itertuples():
            if actual[row.image_id] != row.image_file:
                raise ValueError(f"{name}: filename mismatch for {row.image_id}.")
    for criterion in CRITERIA:
        cv[criterion] = cv[criterion].astype(str).str.strip().str.lower()
        bad = ~cv[criterion].isin(["pass", "fail", "review"])
        if bad.any():
            raise ValueError(
                f"{criterion}: use pass, fail, or review; bad IDs {cv.loc[bad, 'image_id'].tolist()}"
            )
    subject["subject_status"] = (
        subject.subject_status.astype(str).str.strip().str.lower()
    )
    for col in BOX_COLUMNS:
        subject[col] = pd.to_numeric(
            subject[col].replace("", float("nan")), errors="raise"
        )
    for row in subject.to_dict("records"):
        status = row["subject_status"]
        coords = [row[c] for c in BOX_COLUMNS]
        if status not in {"present", "absent", "unsure"}:
            raise ValueError(
                f"{row['image_id']}: subject_status must be present, absent, or unsure."
            )
        if status == "present":
            if not all(math.isfinite(v) for v in coords):
                raise ValueError(
                    f"{row['image_id']}: present requires all four box coordinates."
                )
            x1, y1, x2, y2 = coords
            if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
                raise ValueError(
                    f"{row['image_id']}: box must satisfy 0 <= xmin < xmax <= 1 and 0 <= ymin < ymax <= 1."
                )
        elif any(pd.notna(v) for v in coords):
            raise ValueError(
                f"{row['image_id']}: clear box coordinates for absent/unsure references."
            )
    for row in manifest.itertuples():
        path = _image_path(root, row.image_file)
        if verify_images and sha256(path) != row.sha256:
            raise ValueError(
                f"Image bytes changed: {row.image_id}. Update the manifest deliberately before evaluating a changed photo."
            )
    return manifest, cv, subject


def flatten_observation(image_id, cv_results, scored, selection, detections, cutoff):
    """Convert actual PR-native output to the portable prediction CSV schema."""
    scores = {row["criterion_id"]: row for row in scored["criteria"]}
    cv_rows = []
    for short, criterion_id in CRITERIA.items():
        score = scores[criterion_id]
        available = score["availability"] == "ok" and score["score"] is not None
        measurements = cv_results[criterion_id].get("measurements", {})
        cv_rows.append(
            {
                "image_id": image_id,
                "criterion": short,
                "criterion_id": criterion_id,
                "score": score["score"],
                "prediction": ("pass" if score["score"] >= cutoff else "fail")
                if available
                else "unavailable",
                "availability": score["availability"],
                "reasons": json.dumps(score.get("reasons", [])),
                "measurements": json.dumps(measurements),
            }
        )
    region = selection["subject_region"]
    candidates = detections["candidates"]
    subject_row = {
        "image_id": image_id,
        "selected_present": region is not None,
        "predicted_subject": region["label"] if region else "",
        "confidence": region["confidence"] if region else None,
        "xmin": region["left"] if region else None,
        "ymin": region["top"] if region else None,
        "xmax": region["right"] if region else None,
        "ymax": region["bottom"] if region else None,
        "candidate_count": len(candidates),
        "selection_reason": selection.get("reason") or "",
    }
    return cv_rows, subject_row


def run_predictions(
    kit_dir,
    repo_root,
    output_dir,
    *,
    rubric_path=None,
    device=-1,
    detector_confidence=0.5,
    subject_confidence=0.7,
    multi_policy="highest_confidence",
    score_cutoff=None,
):
    """Infer from pixels with the local repository; never uses reference boxes."""
    if repo_root is None:
        raise ValueError(
            "Set REPO_ROOT to your visual-brand-audit checkout, or extract this folder inside the repository."
        )
    repo_root = Path(repo_root).expanduser().resolve()
    kit_dir, output_dir = Path(kit_dir).resolve(), Path(output_dir).resolve()
    required = [
        "src/brandlens/config.py",
        "src/brandlens/cv/subject/rtdetr_detector.py",
        "src/brandlens/preprocessing/photo_standardization.py",
    ]
    for relative in required:
        if not (repo_root / relative).is_file():
            raise ValueError(
                f"Missing {relative}. Check REPO_ROOT points to your local checkout."
            )
    sys.path.insert(0, str(repo_root / "src"))
    from brandlens import config as config_module

    if not Path(config_module.__file__).resolve().is_relative_to(repo_root / "src"):
        raise RuntimeError(
            "Another brandlens checkout is already imported. Restart the notebook kernel and set REPO_ROOT again."
        )
    import torch
    from threadpoolctl import threadpool_limits

    # isort: split
    from brandlens.config import load_cv_config
    from brandlens.cv.cv_input import CVInput
    from brandlens.cv.subject.rtdetr_detector import RTDetrSubjectDetector
    from brandlens.cv.subject.selector import SingleSubjectSelector
    from brandlens.preprocessing.photo_standardization import (
        StandardizationSettings,
        standardize_image,
    )
    from brandlens.scoring import score_image

    torch.set_num_threads(4)
    manifest = pd.read_csv(kit_dir / "image_manifest.csv", keep_default_na=False)
    if manifest.image_id.duplicated().any():
        raise ValueError("Duplicate manifest IDs.")
    for row in manifest.itertuples():
        if sha256(_image_path(kit_dir, row.image_file)) != row.sha256:
            raise ValueError(f"Image hash mismatch: {row.image_id}")
    config_path = (
        Path(rubric_path)
        if rubric_path is not None
        else repo_root / "config/brand_standards.json"
    )
    rubric, criteria = load_cv_config(
        config_path, schema_path=repo_root / "config/brand_standards.schema.json"
    )
    cutoff = (
        score_cutoff if score_cutoff is not None else rubric.get("flag_threshold", 60)
    )
    if cutoff is None:
        cutoff = 60
    if not isinstance(cutoff, (int, float)) or not 0 <= cutoff <= 100:
        raise ValueError("Score cutoff must be 0..100.")
    output_dir.mkdir(parents=True, exist_ok=True)
    detector = RTDetrSubjectDetector(
        {
            "device": device,
            "confidence_threshold": detector_confidence,
        }
    )
    selector = SingleSubjectSelector(
        {"min_confidence": subject_confidence, "multi_policy": multi_policy}
    )
    cv_rows, subject_rows, raw = [], [], []
    started = time.perf_counter()
    with threadpool_limits(limits=1):
        for index, item in enumerate(manifest.itertuples(), start=1):
            with Image.open(_image_path(kit_dir, item.image_file)) as original:
                image = standardize_image(
                    original, StandardizationSettings(max_size=(2048, 2048))
                )
            try:
                detections = detector.detect(image)
                selection = selector.select(detections)
                cv_input = CVInput(
                    image,
                    subject_region=selection.subject_region,
                    subject_unavailable_reason=selection.reason,
                )
                cv_results = {
                    cid: criteria[cid].analyze(cv_input) for cid in CRITERIA.values()
                }
                scored = asdict(
                    score_image(rubric, cv_results=cv_results, cv_criteria=criteria)
                )
                values, subject_row = flatten_observation(
                    item.image_id,
                    cv_results,
                    scored,
                    asdict(selection),
                    asdict(detections),
                    cutoff,
                )
                cv_rows.extend(values)
                subject_rows.append(subject_row)
                raw.append(
                    {
                        "image_id": item.image_id,
                        "cv_results": cv_results,
                        "scoring": scored,
                        "selection": asdict(selection),
                        "detections": asdict(detections),
                    }
                )
                print(
                    f"{index:02d}/{len(manifest)} {item.image_id}: {subject_row['predicted_subject'] or 'no selected region'}",
                    flush=True,
                )
            except Exception as exc:
                raise RuntimeError(
                    f"Inference failed for {item.image_id}: {exc}. This is an execution error, not a negative detection."
                ) from exc
            finally:
                image.close()
    predictions_cv, predictions_subject = (
        pd.DataFrame(cv_rows),
        pd.DataFrame(subject_rows),
    )
    predictions_cv.to_csv(output_dir / "cv_predictions.csv", index=False)
    predictions_subject.to_csv(output_dir / "subject_predictions.csv", index=False)
    save_json(output_dir / "raw_predictions.json", raw)
    save_json(output_dir / "rubric_used.json", rubric)
    versions = {}
    for package in [
        "torch",
        "torchvision",
        "transformers",
        "Pillow",
        "numpy",
        "scikit-learn",
        "pandas",
    ]:
        versions[package] = importlib.metadata.version(package)
    metadata = {
        "run_type": "fresh_inference",
        "created_utc": datetime.now(UTC).isoformat(),
        "model_id": "PekingU/rtdetr_r18vd",
        "detector_confidence": detector_confidence,
        "selector_settings": selector.settings,
        "score_cutoff": cutoff,
        "standardization_max_size": [2048, 2048],
        "manifest_sha256": sha256(kit_dir / "image_manifest.csv"),
        "rubric_file_sha256": sha256(config_path),
        "n_images": len(manifest),
        "seconds": time.perf_counter() - started,
        "versions": versions,
    }
    save_json(output_dir / "run_metadata.json", metadata)
    return predictions_cv, predictions_subject, metadata


def load_predictions(folder):
    folder = Path(folder)
    return (
        pd.read_csv(folder / "cv_predictions.csv", keep_default_na=False),
        pd.read_csv(folder / "subject_predictions.csv", keep_default_na=False),
        json.loads((folder / "run_metadata.json").read_text(encoding="utf-8")),
    )


def _divide(top, bottom):
    return top / bottom if bottom else float("nan")


def box_iou(a, b):
    if b is None:
        return 0.0
    x1, y1, x2, y2 = a
    u1, v1, u2, v2 = b
    intersection = max(0.0, min(x2, u2) - max(x1, u1)) * max(
        0.0, min(y2, v2) - max(y1, v1)
    )
    union = (x2 - x1) * (y2 - y1) + (u2 - u1) * (v2 - v1) - intersection
    return intersection / union if union > 0 else 0.0


def _as_bool(value):
    if str(value).lower() in {"true", "1"}:
        return True
    if str(value).lower() in {"false", "0"}:
        return False
    raise ValueError(f"Invalid prediction boolean: {value!r}")


def compare_predictions(
    cv_labels, subject_labels, predictions_cv, predictions_subject, iou_threshold=0.5
):
    """Recompare current CSV labels; cached prediction files never cache labels."""
    if not 0 <= iou_threshold <= 1:
        raise ValueError("IoU threshold must be 0..1.")
    expected_ids = set(cv_labels.image_id)
    expected_pairs = {(pid, cid) for pid in expected_ids for cid in CRITERIA}
    pairs = list(zip(predictions_cv.image_id, predictions_cv.criterion))
    if len(pairs) != len(set(pairs)) or set(pairs) != expected_pairs:
        raise ValueError(
            "CV predictions must contain exactly one row per photo and criterion; no partial runs."
        )
    if (
        predictions_subject.image_id.duplicated().any()
        or set(predictions_subject.image_id) != expected_ids
    ):
        raise ValueError(
            "Subject predictions must match all reference image IDs exactly."
        )
    if not predictions_cv.prediction.isin(["pass", "fail", "unavailable"]).all():
        raise ValueError("Unknown prediction labels.")
    reference_long = cv_labels.melt(
        id_vars=["image_id"],
        value_vars=list(CRITERIA),
        var_name="criterion",
        value_name="reference_label",
    )
    cv_comparison = reference_long.merge(
        predictions_cv, on=["image_id", "criterion"], validate="one_to_one"
    )
    cv_comparison["decisive_reference"] = cv_comparison.reference_label != "review"
    cv_comparison["prediction_available"] = (
        cv_comparison.prediction != "unavailable"
    ) & (cv_comparison.availability == "ok")
    cv_comparison["included_in_accuracy"] = (
        cv_comparison.decisive_reference & cv_comparison.prediction_available
    )
    cv_comparison["correct"] = cv_comparison.reference_label == cv_comparison.prediction
    cv_summary = []
    for criterion in CRITERIA:
        part = cv_comparison[cv_comparison.criterion == criterion]
        eligible = part[part.included_in_accuracy]
        tp = int(
            (
                (eligible.reference_label == "fail") & (eligible.prediction == "fail")
            ).sum()
        )
        fp = int(
            (
                (eligible.reference_label == "pass") & (eligible.prediction == "fail")
            ).sum()
        )
        fn = int(
            (
                (eligible.reference_label == "fail") & (eligible.prediction == "pass")
            ).sum()
        )
        tn = int(
            (
                (eligible.reference_label == "pass") & (eligible.prediction == "pass")
            ).sum()
        )
        cv_summary.append(
            {
                "criterion": criterion,
                "n_images": len(part),
                "n_compared": len(eligible),
                "n_correct": tp + tn,
                "agreement": _divide(tp + tn, len(eligible)),
                "fail_precision": _divide(tp, tp + fp),
                "fail_recall": _divide(tp, tp + fn),
                "fail_f1": _divide(2 * tp, 2 * tp + fp + fn),
                "reference_review_excluded": int((~part.decisive_reference).sum()),
                "unavailable_all_images": int((~part.prediction_available).sum()),
                "unavailable_decisive_references": int(
                    (part.decisive_reference & ~part.prediction_available).sum()
                ),
                "agreement_with_unavailable_counted_incorrect": _divide(
                    tp + tn, int(part.decisive_reference.sum())
                ),
                "tp_fail": tp,
                "fp_fail": fp,
                "fn_fail": fn,
                "tn_pass": tn,
            }
        )
    subject = subject_labels.merge(
        predictions_subject,
        on="image_id",
        suffixes=("_ref", "_pred"),
        validate="one_to_one",
    )
    subject["selected_present"] = subject.selected_present.map(_as_bool)
    ious, included = [], []
    for row in subject.to_dict("records"):
        pred_box = None
        if row["selected_present"]:
            pred_box = [float(row[f"{c}_pred"]) for c in BOX_COLUMNS]
            if not all(math.isfinite(v) for v in pred_box):
                raise ValueError(f"Invalid selected box for {row['image_id']}")
            x1, y1, x2, y2 = pred_box
            if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
                raise ValueError(f"Invalid selected box for {row['image_id']}")
        present = row["subject_status"] == "present"
        included.append(present)
        ious.append(
            box_iou([float(row[f"{c}_ref"]) for c in BOX_COLUMNS], pred_box)
            if present
            else float("nan")
        )
    subject["included_in_localization"] = included
    subject["iou"] = ious
    subject["hit_iou_threshold"] = (
        subject.included_in_localization
        & subject.selected_present
        & (subject.iou >= iou_threshold)
    )
    present = subject[subject.included_in_localization]
    absent = subject[subject.subject_status == "absent"]
    subject_summary = pd.DataFrame(
        [
            {
                "n_images": len(subject),
                "n_reference_boxes": len(present),
                "iou_threshold": iou_threshold,
                "n_localization_hits": int(present.hit_iou_threshold.sum()),
                "localization_agreement": _divide(
                    int(present.hit_iou_threshold.sum()), len(present)
                ),
                "mean_iou_missing_predictions_as_zero": present.iou.mean(),
                "n_selected_regions": int(subject.selected_present.sum()),
                "selection_coverage": _divide(
                    int(subject.selected_present.sum()), len(subject)
                ),
                "n_unsure_references_excluded": int(
                    (subject.subject_status == "unsure").sum()
                ),
                "n_verified_absent_references": len(absent),
                "false_selections_on_absent_references": int(
                    absent.selected_present.sum()
                ),
            }
        ]
    )
    return pd.DataFrame(cv_summary), subject_summary, cv_comparison, subject


def export_comparisons(output_dir, kit_dir, tables):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    names = ["cv_summary", "subject_summary", "cv_comparison", "subject_comparison"]
    for name, frame in zip(names, tables):
        frame.to_csv(output_dir / f"{name}.csv", index=False)
    save_json(
        output_dir / "labels_used.json",
        {
            "created_utc": datetime.now(UTC).isoformat(),
            "cv_labels_sha256": sha256(Path(kit_dir) / "cv_labels.csv"),
            "subject_labels_sha256": sha256(Path(kit_dir) / "subject_labels.csv"),
            "note": "References are loaded at comparison time. Review labels are excluded; unavailable predictions are reported separately.",
        },
    )
    for filename in ["cv_labels.csv", "subject_labels.csv"]:
        # Preserve the exact reference CSV used, without changing the source label file.
        (output_dir / filename.replace(".csv", "_used.csv")).write_bytes(
            (Path(kit_dir) / filename).read_bytes()
        )


def show_photo_grid(kit_dir, manifest, columns=5):
    import matplotlib.pyplot as plt

    rows = math.ceil(len(manifest) / columns)
    fig, axes = plt.subplots(
        rows, columns, figsize=(3 * columns, 2.7 * rows), squeeze=False
    )
    for axis in axes.flat:
        axis.axis("off")
    for axis, item in zip(axes.flat, manifest.itertuples()):
        with Image.open(_image_path(kit_dir, item.image_file)) as original:
            image = ImageOps.exif_transpose(original).convert("RGB")
            image.thumbnail((500, 420))
            axis.imshow(image)
        axis.set_title(item.image_id)
    fig.tight_layout()
    return fig


def show_subject_overlay(kit_dir, manifest, subject_comparison, image_id):
    """Green reference vs. red selected box, on the EXIF-oriented original."""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    item = manifest.loc[manifest.image_id == image_id].iloc[0]
    row = subject_comparison.loc[subject_comparison.image_id == image_id].iloc[0]
    with Image.open(_image_path(kit_dir, item.image_file)) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
    fig, ax = plt.subplots(figsize=(7, 7))
    ax.imshow(image)
    width, height = image.size
    for suffix, enabled, color, label in [
        ("ref", row.subject_status == "present", "limegreen", "Reference"),
        ("pred", bool(row.selected_present), "red", "Prediction"),
    ]:
        if enabled:
            x1, y1, x2, y2 = [float(row[f"{c}_{suffix}"]) for c in BOX_COLUMNS]
            ax.add_patch(
                Rectangle(
                    (x1 * width, y1 * height),
                    (x2 - x1) * width,
                    (y2 - y1) * height,
                    fill=False,
                    edgecolor=color,
                    linewidth=2.5,
                    label=label,
                    linestyle="--" if suffix == "ref" else "-",
                )
            )
    if row.subject_status == "present" or bool(row.selected_present):
        ax.legend(loc="upper left")
    iou_text = (
        f"{row.iou:.3f}"
        if pd.notna(row.iou)
        else "not evaluated (reference unsure/absent)"
    )
    ax.set_title(
        f"{image_id} | selected: {row.predicted_subject or 'none'} | IoU: {iou_text}"
    )
    ax.axis("off")
    fig.tight_layout()
    return fig

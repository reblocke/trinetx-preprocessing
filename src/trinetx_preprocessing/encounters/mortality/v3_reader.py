"""Receipt-pinned mortality v3 consumption and complete accepted-parent joins."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from ..builder import VARIANTS
from .reader import MortalitySummary, _join_mortality
from .trust import json_object, pinned_file, private_path
from .v3_artifacts import (
    PREFIX,
    arrows,
    artifact_groups,
    check_manifest,
    contract,
    file_record,
)
from .v3_validate import CHECKS, ORIGINAL_CHECKS, VALIDATION_REVISION


class MortalityV3Summary(MortalitySummary):
    """Read encounter partitions or the first accepted index of each patient."""

    @staticmethod
    def _schema(kind):
        return arrows()

    @staticmethod
    def _groups(partitions):
        for variant, bucket, name in artifact_groups(partitions):
            yield "encounter", variant, bucket, name

    @staticmethod
    def _file_record(path, kind):
        return file_record(path)

    def iter_patient_batches(self, columns=None, batch_size=8192):
        columns = self._columns("encounter", columns)
        first = PREFIX + "is_first_index"
        projected = columns if first in columns else [*columns, first]
        for batch in self.iter_batches(columns=projected, batch_size=batch_size):
            primary = batch.filter(batch.column(first)).select(columns)
            if primary.num_rows:
                yield primary


def open_mortality_v3(
    bundle: Path,
    *,
    variant: str,
    receipt_path: Path,
    expected_receipt_sha256: str,
    validation_report_path: Path,
) -> MortalityV3Summary:
    """Authenticate the receipt, validation, inventory and all data before reading."""
    if variant not in VARIANTS:
        raise ValueError("Unknown mortality parent variant")
    bundle = private_path(bundle)
    receipt_path = pinned_file(receipt_path, expected_receipt_sha256)
    receipt = json_object(receipt_path)
    expected = {**contract(), "scope": "engineering_only"}
    if (
        any(receipt.get(k) != v for k, v in expected.items())
        or receipt.get("status") != "validated"
    ):
        raise ValueError("Receipt does not validate the mortality v3 contract")
    validation_report_path = pinned_file(
        validation_report_path, receipt.get("validation_report_sha256")
    )
    manifest_path = pinned_file(
        bundle / "manifest.json", receipt.get("bundle_manifest_sha256")
    )
    report = json_object(validation_report_path)
    manifest = check_manifest(bundle)
    counts = dict.fromkeys(VARIANTS, 0)
    for name_variant, _, name in artifact_groups(manifest["partitions"]):
        counts[name_variant] += manifest["outputs"][name]["rows"]
    coherent = {
        **expected,
        "counts": counts,
        "bindings": manifest["bindings"],
        "audit_manifest_sha256": receipt["audit_manifest_sha256"],
        "bundle_manifest_sha256": receipt["bundle_manifest_sha256"],
    }
    checks = ORIGINAL_CHECKS
    if "validation_revision" in receipt or "validation_revision" in report:
        coherent["validation_revision"] = VALIDATION_REVISION
        checks = CHECKS
    if (
        any(report.get(k) != v or receipt.get(k) != v for k, v in coherent.items())
        or report.get("pass") is not True
        or report.get("checks") != list(checks)
        or report.get("validator") != manifest["implementation"]
        or receipt.get("validated_implementation_sha256")
        != manifest["implementation"]["package_code_sha256"]
    ):
        raise ValueError("Mortality v3 validation evidence differs from the bundle")
    reader = MortalityV3Summary(
        bundle,
        variant,
        manifest,
        {
            receipt_path: expected_receipt_sha256,
            validation_report_path: receipt["validation_report_sha256"],
            manifest_path: receipt["bundle_manifest_sha256"],
        },
    )
    reader._verify()
    return reader


def join_mortality_v3(
    parent: pd.DataFrame,
    summary: MortalityV3Summary,
    *,
    parent_variant: str,
    parent_manifest_sha256: str,
    columns: list[str],
) -> pd.DataFrame:
    """Join v3 to one complete accepted variant with original row order and index."""
    if not isinstance(summary, MortalityV3Summary):
        raise ValueError("The mortality v3 join requires a validated v3 reader")
    return _join_mortality(
        parent,
        summary,
        parent_variant=parent_variant,
        parent_manifest_sha256=parent_manifest_sha256,
        columns=columns,
        index_date_field=PREFIX + "index_date",
    )

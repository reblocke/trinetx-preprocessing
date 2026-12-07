"""Bounded, receipt-pinned consumption of engineering-validated mortality artifacts."""

from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from ..builder import VARIANTS
from ..compatibility import file_identity
from .artifacts import (
    KEYS,
    arrows,
    artifact_groups,
    check_manifest,
    contract,
    file_record,
)
from .trust import json_object, pinned_file, private_path, regular


class MortalitySummary:
    _schema = staticmethod(arrows)
    _groups = staticmethod(artifact_groups)
    _file_record = staticmethod(file_record)

    def __init__(self, bundle, variant, manifest, evidence):
        self.bundle = bundle
        self.variant = variant
        self._manifest = manifest
        self._evidence = evidence
        self._closed = False

    @property
    def parent_manifest_sha256(self):
        return self._manifest["bindings"]["parent_manifest_sha256"]

    def _verify(self):
        if self._closed:
            raise ValueError("Mortality reader is closed")
        for path, digest in self._evidence.items():
            pinned_file(path, digest)

    def __enter__(self):
        self._verify()
        return self

    def __exit__(self, exc_type, exc, traceback):
        try:
            if exc_type is None:
                self._verify()
        finally:
            self._closed = True

    def _columns(self, kind, columns):
        names = self._schema(kind).names
        if columns is None:
            return names
        if not isinstance(columns, list) or not all(
            isinstance(s, str) for s in columns
        ):
            raise ValueError("Specify a list of mortality columns")
        required = set(KEYS) if kind == "encounter" else {"patient_id"}
        if (
            len(set(columns)) != len(columns)
            or set(columns) - set(names)
            or not required <= set(columns)
        ):
            raise ValueError(
                "Invalid projection or missing original mortality linkage fields"
            )
        return columns

    def _batches(self, kind, columns, batch_size):
        self._verify()
        if type(batch_size) is not int or batch_size < 1:
            raise ValueError("batch_size must be positive")
        columns = self._columns(kind, columns)
        for table, variant, _, name in self._groups(self._manifest["partitions"]):
            if table != kind or (variant is not None and variant != self.variant):
                continue
            self._verify()
            expected = self._manifest["outputs"][name]
            path = pinned_file(self.bundle / name, expected["sha256"])
            identity = file_identity(path)
            with path.open("rb") as stream:
                status = os.fstat(stream.fileno())
                if (
                    status.st_dev,
                    status.st_ino,
                    status.st_size,
                    status.st_mtime_ns,
                ) != identity:
                    raise ValueError("Mortality artifact changed while opening")
                parquet = pq.ParquetFile(stream)
                if not parquet.schema_arrow.equals(
                    self._schema(kind), check_metadata=False
                ):
                    raise ValueError("Mortality schema changed during reading")
                for batch in parquet.iter_batches(
                    batch_size=batch_size, columns=columns
                ):
                    if self._closed or file_identity(regular(path)) != identity:
                        raise ValueError(
                            "Mortality artifact or reader changed during reading"
                        )
                    yield batch
            if self._file_record(path, kind) != expected:
                raise ValueError("Mortality artifact changed during reading")
            self._verify()

    def iter_batches(self, columns=None, batch_size=8192):
        """Read this variant's encounter rows, retaining nullable Arrow types."""
        return self._batches("encounter", columns, batch_size)

    def iter_patient_batches(self, columns=None, batch_size=8192):
        """Read the shared patient table across both encounter variants."""
        return self._batches("patient", columns, batch_size)

    def read_dataframe(self, *, columns=None):
        columns = self._columns("encounter", columns)
        schema = pa.schema([self._schema("encounter").field(name) for name in columns])
        table = pa.Table.from_batches(self.iter_batches(columns=columns), schema=schema)
        return table.to_pandas(types_mapper=pd.ArrowDtype)


def open_mortality_v2(
    bundle: Path,
    *,
    variant: str,
    receipt_path: Path,
    expected_receipt_sha256: str,
    validation_report_path: Path,
) -> MortalitySummary:
    """Verify pinned evidence and all artifact bytes before exposing any rows."""
    if variant not in VARIANTS:
        raise ValueError("Unknown mortality parent variant")
    bundle = private_path(bundle)
    receipt_path = pinned_file(receipt_path, expected_receipt_sha256)
    receipt = json_object(receipt_path)
    if (
        any(receipt.get(k) != v for k, v in contract().items())
        or receipt.get("status") != "validated"
        or receipt.get("scope") != "engineering_only"
    ):
        raise ValueError("Receipt does not validate the supported mortality contract")
    validation_report_path = pinned_file(
        validation_report_path, receipt.get("validation_report_sha256")
    )
    manifest_path = pinned_file(
        bundle / "manifest.json", receipt.get("bundle_manifest_sha256")
    )
    report = json_object(validation_report_path)
    manifest = check_manifest(bundle)
    counts = {"patients": 0, **dict.fromkeys(VARIANTS, 0)}
    for _, variant_name, _, name in artifact_groups(manifest["partitions"]):
        counts[variant_name or "patients"] += manifest["outputs"][name]["rows"]
    if (
        report.get("pass") is not True
        or report.get("scope") != "engineering_only"
        or any(report.get(k) != v for k, v in contract().items())
        or report.get("bundle_manifest_sha256") != receipt["bundle_manifest_sha256"]
        or receipt.get("bindings") != manifest.get("bindings")
        or report.get("bindings") != receipt["bindings"]
        or report.get("validator") != manifest["implementation"]
        or receipt.get("validated_implementation_sha256")
        != manifest["implementation"]["package_code_sha256"]
        or report.get("counts") != counts
        or receipt.get("counts") != counts
    ):
        raise ValueError(
            "Mortality validation evidence differs from the trusted receipt or bundle"
        )
    reader = MortalitySummary(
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


def join_mortality_v2(
    parent: pd.DataFrame,
    summary: MortalitySummary,
    *,
    parent_variant: str,
    parent_manifest_sha256: str,
    columns: list[str],
) -> pd.DataFrame:
    """Attach outcomes to the exact complete, explicitly named accepted parent."""
    return _join_mortality(
        parent,
        summary,
        parent_variant=parent_variant,
        parent_manifest_sha256=parent_manifest_sha256,
        columns=columns,
    )


def _join_mortality(
    parent,
    summary,
    *,
    parent_variant,
    parent_manifest_sha256,
    columns,
    index_date_field=None,
):
    if (
        parent_variant != summary.variant
        or parent_manifest_sha256 != summary.parent_manifest_sha256
    ):
        raise ValueError(
            "Mortality join requires the exact accepted parent and variant"
        )
    parent_keys = ["patient_id", "encounter_id", "pat_enc_hash"]
    if (
        any(key not in parent.columns for key in parent_keys)
        or parent.columns.has_duplicates
    ):
        raise ValueError("Missing or ambiguous parent linkage columns")
    if parent[parent_keys].isna().any().any() or parent.duplicated(parent_keys).any():
        raise ValueError("Missing or duplicate original parent keys")
    if (
        not isinstance(columns, list)
        or not all(isinstance(k, str) for k in columns)
        or len(set(columns)) != len(columns)
    ):
        raise ValueError("Specify a distinct list of mortality columns")
    requested = [key for key in columns if key not in KEYS]
    if set(requested) & set(parent.columns):
        raise ValueError("Mortality columns overlap existing parent fields")
    date_check = index_date_field is not None and "encounter_anchor_date" in parent
    projected = [*KEYS, *requested]
    if date_check and index_date_field not in projected:
        projected.append(index_date_field)
    outcomes = summary.read_dataframe(columns=projected)
    if not outcomes.variant.eq(parent_variant).all():
        raise ValueError("Mortality file contains an unexpected variant")
    outcomes = outcomes.drop(columns="variant").rename(
        columns={"index_event_id": "pat_enc_hash"}
    )
    if (
        outcomes[parent_keys].isna().any().any()
        or outcomes.duplicated(parent_keys).any()
    ):
        raise ValueError("Missing or duplicate mortality join keys")
    parent_dates = ["encounter_anchor_date"] if date_check else []
    outcome_dates = [index_date_field] if date_check else []
    coverage = parent[[*parent_keys, *parent_dates]].merge(
        outcomes[[*parent_keys, *outcome_dates]],
        on=parent_keys,
        how="outer",
        validate="one_to_one",
        indicator=True,
    )
    if len(coverage) != len(parent) or not coverage["_merge"].eq("both").all():
        raise ValueError("Parent and mortality original key sets differ")
    if date_check:
        left = pd.to_datetime(coverage["encounter_anchor_date"], format="ISO8601")
        right = pd.to_datetime(coverage[index_date_field], format="ISO8601")
        equal_dates = left.eq(right) | (left.isna() & right.isna())
        if not equal_dates.fillna(False).all():
            raise ValueError("Mortality join differs from accepted index dates")
    result = parent.merge(
        outcomes[[*parent_keys, *requested]],
        on=parent_keys,
        how="left",
        sort=False,
        validate="one_to_one",
    )
    result.index = parent.index
    return result

"""Authenticated inputs and immutable, private destinations for mortality v2."""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import sys
from contextlib import contextmanager
from datetime import date
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory, mkdtemp

import yaml

from ...combined_preprocessing.builder import (
    _open_lock_file,
    require_safe_output_location,
)
from ...combined_preprocessing.cohort_source import open_cohort_source
from ...combined_preprocessing.database import COMBINED_MANIFEST_FILENAME
from ...filesystem import fsync_directory_strict, fsync_file_strict, write_text_atomic
from ..acceptance import (
    _sha256,
    required_output_name,
    verify_accepted_bundle,
    verify_feature_schema,
    verify_output,
)
from ..builder import VARIANTS, literal, sha256
from ..compatibility import file_identity, no_symlinks
from ..return_acceptance import canonical_digest
from .outcomes import POLICIES


def regular(path: Path) -> Path:
    path = no_symlinks(path).resolve()
    if not path.is_file():
        raise ValueError(f"Expected a regular file: {path.name}")
    return path


def pinned_file(path: Path, expected: str) -> Path:
    path = regular(path)
    before = file_identity(path)
    if sha256(path) != _sha256(expected, path.name) or file_identity(path) != before:
        raise ValueError(f"Input differs from the pinned identity: {path.name}")
    return path


def json_object(path: Path) -> dict:
    value = json.loads(regular(path).read_bytes())
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path.name}")
    return value


def write_json(path: Path, value: dict) -> None:
    if path.exists():
        raise FileExistsError(path)
    write_text_atomic(
        path, json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


def code_identity() -> dict:
    package = Path(__file__).resolve().parents[2]
    # Installed package and source checkout contain the same Python modules.
    # Catalog rows have their own source-bound fingerprint.
    paths = sorted(package.rglob("*.py")) + sorted(
        (package / "encounters").rglob("*.json")
    )
    modules = {p.relative_to(package).as_posix(): sha256(p) for p in paths}
    return {
        "package_code_sha256": canonical_digest(modules),
        "mortality_modules": {
            n: v for n, v in modules.items() if n.startswith("encounters/mortality/")
        },
        "runtime": {
            name: version(name)
            for name in ("trinetx_preprocessing", "duckdb", "pandas", "pyarrow")
        },
        "python": sys.version.split()[0],
    }


def read_config(path: Path) -> tuple[dict, dict[Path, str], list[Path]]:
    config_path = regular(path)
    config_digest = sha256(config_path)
    config = yaml.safe_load(config_path.read_bytes())
    if not isinstance(config, dict):
        raise ValueError("Mortality configuration must be a YAML mapping")
    for key in (
        "database",
        "parent_bundle",
        "parent_receipt",
        "parent_validation_report",
        "coverage_receipt",
        "compatibility_database",
        "raw_input_root",
    ):
        if (
            key in {"coverage_receipt", "compatibility_database", "raw_input_root"}
            and key not in config
        ):
            continue
        if not isinstance(config.get(key), str) or not Path(config[key]).is_absolute():
            raise ValueError(f"{key} requires an absolute path")
        config[key] = no_symlinks(Path(config[key])).resolve()
    for key in (
        "source_database_sha256",
        "source_manifest_sha256",
        "catalog_sha256",
        "parent_receipt_sha256",
    ):
        _sha256(config.get(key), key)
    config.setdefault("partitions", 8)
    config.setdefault("memory_limit_mib", 2048)
    for key, low, high in (
        ("partitions", 1, 1024),
        ("memory_limit_mib", 64, 1_048_576),
    ):
        if type(config[key]) is not int or not low <= config[key] <= high:
            raise ValueError(f"Invalid {key}")
    config.setdefault("coverage_policy", "complete_linkage")
    if config.setdefault("evidence_policy", POLICIES[0]) not in POLICIES:
        raise ValueError("Unsupported mortality alive evidence policy")
    database = config["database"]
    pinned = {
        config_path: config_digest,
        database: config["source_database_sha256"],
        database.parent / COMBINED_MANIFEST_FILENAME: config["source_manifest_sha256"],
        config["parent_receipt"]: config["parent_receipt_sha256"],
    }
    if ("coverage_receipt" in config) != ("coverage_receipt_sha256" in config):
        raise ValueError("Coverage metadata requires a receipt and its trusted SHA-256")
    if "coverage_receipt" in config:
        pinned[config["coverage_receipt"]] = _sha256(
            config["coverage_receipt_sha256"], "coverage receipt"
        )
    protected = [
        database.parent,
        config["parent_bundle"],
        config["parent_validation_report"],
        *pinned,
    ]
    protected.extend(
        config[k] for k in ("compatibility_database", "raw_input_root") if k in config
    )
    config["_configuration_sha256"] = config_digest
    return config, pinned, protected


def coverage_metadata(config: dict) -> dict:
    if "coverage_receipt" not in config:
        return {"admin_cutoff": None, "provenance": "unavailable"}
    record = json_object(config["coverage_receipt"])
    if record.get("source_manifest_sha256") != config["source_manifest_sha256"]:
        raise ValueError("Coverage metadata names a different source snapshot")
    if (
        not isinstance(record.get("provenance"), str)
        or not record["provenance"].strip()
    ):
        raise ValueError("Coverage metadata needs documented provenance")
    day = record.get("admin_cutoff")
    if day is not None and (
        not isinstance(day, str) or date.fromisoformat(day).isoformat() != day
    ):
        raise ValueError("Coverage receipt requires an ISO calendar cutoff or null")
    for key in ("min_reported_month", "max_reported_month"):
        if key in record:
            token = record[key]
            if (
                not isinstance(token, str)
                or len(token) != 6
                or not token.isascii()
                or not token.isdigit()
            ):
                raise ValueError(f"Invalid coverage metadata {key}")
            date(int(token[:4]), int(token[4:]), 1)
    if record.get("min_reported_month", "000101") > record.get(
        "max_reported_month", "999912"
    ):
        raise ValueError("Reversed supported reported-month range")
    return record


def private_path(path: Path) -> Path:
    path = no_symlinks(path).resolve()
    require_safe_output_location(path, artifact_label="mortality v2 private artifact")
    return path


@contextmanager
def destination(output: Path, work: Path, protected: list[Path]):
    output, work = private_path(output), private_path(work)
    for left, right in [
        (output, work),
        *((p, q) for p in (output, work) for q in protected),
    ]:
        if left.is_relative_to(right) or right.is_relative_to(left):
            raise ValueError(
                "Mortality execution locations overlap immutable inputs or each other"
            )
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_path = output.with_name(f".{output.name}.mortality.lock")
    with _open_lock_file(lock_path) as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        if output.exists():
            raise FileExistsError("Mortality output destination already exists")
        stage = Path(mkdtemp(prefix=f".{output.name}.mortality-", dir=output.parent))
        try:
            with TemporaryDirectory(dir=work, prefix="mortality-v2-") as scratch:
                yield stage, Path(scratch)
            for child in stage.iterdir():
                if child.is_file():
                    child.chmod(0o600)
                    fsync_file_strict(child)
            fsync_directory_strict(stage)
            if output.exists():
                raise FileExistsError("Mortality output appeared during execution")
            os.rename(stage, output)
            fsync_directory_strict(output.parent)
        finally:
            if stage.exists():
                shutil.rmtree(stage)


@contextmanager
def inputs(config: dict, pinned: dict, scratch: Path):
    for path, digest in pinned.items():
        pinned_file(path, digest)
    coverage = coverage_metadata(config)
    parent_args = dict(
        receipt_path=config["parent_receipt"],
        expected_receipt_sha256=config["parent_receipt_sha256"],
        validation_report_path=config["parent_validation_report"],
        coverage_policy=config["coverage_policy"],
    )
    parent = config["parent_bundle"]
    parent_digest = sha256(regular(parent / "manifest.json"))
    with open_cohort_source(
        config["database"],
        expected_catalog_sha256=config["catalog_sha256"],
        memory_limit_mib=config["memory_limit_mib"],
        spill_root=scratch,
    ) as source:
        views = {}
        for variant in VARIANTS:
            manifest = verify_accepted_bundle(parent, variant=variant, **parent_args)
            if (
                manifest.get("source_manifest_sha256")
                != config["source_manifest_sha256"]
            ):
                raise ValueError(
                    "Accepted encounter parent and canonical source provenance differ"
                )
            path = verify_output(parent, manifest, required_output_name(variant))
            verify_feature_schema(parent, manifest, variant, path)
            view = "mortality_parent_" + variant.lower()
            source.connection.execute(
                f"CREATE TEMP VIEW {view} AS SELECT * "
                f"FROM read_parquet({literal(path)})"
            )
            views[variant] = view
        binding = {
            "source_database_sha256": config["source_database_sha256"],
            "source_manifest_sha256": config["source_manifest_sha256"],
            "source_catalog_sha256": config["catalog_sha256"],
            "source_schema_sha256": source.metadata.cohort_source_schema_sha256,
            "parent_manifest_sha256": parent_digest,
            "parent_receipt_sha256": config["parent_receipt_sha256"],
            "parent_validation_report_sha256": sha256(
                config["parent_validation_report"]
            ),
            "parent_coverage_policy": config["coverage_policy"],
            "coverage_receipt_sha256": config.get("coverage_receipt_sha256"),
            "coverage": coverage,
        }
        yield source.connection, views, binding
        pinned_file(parent / "manifest.json", parent_digest)
        for variant in VARIANTS:
            manifest = verify_accepted_bundle(parent, variant=variant, **parent_args)
            verify_output(parent, manifest, required_output_name(variant))
            verify_output(parent, manifest, "data_dictionary.json")
    for path, digest in pinned.items():
        pinned_file(path, digest)

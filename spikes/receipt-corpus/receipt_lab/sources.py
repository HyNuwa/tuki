"""Offline source-policy audit. No HTTP client, credentials or dataset loading."""

import ipaddress
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from receipt_lab.workspace import LabError, POLICY, checked_path, read_workspace


FIELDS = {"source_id", "authoritative_url", "revision", "retrieved_on", "retrieval_sha256",
          "license", "locale", "task_role", "field_coverage", "official_split_policy",
          "allowed_endpoints", "sample_limit", "byte_limit", "privacy_requirements", "status", "reason"}
ROLES = {"extraction_auxiliary", "ocr_header", "qa_auxiliary", "price_observation", "catalog", "private_diagnostic"}
COVERAGE = {"items", "groups", "render_reference", "ocr", "header", "qa", "price", "proof_metadata",
            "vocabulary", "catalog", "aliases", "diagnostic_pairs"}
REASONS = {"rights_revision_pending", "not_extraction_gold", "consent_projection_pending", "evidence_checked"}


def public_url(value):
    if not isinstance(value, str) or len(value) > 2048 or any(ord(c) <= 32 for c in value):
        return False
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        if (url.scheme != "https" or not host or url.username or url.password or url.query or url.fragment
                or url.port not in (None, 443) or "\\" in value):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return bool(re.fullmatch(r"[a-z0-9]+(?:[a-z0-9.-]*[a-z0-9])?", host)) and "." in host and not host.endswith(
                (".local", ".localhost", ".internal", ".test", ".invalid"))
    except ValueError:
        return False


def safe_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,63}", value) is not None


def valid_source(row):
    if not isinstance(row, dict) or set(row) != FIELDS or not safe_id(row["source_id"]):
        return False
    if row["status"] not in ("pending", "excluded", "eligible") or row["reason"] not in REASONS:
        return False
    if (row["task_role"] not in ROLES or not isinstance(row["field_coverage"], list)
            or any(not isinstance(c, str) or c not in COVERAGE for c in row["field_coverage"])):
        return False
    for key, maximum in (("sample_limit", POLICY["source_max_documents"]), ("byte_limit", POLICY["source_max_bytes"])):
        if type(row[key]) is not int or not 0 < row[key] <= maximum:
            return False
    if (not isinstance(row["locale"], str) or not re.fullmatch(r"[a-zA-Z0-9-]{2,35}", row["locale"])
            or row["official_split_policy"] not in {"preserve_official", "verify_official", "not_receipt_gold", "preserve_human_groups"}
            or row["privacy_requirements"] != ["private_artifacts", "reviewed_projection", "no_redistribution"]):
        return False
    if not isinstance(row["allowed_endpoints"], list) or any(not public_url(u) for u in row["allowed_endpoints"]):
        return False
    license_info = row["license"]
    if not isinstance(license_info, dict) or set(license_info) != {"declared", "evidence_url", "evidence_sha256"}:
        return False
    for value in (row["authoritative_url"], license_info["evidence_url"]):
        if value is not None and not public_url(value):
            return False
    for value in (row["retrieval_sha256"], license_info["evidence_sha256"]):
        if value is not None and (not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value)):
            return False
    for value in (row["revision"], row["retrieved_on"], license_info["declared"]):
        if value is not None and (not isinstance(value, str) or not value or len(value) > 200):
            return False
    if row["status"] == "eligible":
        return bool(row["authoritative_url"] and row["revision"] and row["retrieved_on"]
                    and row["retrieval_sha256"] and all(license_info.values()) and row["allowed_endpoints"]
                    and row["official_split_policy"] != "verify_official" and row["reason"] == "evidence_checked")
    return True


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def audit(workspace, registry, *, network=False):
    if network:
        raise LabError("network_stage_unavailable", 3)
    read_workspace(workspace)
    path = checked_path(Path(registry).absolute(), allow_git=True)
    if path.stat().st_size > 1024 * 1024:
        raise LabError("registry_budget_exceeded", 5)
    try:
        document = json.loads(path.read_bytes(), object_pairs_hook=unique_object)
        if (not isinstance(document, dict) or set(document) != {"schema_version", "sources"}
                or document["schema_version"] != "lab-sources.v1"
                or not isinstance(document["sources"], list) or not 1 <= len(document["sources"]) <= 100):
            raise ValueError("registry_shape")
        ids = [r["source_id"] for r in document["sources"]
               if isinstance(r, dict) and safe_id(r.get("source_id"))]
        if len(set(ids)) != len(ids):
            raise ValueError("registry_ids")
    except (ValueError, UnicodeError, RecursionError):
        raise LabError("invalid_registry", 4) from None
    rows = []
    for index, row in enumerate(document["sources"]):
        try:
            valid = valid_source(row)
        except (TypeError, ValueError):
            valid = False
        rows.append({"source_id": row["source_id"] if isinstance(row, dict) and safe_id(row.get("source_id")) else f"invalid-{index}",
                     "status": row["status"] if valid else "blocked",
                     "reason": row["reason"] if valid else "invalid_source",
                     "field_coverage": row["field_coverage"] if valid else []})
    return {"status": "audited", "network_used": False, "sources": rows}

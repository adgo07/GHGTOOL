"""Codec for the local SQLite project's existing payloads and pending markers."""

from __future__ import annotations

import json
from typing import Any

from packages.core.json_io import dumps_sorted as dump
from packages.core.workspace_contracts import (
    AccountingUnitType,
    AccountingUnitWorkspace,
    InputDraft,
    LEGACY_PROJECT_STANDARD,
    ProjectWorkspace,
    ProjectWorkspaceDataError,
)

from .canonical_input_codec import decode_canonical_input, encode_canonical_input
from .standard_registry import StandardRegistry, default_standard_registry


def load(value: str | bytes, field: str) -> Any:
    def object_without_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise ValueError(f"duplicate object key {key!r}")
            result[key] = item
        return result

    try:
        return json.loads(value, object_pairs_hook=object_without_duplicate_keys)
    except (json.JSONDecodeError, ValueError) as exc:
        raise ProjectWorkspaceDataError(f"invalid project JSON in {field}") from exc


def _validate_plain_json(value: object, field: str = "ingress_provenance") -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if isinstance(value, float):
        raise TypeError(f"{field} numeric lexical values must be strings, not floats")
    if isinstance(value, list):
        for item in value:
            _validate_plain_json(item, field)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(f"{field} object keys must be strings")
            _validate_plain_json(item, field)
        return
    raise TypeError(f"{field} must contain only JSON values; got {type(value).__name__}")


def _validated_ingress_provenance(
    value: dict[str, object] | None,
) -> dict[str, object] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise TypeError("ingress_provenance must be an object or None")
    _validate_plain_json(value)
    return value


def dump_ingress_provenance(value: dict[str, object] | None) -> str | None:
    validated = _validated_ingress_provenance(value)
    return dump(validated) if validated is not None else None


def load_ingress_provenance(value: str, field: str) -> dict[str, object]:
    payload = load(value, field)
    if not isinstance(payload, dict):
        raise ProjectWorkspaceDataError(f"invalid project JSON in {field}: expected an object")
    try:
        _validate_plain_json(payload, field)
    except TypeError as exc:
        raise ProjectWorkspaceDataError(f"invalid project JSON in {field}: {exc}") from exc
    return payload


def draft_payload(draft: InputDraft | None, implementation) -> dict[str, object] | None:
    if draft is None:
        return None
    if draft.version not in implementation.draft_versions:
        raise ValueError("项目的未完成输入版本不受支持。")
    _validate_plain_json(draft.payload, "portable_draft")
    return {"version": draft.version, "payload": draft.payload}


def draft_from_payload(payload: object, implementation) -> InputDraft | None:
    if payload is None:
        return None
    if not isinstance(payload, dict) or set(payload) != {"version", "payload"}:
        raise ValueError("项目的未完成输入格式无效。")
    draft = InputDraft(payload["version"], payload["payload"])
    draft_payload(draft, implementation)
    return draft


def workspace_payload(workspace: ProjectWorkspace, registry: StandardRegistry) -> dict[str, Any]:
    implementation = registry.require(*workspace.standard_identity)
    return {
        "project_id": workspace.project_id,
        "name": workspace.name,
        "active_unit_id": workspace.active_unit_id,
        "revision": workspace.revision,
        "standard_id": workspace.standard_id,
        "standard_version": workspace.standard_version,
        "units": [
            {
                "unit_id": unit.unit_id,
                "name": unit.name,
                "unit_type": unit.unit_type.value,
                "position": unit.position,
                "form_state": unit.form_state,
                "portable_draft": draft_payload(unit.portable_draft, implementation),
                "result_snapshot": unit.result_snapshot,
                "record_ids": list(unit.record_ids),
                "input_fingerprint": unit.input_fingerprint,
                "canonical_input": (
                    encode_canonical_input(unit.canonical_input, standard_registry=registry, expected_standard=implementation.identity)
                    if unit.canonical_input is not None
                    else None
                ),
                "ingress_provenance": _validated_ingress_provenance(unit.ingress_provenance),
            }
            for unit in workspace.units
        ],
    }


def pending_standard_identity(payload: Any) -> tuple[str, str]:
    if not isinstance(payload, dict) or not isinstance(payload.get("units"), list):
        raise ProjectWorkspaceDataError("invalid pending project workspace payload")
    if "standard_id" not in payload and "standard_version" not in payload:
        identities = set()
        for unit in payload["units"]:
            if not isinstance(unit, dict):
                raise ProjectWorkspaceDataError("invalid pending accounting unit payload")
            canonical_payload = unit.get("canonical_input")
            if canonical_payload is not None:
                if not isinstance(canonical_payload, str):
                    raise ProjectWorkspaceDataError("invalid pending canonical input payload")
                envelope = load(canonical_payload, "pending canonical input")
                if not isinstance(envelope, dict):
                    raise ProjectWorkspaceDataError("invalid pending canonical input envelope")
                if envelope.get("codec") == "ghgtool.carbon_material_input":
                    identity = LEGACY_PROJECT_STANDARD
                elif envelope.get("codec") == "ghgtool.standard_input":
                    identity = envelope.get("standard_id"), envelope.get("standard_version")
                    if any(type(part) is not str or not part.strip() for part in identity):
                        raise ProjectWorkspaceDataError("invalid pending canonical input standard identity")
                else:
                    raise ProjectWorkspaceDataError("unknown pending canonical input envelope")
                identities.add(identity)
        if len(identities) > 1:
            raise ProjectWorkspaceDataError("pending units use different standard identities")
        return next(iter(identities), LEGACY_PROJECT_STANDARD)
    standard_id, version = payload.get("standard_id"), payload.get("standard_version")
    if any(type(part) is not str or not part.strip() for part in (standard_id, version)):
        raise ProjectWorkspaceDataError("invalid pending project standard identity")
    return standard_id, version


def workspace_from_payload(
    payload: dict[str, Any], registry: StandardRegistry, identity: tuple[str, str],
) -> ProjectWorkspace:
    implementation = registry.require(*identity)
    units: list[AccountingUnitWorkspace] = []
    for item in payload["units"]:
        if not isinstance(item, dict):
            raise ProjectWorkspaceDataError("invalid pending accounting unit payload")
        record_ids = item.get("record_ids", [])
        if not isinstance(record_ids, list) or any(type(value) is not str or not value for value in record_ids):
            raise ProjectWorkspaceDataError("invalid pending record identifiers")
        position = item.get("position")
        if any(type(item.get(key)) is not str for key in ("unit_id", "name")):
            raise ProjectWorkspaceDataError("invalid pending accounting unit metadata")
        if type(position) is not int or not 0 <= position < 2**63:
            raise ProjectWorkspaceDataError("invalid pending accounting unit position")
        canonical_payload = item.get("canonical_input")
        if canonical_payload is not None and not isinstance(canonical_payload, str):
            raise ProjectWorkspaceDataError("invalid pending canonical input payload")
        canonical_input = (
            decode_canonical_input(canonical_payload, standard_registry=registry, expected_standard=implementation.identity)
            if canonical_payload is not None
            else None
        )
        provenance = item.get("ingress_provenance")
        if provenance is not None:
            if not isinstance(provenance, dict):
                raise ProjectWorkspaceDataError("invalid pending ingress provenance payload")
            _validate_plain_json(provenance, "pending ingress_provenance")
        units.append(
            AccountingUnitWorkspace(
                unit_id=item["unit_id"],
                name=item["name"],
                unit_type=AccountingUnitType(str(item["unit_type"])),
                position=position,
                form_state=item["form_state"],
                portable_draft=draft_from_payload(item.get("portable_draft"), implementation),
                result_snapshot=item.get("result_snapshot"),
                record_ids=tuple(record_ids),
                input_fingerprint=(
                    str(item["input_fingerprint"])
                    if item.get("input_fingerprint") is not None
                    else None
                ),
                canonical_input=canonical_input,
                ingress_provenance=provenance,
            )
        )
    if any(type(payload.get(key)) is not str for key in ("project_id", "name", "active_unit_id")):
        raise ProjectWorkspaceDataError("invalid pending project metadata")
    return ProjectWorkspace(
        project_id=payload["project_id"],
        name=payload["name"],
        active_unit_id=payload["active_unit_id"],
        units=tuple(units),
        revision=payload.get("revision"),
        standard_id=implementation.standard_id,
        standard_version=implementation.version,
    )


class ProjectPayloadCodec:
    """Encode and decode local project payloads with the host's standard registry."""

    def __init__(self, standard_registry: StandardRegistry | None = None):
        self.standard_registry = standard_registry if standard_registry is not None else default_standard_registry()

    dump = staticmethod(dump)
    load = staticmethod(load)
    dump_ingress_provenance = staticmethod(dump_ingress_provenance)
    load_ingress_provenance = staticmethod(load_ingress_provenance)
    draft_payload = staticmethod(draft_payload)
    draft_from_payload = staticmethod(draft_from_payload)
    pending_standard_identity = staticmethod(pending_standard_identity)

    def encode_input(self, value: object, identity: tuple[str, str]) -> str:
        return encode_canonical_input(value, standard_registry=self.standard_registry, expected_standard=identity)

    def decode_input(self, value: str, identity: tuple[str, str]) -> object:
        return decode_canonical_input(value, standard_registry=self.standard_registry, expected_standard=identity)

    def workspace_payload(self, workspace: ProjectWorkspace) -> dict[str, Any]:
        return workspace_payload(workspace, self.standard_registry)

    def workspace_from_payload(self, payload: dict[str, Any], identity: tuple[str, str]) -> ProjectWorkspace:
        return workspace_from_payload(payload, self.standard_registry, identity)

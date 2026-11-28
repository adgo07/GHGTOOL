"""Versioned local project envelope; standard payloads use registered codecs."""
from __future__ import annotations
import json
from .canonical_input_errors import CanonicalInputCodecError
from .standard_registry import default_standard_registry

CANONICAL_INPUT_CODEC_VERSION = 2
_CODEC_ID = "ghgtool.standard_input"


def _object_without_duplicate_keys(pairs):
    result = {}
    for key,value in pairs:
        if key in result:
            raise CanonicalInputCodecError(f"duplicate JSON key: {key}")
        result[key]=value
    return result


def _reject_constant(value):
    raise CanonicalInputCodecError(f"invalid JSON constant: {value}")


def _loads(payload):
    if not isinstance(payload,str):
        raise CanonicalInputCodecError("canonical input payload must be text")
    try:
        return json.loads(payload,parse_constant=_reject_constant,object_pairs_hook=_object_without_duplicate_keys)
    except (json.JSONDecodeError,RecursionError) as exc:
        raise CanonicalInputCodecError(f"invalid canonical input JSON: {exc}") from exc


def registered_input_implementation(value, registry=None):
    registry=registry or default_standard_registry()
    matches=[item for item in registry.implementations if item.accepts_input is not None and item.input_codec_factory is not None and item.accepts_input(value)]
    if len(matches)!=1:
        raise CanonicalInputCodecError("输入类型未登记或标准身份不唯一。")
    return matches[0]


def _require_implementation(registry, standard_id, version):
    if not all(isinstance(part, str) and part.strip() for part in (standard_id, version)):
        raise CanonicalInputCodecError("项目标准及版本标识无效。")
    try:
        implementation = registry.require(standard_id, version)
    except ValueError as exc:
        raise CanonicalInputCodecError("保存项目的标准或版本尚未开放。") from exc
    if implementation.input_codec_factory is None or implementation.accepts_input is None:
        raise CanonicalInputCodecError("项目标准未登记输入编解码器。")
    return implementation


def encode_canonical_input(input_value, *, standard_registry=None, expected_standard=None):
    registry = standard_registry if standard_registry is not None else default_standard_registry()
    if expected_standard is None:
        implementation = registered_input_implementation(input_value, registry)
    else:
        implementation = _require_implementation(registry, *expected_standard)
        if not implementation.accepts_input(input_value):
            raise CanonicalInputCodecError("项目输入与登记标准身份不一致。")
    codec=implementation.input_codec_factory()
    document={"codec":_CODEC_ID,"version":2,"standard_id":implementation.standard_id,
              "standard_version":implementation.version,"input_version":codec.CANONICAL_INPUT_CODEC_VERSION,
              "payload":_loads(codec.encode_canonical_input(input_value))}
    return json.dumps(document,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)


def decode_canonical_input(payload, *, standard_registry=None, expected_standard=None):
    document=_loads(payload)
    registry=standard_registry or default_standard_registry()
    if not isinstance(document,dict):
        raise CanonicalInputCodecError("invalid canonical input envelope")
    # Exact historical codec identity only; no guessing from values or filenames.
    if document.get("codec")=="ghgtool.carbon_material_input":
        identity = ("gbt_32151_34_2024", "2024")
        if expected_standard is not None and expected_standard != identity:
            raise CanonicalInputCodecError("历史项目输入与登记标准身份不一致。")
        implementation = _require_implementation(registry, *identity)
        value = implementation.input_codec_factory().decode_canonical_input(payload)
        if not implementation.accepts_input(value):
            raise CanonicalInputCodecError("历史项目载荷与登记标准身份不一致。")
        return value
    expected={"codec","version","standard_id","standard_version","input_version","payload"}
    if set(document)!=expected or document["codec"]!=_CODEC_ID or type(document["version"]) is not int or document["version"]!=2:
        raise CanonicalInputCodecError("invalid or unsupported canonical input envelope")
    identity = (document["standard_id"], document["standard_version"])
    if expected_standard is not None and identity != expected_standard:
        raise CanonicalInputCodecError("项目输入与登记标准身份不一致。")
    implementation = _require_implementation(registry, *identity)
    codec = implementation.input_codec_factory()
    if type(document["input_version"]) is not int or document["input_version"] not in getattr(codec,"SUPPORTED_INPUT_CODEC_VERSIONS",(codec.CANONICAL_INPUT_CODEC_VERSION,)):
        raise CanonicalInputCodecError("unsupported standard input version")
    payload_version_field=getattr(codec,'PAYLOAD_VERSION_FIELD',None)
    if payload_version_field is not None:
        if not isinstance(document['payload'],dict) or type(document['payload'].get(payload_version_field)) is not int or document['payload'][payload_version_field]!=document['input_version']:
            raise CanonicalInputCodecError('封套input_version与行业payload版本不一致。')
    value=codec.decode_canonical_input(json.dumps(document["payload"],ensure_ascii=False,allow_nan=False))
    if not implementation.accepts_input(value):
        raise CanonicalInputCodecError("项目载荷与登记标准身份不一致。")
    return value


__all__=["CANONICAL_INPUT_CODEC_VERSION","CanonicalInputCodecError","encode_canonical_input","decode_canonical_input"]

"""Immutable records from the published v0.1.0 synthetic case."""

from __future__ import annotations

from typing import Any

from manufacturing_vision_studio.canonical import canonical_json_hash

# From docs/releases/v0.1.0/evidence-bundle.zip. Image metadata binds identity, source
# bytes, pixels, decoder, dimensions and role. The original analyses and decisions
# remain present when the application appends a review or another inspection.
_IMAGES = {
    "img-100dcf6b6c174824": (
        "inspection_image_metadata",
        "a30f1fd281332d49f1455a88fe986b404732ad567f17c8341c9a7f3a7333f2b2",
    ),
    "img-319b6ad84ffd4ea8": (
        "inspection_image_metadata",
        "bdb56891cd6cbedfdb056fb3aedc0d55423deacd3d7fc20c74933f5c396002b2",
    ),
    "img-e0c0a66f0c7d4393": (
        "reference_image_metadata",
        "9fe79819533af8b665149fb3b88a11b80902785afd3973c8287218b059e93ab6",
    ),
}
_RECORDS = {
    **{f"records/images/{identifier}.json": record for identifier, record in _IMAGES.items()},
    "records/analyses/analysis-6db5cbe853ca4f64.json": (
        "analysis_result",
        "f8cb0d406af7b05a954622afe1b3d6083855b0fe268fe64678addd81cd71ab13",
    ),
    "records/analyses/analysis-75b1a9e5d6664675.json": (
        "analysis_result",
        "54841744a0ded28566845344c9d9c9b43f5b1ece989e2b0ada0fb0bc8934b9db",
    ),
    "records/dispositions/disp-319e3fb2b5fb427a.json": (
        "human_disposition",
        "fa8010f973586f62da2815443b170c742f81c4443f66a2b47e946357bfa74450",
    ),
    "records/dispositions/disp-beea6de374ca4f9f.json": (
        "human_disposition",
        "d613023710e88a95dbf66f445e6a8053693e1a1be4d6c1ae1dbc844911818675",
    ),
}


def published_image_hashes(manifest: dict[str, Any]) -> frozenset[str]:
    """Select only frozen image records in a bundle retaining the published history."""
    inventory = {item["path"]: (item["role"], item["sha256"]) for item in manifest["artifacts"]}
    if manifest["schema_version"] != "1.0.0" or any(
        inventory.get(path) != record for path, record in _RECORDS.items()
    ):
        return frozenset()
    return frozenset(digest for _role, digest in _IMAGES.values())


def preserve_ingest_decoder(document: dict[str, Any]) -> dict[str, Any]:
    """Report the actual published ingest version even when reopening with another Pillow."""
    record = _IMAGES.get(document["image_id"])
    if record is None or document["decoder"]["decoder_version"] == "12.3.0":
        return document
    published = {**document, "decoder": {**document["decoder"], "decoder_version": "12.3.0"}}
    return published if canonical_json_hash(published) == record[1] else document

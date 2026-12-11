"""Registry sumber & mode: pemetaan statis, override pengguna, tanpa jaringan."""
from __future__ import annotations

import json

from universedownloader.registry import (
    list_categories, list_modes, list_sources, mode_options, registry_json,
)


def test_mode_options_known():
    assert mode_options("video")["use_extractor"] is True
    assert mode_options("langsung")["use_extractor"] is False
    assert mode_options("arsip")["use_extractor"] is True


def test_mode_options_default_and_unknown():
    assert mode_options(None)["use_extractor"] is None
    assert mode_options("tidak-ada")["use_extractor"] is None


def test_sources_by_category():
    dewasa = list_sources(category="dewasa")
    assert dewasa
    assert all(s["category"] == "dewasa" for s in dewasa)
    assert any(s["id"] == "archive" for s in list_sources())


def test_registry_json_shape():
    reg = registry_json()
    assert set(reg) == {"modes", "sources", "categories", "discover"}
    assert any(m["id"] == "auto" for m in reg["modes"])
    assert any(c["id"] == "arsip" for c in reg["categories"])
    assert any(p["method"] == "archive" for p in reg["discover"])
    assert any(p["method"] == "auto" for p in reg["discover"])


def test_custom_registry_extends(tmp_path):
    custom = tmp_path / "sources.json"
    custom.write_text(json.dumps({
        "modes": {"kustom": {"label": "Kustom", "use_extractor": False, "note": "uji"}},
        "sources": [{"id": "situs-uji", "label": "Situs Uji", "category": "umum",
                     "mode": "kustom", "hosts": ["uji.example"]}],
    }), encoding="utf-8")
    reg = registry_json(custom)
    assert any(m["id"] == "kustom" for m in reg["modes"])
    assert any(s["id"] == "situs-uji" for s in reg["sources"])
    assert mode_options("kustom", custom)["use_extractor"] is False
    assert "umum" in {c["id"] for c in list_categories(custom)}

import json
import pytest
from PySide6.QtGui import QImage, QColor
from src.ui.theme_portable import export_theme, import_theme


def test_portable_theme_embeds_images_without_source_paths(tmp_path):
    path = tmp_path / "private-original.png"
    image = QImage(80, 30, QImage.Format_RGB32); image.fill(QColor("#ff8822")); image.save(str(path))
    manifest = tmp_path / "theme.json"
    export_theme({"name": "Example", "base": "Midnight Violet", "accent": "#ff8822", "top_banner": str(path)}, manifest)
    assert str(path) not in manifest.read_text()
    path.unlink()
    imported = import_theme(manifest, tmp_path / "imported")
    assert QImage(imported["top_banner"]).pixelColor(0, 0).name() == "#ff8822"


def test_theme_import_rejects_css_and_unknown_asset_fields(tmp_path):
    path = tmp_path / "theme.json"
    base = {"schema": 1, "name": "Test", "base": "Midnight Violet", "accent": "#123456"}
    for extra in ({"accent": "red; background:url(file:///secret)"},
                  {"images": {"../../outside": "AAAA"}}):
        path.write_text(json.dumps(dict(base, **extra)), encoding="utf-8")
        with pytest.raises(ValueError):
            import_theme(path, tmp_path / "owned")

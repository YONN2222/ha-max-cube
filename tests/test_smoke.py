import json
from pathlib import Path


def test_packages_importable():
    import custom_components.max_cube_local  # noqa: F401
    import custom_components.max_cube_local.client  # noqa: F401

    manifest = json.loads(
        Path("custom_components/max_cube_local/manifest.json").read_text()
    )
    assert manifest["domain"] == "max_cube_local"
    assert manifest["config_flow"] is True
    assert manifest["iot_class"] == "local_polling"
    assert "version" in manifest

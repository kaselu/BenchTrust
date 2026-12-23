"""Run the official Hub packaging and validation functions offline, with no upload."""

import json
import sys
import types
from pathlib import Path


def verify(source: Path, package: Path) -> dict:
    """Source points to the checkout's marketplace directory containing plugins_market."""
    sys.path.insert(0, str(source.resolve()))
    # The import package initializer starts unrelated publishing/database imports.
    # Use its original directory as a namespace. Neither validator is substituted.
    namespace = types.ModuleType("plugins_market.imports")
    namespace.__path__ = [str(source.resolve() / "plugins_market/imports")]
    sys.modules[namespace.__name__] = namespace
    from plugins_market.imports.publish_wrap import (
        PublishMetadataOverrides,
        prepare_publish_zip_content,
    )
    from plugins_market.validation import extract_plugin_metadata

    wrapped = prepare_publish_zip_content(
        package.read_bytes(),
        filename=package.name,
        overrides=PublishMetadataOverrides(),
        default_author="Astra",
    )
    fields = extract_plugin_metadata(wrapped)
    assert fields["name"] == "benchtrust-evidence-guard"
    assert fields["version"] == "1.0.0" and fields["plugin_type"] == "agent-plugin"
    assert fields["icon_bytes"].startswith(b"\x89PNG")
    return {
        **{k: fields[k] for k in ("name", "version", "plugin_type")},
        "icon_bytes": len(fields["icon_bytes"]),
        "offline_validation": "pass",
        "uploaded": False,
    }


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]), Path(sys.argv[2]))))

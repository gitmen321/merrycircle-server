"""Keep the public README endpoint inventory aligned with the generated schema."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_readme_starts_with_architecture_and_documents_every_application_endpoint():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert text.startswith("![MerryCircle system architecture](docs/architecture/images/01-system.png)")
    contract = json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))
    expected = {
        (method.upper(), path)
        for path, operations in contract["paths"].items()
        for method in operations
        if method in {"get", "post", "put", "patch", "delete", "head", "options"}
    }
    listed = re.findall(r"^\| `([A-Z]+) ([^`]+)` \|", text, re.MULTILINE)
    assert len(listed) == len(set(listed)), "Do not duplicate an endpoint in the inventory"
    assert set(listed) == expected
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if not target.startswith(("https:", "http:", "mailto:")):
            assert (ROOT / target.split("#")[0]).exists(), target

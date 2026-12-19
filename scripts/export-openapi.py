import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.main import app

target = Path("openapi.json")
schema = app.openapi()
# Keep the existing ordering when a folder refactor has not changed the contract.
if not target.exists() or json.loads(target.read_text(encoding="utf-8")) != schema:
    target.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
print(f"Exported authoritative API contract to {target}")

"""Extract only approved local design assets, never execute the Figma importer."""
from pathlib import Path
import csv
import io
import json
import zipfile

ROOT = Path(__file__).resolve().parents[2]
with zipfile.ZipFile(ROOT / 'design_docs/MerryCircle-Figma.zip') as source:
    for item in source.namelist():
        name = item.removeprefix('MerryCircle/')
        if name.startswith(('Fonts/', 'Images/')):
            target = ROOT / 'frontend/packages/ui/public' / name.lower()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source.read(item))
    tokens = json.loads(source.read('MerryCircle/tokens.json'))
    target = ROOT / 'frontend/packages/ui/src/tokens.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(tokens, indent=2) + '\n', encoding='utf-8')
    rows = list(csv.DictReader(io.StringIO(source.read('MerryCircle/index.csv').decode('utf-8-sig'), newline='')))
    screens = json.loads(source.read('MerryCircle/screens.json'))
    assert len(rows) == 193 and {r['ID'] for r in rows} == set(screens)
    target = ROOT / 'server/docs/design/frame-index.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding='utf-8')
print('Validated 193 design IDs; extracted fonts, licenses, photographs, and tokens.')

"""Document HTTP handlers and their service targets without importing/running the app."""

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def linked(path, line, label):
    return f"[{label}](../{path.as_posix()}#L{line})"


def generate():
    sections = []
    endpoints = set()
    for file in sorted((ROOT / "app/routes").glob("*.py")):
        if file.name in {"__init__.py", "router.py"}:
            continue
        tree = ast.parse(file.read_text(encoding="utf-8-sig"))
        imports = {}
        for node in tree.body:
            if isinstance(node, ast.ImportFrom):
                for item in node.names:
                    imports[item.asname or item.name] = (node.module, item.name)
        prefix = ""
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
                if ast.unparse(node.value.func) == "APIRouter":
                    prefix = next((ast.literal_eval(k.value) for k in node.value.keywords if k.arg == "prefix"), "")
        rows = []
        for handler in tree.body:
            if not isinstance(handler, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in handler.decorator_list:
                if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute) and decorator.func.attr in METHODS):
                    continue
                method = decorator.func.attr.upper()
                path = prefix + ast.literal_eval(decorator.args[0])
                assert (path, method) not in endpoints, (path, method)
                endpoints.add((path, method))
                service = "Inline handler (see source)"
                for call in ast.walk(handler):
                    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Call)):
                        continue
                    constructor = call.func.value.func
                    if not (isinstance(constructor, ast.Name) and constructor.id.endswith("Service")):
                        continue
                    module, class_name = imports[constructor.id]
                    service_path = Path(*module.split(".")).with_suffix(".py")
                    service_tree = ast.parse((ROOT / service_path).read_text(encoding="utf-8-sig"))
                    cls = next(n for n in service_tree.body if isinstance(n, ast.ClassDef) and n.name == class_name)
                    target = next(n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == call.func.attr)
                    service = linked(service_path, target.lineno, f"`{class_name}.{target.name}()`")
                    break
                guard = next((a.annotation.id for a in handler.args.args if a.arg == "ctx" and isinstance(a.annotation, ast.Name)), None)
                guard = imports.get(guard, (None, guard))[1] if guard else "None (health)"
                inputs = next((ast.unparse(a.annotation) for a in handler.args.args if a.arg == "data" and a.annotation), "Path/query/header inputs; see handler")
                response = next((ast.unparse(k.value) for k in decorator.keywords if k.arg == "response_model"), "Handler return value / explicit Response")
                status = next((ast.unparse(k.value) for k in decorator.keywords if k.arg == "status_code"), "200")
                route = linked(file.relative_to(ROOT), handler.lineno, f"`{handler.name}()`")
                cells = [f"`{method} {path}`", route, service, f"`{guard}`", f"`{inputs}`", f"`{response}` ({status})"]
                rows.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
        if rows:
            sections.append(f"## {file.name}\n\n| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |\n| --- | --- | --- | --- | --- | --- |\n" + "\n".join(rows))
    contract = json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))
    documented = {(path, method.upper()) for path, operations in contract["paths"].items() for method in operations if method in METHODS}
    assert endpoints == documented, f"Route/OpenAPI mismatch: {endpoints ^ documented}"
    intro = f"""# Complete backend endpoint map

Generated from source without importing the application or connecting to PostgreSQL/Redis. All **{len(endpoints)} method/path definitions** are cross-checked against `openapi.json`. Rebuild with `.\\.venv\\Scripts\\python.exe scripts/export-endpoint-map.py`; add `--check` to verify without writing.

Route functions are the HTTP/controller layer. Service classes implement workflows and most database queries. There is no separate controller or repository folder. Database transactions come from `app/database/connection.py`; SQLAlchemy models are in `app/database/models.py`. A service's linked line is the place to begin following its query/helper calls.

`CTX` resolves the session/context but does not by itself require sign-in; a service may impose extra checks. `USER` requires a non-admin web identity; `ADMIN` requires an admin identity. The resolved dependency is shown even when a route imports USER/ADMIN under the local name CTX. Object ownership, invitation access and membership rules remain in services/helpers. A listed default success status does not exclude business errors; safe error responses are installed by `app/core/error_handlers.py`.

Request-body DTOs and response types are in `app/schemas/api.py`, `google_auth.py` or `media.py`; path/query/header validation is defined in the route signature. Some endpoints deliberately build explicit safe dictionaries rather than declaring a response model. Health readiness performs its small database check inside its handler; Google configuration reads settings inside its handler. FastAPI also exposes framework-generated `/docs`, `/redoc` and `/openapi.json`, outside this application-route inventory.

Admin directory routes are parameterized: `directory` is allowlisted in `app/services/admin.py` as users, organizers, organizations, events, bookings, reviews, reports, audit and jobs. For example, `GET /api/v1/admin/events` runs `directory_list()` below; it is not a separate events controller. Each action is also explicitly authorized/allowlisted by the service.

"""
    return intro + "\n\n".join(sections) + "\n"


if __name__ == "__main__":
    result = generate()
    target = ROOT / "docs/ENDPOINT_MAP.md"
    if "--check" in sys.argv:
        if not target.exists() or target.read_text(encoding="utf-8") != result:
            raise SystemExit("Endpoint map is stale; regenerate it.")
        print("Endpoint map matches route source and OpenAPI.")
    else:
        target.write_text(result, encoding="utf-8")
        print("Exported complete endpoint map to docs/ENDPOINT_MAP.md")

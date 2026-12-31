"""Map every route through its controller, workflow and persistence boundary."""

import ast
import json
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def linked(path, line, label):
    return f"[{label}](../{path.as_posix()}#L{line})"


@lru_cache
def source(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8-sig"))
    imports = {
        item.asname or item.name: (node.module, item.name)
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
        for item in node.names
    }
    return tree, imports


def resolve(imports, name):
    module, class_name = imports[name]
    path = Path(*module.split(".")).with_suffix(".py")
    tree, nested_imports = source(path)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    return path, cls, nested_imports


def constructor(call, suffix):
    if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute):
        return None
    receiver = call.func.value
    name = receiver.func if isinstance(receiver, ast.Call) else receiver
    return name.id if isinstance(name, ast.Name) and name.id.endswith(suffix) else None


def layers(handler):
    controller_call = next(node for node in ast.walk(handler) if constructor(node, "Controller"))
    return controller_call


def trace_controller(imports, call):
    name = constructor(call, "Controller")
    path, cls, imports = resolve(imports, name)
    method = next(
        node
        for node in cls.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == call.func.attr
    )
    controller = linked(path, method.lineno, f"`{name}.{method.name}()`")
    dependencies = {}
    for node in ast.walk(cls):
        if (
            isinstance(node, ast.Assign)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id.endswith("Service")
        ):
            for target in node.targets:
                if isinstance(target, ast.Attribute):
                    dependencies[target.attr] = node.value.func.id
    services, repositories = [], []
    for node in ast.walk(method):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        value = node.func.value
        service_name = constructor(node, "Service")
        if (
            isinstance(value, ast.Attribute)
            and isinstance(value.value, ast.Name)
            and value.value.id == "self"
        ):
            service_name = dependencies.get(value.attr)
        if not service_name:
            continue
        spath, service_cls, service_imports = resolve(imports, service_name)
        smethod = next(
            item
            for item in service_cls.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == node.func.attr
        )
        services.append(linked(spath, smethod.lineno, f"`{service_name}.{smethod.name}()`"))
        repo_name = None
        for item in ast.walk(service_cls):
            if isinstance(item, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "repository_type" for target in item.targets
            ):
                repo_name = ast.unparse(item.value)
        if repo_name:
            rpath, repo_cls, _ = resolve(service_imports, repo_name)
        elif service_name == "HealthService":
            rpath = Path("app/repositories/health.py")
            repo_cls = next(item for item in source(rpath)[0].body if isinstance(item, ast.ClassDef))
            repo_name = repo_cls.name
        else:
            rpath, repo_name = Path("app/repositories/base.py"), "BaseRepository"
            repo_cls = next(item for item in source(rpath)[0].body if isinstance(item, ast.ClassDef))
        repositories.append(linked(rpath, repo_cls.lineno, f"`{repo_name}`"))
    return (
        controller,
        "<br/>".join(dict.fromkeys(services)) or "Read-only configuration/probe",
        "<br/>".join(dict.fromkeys(repositories)) or "None",
    )


def generate():
    sections, endpoints = [], set()
    for file in sorted((ROOT / "app/routes").glob("*.py")):
        if file.name in {"__init__.py", "router.py"}:
            continue
        tree, imports = source(file.relative_to(ROOT))
        prefix = ""
        for node in tree.body:
            if (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Call)
                and ast.unparse(node.value.func) == "APIRouter"
            ):
                prefix = next(
                    (ast.literal_eval(k.value) for k in node.value.keywords if k.arg == "prefix"), ""
                )
        rows = []
        for handler in tree.body:
            if not isinstance(handler, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in handler.decorator_list:
                if not (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr in METHODS
                ):
                    continue
                method, path = decorator.func.attr.upper(), prefix + ast.literal_eval(decorator.args[0])
                assert (path, method) not in endpoints, (path, method)
                endpoints.add((path, method))
                controller, services, repositories = trace_controller(imports, layers(handler))
                guard = next(
                    (
                        a.annotation.id
                        for a in handler.args.args
                        if a.arg == "ctx" and isinstance(a.annotation, ast.Name)
                    ),
                    None,
                )
                guard = imports.get(guard, (None, guard))[1] if guard else "None (health/config)"
                inputs = next(
                    (
                        ast.unparse(a.annotation)
                        for a in handler.args.args
                        if a.arg == "data" and a.annotation
                    ),
                    "Path/query/header inputs",
                )
                response = next(
                    (ast.unparse(k.value) for k in decorator.keywords if k.arg == "response_model"),
                    "Safe explicit result/Response",
                )
                status = next(
                    (ast.unparse(k.value) for k in decorator.keywords if k.arg == "status_code"), "200"
                )
                route = linked(file.relative_to(ROOT), handler.lineno, f"`{handler.name}()`")
                cells = [
                    f"`{method} {path}`",
                    route,
                    controller,
                    services,
                    repositories,
                    f"`{guard}`",
                    f"`{inputs}`",
                    f"`{response}` ({status})",
                ]
                rows.append("| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |")
        if rows:
            sections.append(
                f"## {file.name}\n\n| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |\n| --- | --- | --- | --- | --- | --- | --- | --- |\n"
                + "\n".join(rows)
            )
    contract = json.loads((ROOT / "openapi.json").read_text(encoding="utf-8"))
    documented = {
        (path, method.upper())
        for path, operations in contract["paths"].items()
        for method in operations
        if method in METHODS
    }
    assert endpoints == documented, f"Route/OpenAPI mismatch: {endpoints ^ documented}"
    intro = f"""# Complete backend endpoint map

Generated from source without starting the app or opening database connections. All **{len(endpoints)} method/path definitions** match `openapi.json`. Run `python scripts/export-endpoint-map.py` to rebuild, or add `--check` to verify.

Follow each row from route -> controller -> service -> repository. Routes own FastAPI paths, typed input and dependencies. Controllers adapt cookies, headers, provider proofs and named inbound rate policies. Services enforce business rules and object-level authorization. Repositories contain SQLAlchemy queries, locks and paging. The request transaction is owned by `app/database/connection.py`, not by individual repositories.

The repository column names the primary persistence boundary. Services also use shared access/projection/idempotency helpers (`services/shared.py`, `identity_helpers.py`, `metrics.py`) and their repositories. Authentication helpers share the same transaction through `repositories/identity.py`; cookie handling is in `controllers/cookies.py`. All private/session responses preserve their existing safe response projections.

`CTX` resolves optional identity and enforces request security; `USER` additionally requires a web account and `ADMIN` requires the independent administrator realm. Services still check ownership and organization membership. Public health and Google configuration are intentionally available without sign-in. Generic read/action budgets are applied by the context dependency, and endpoint-specific policies by controllers. Safe exception rendering is centralized in `core/error_handlers.py`.

Admin directories are allowlisted in `repositories/admin.py`; actions are validated by `services/admin.py`. Body schemas live in `schemas/`; path/query/header schemas remain visible in routes. Framework-generated `/docs`, `/redoc`, `/openapi.json` are outside this inventory. See [the backend guide](BACKEND_GUIDE.md) and [architecture decision](architecture/LAYERING_DECISION.md).

"""
    return intro + "\n\n".join(sections) + "\n"


if __name__ == "__main__":
    result = generate()
    target = ROOT / "docs/ENDPOINT_MAP.md"
    if "--check" in sys.argv:
        if not target.exists() or target.read_text(encoding="utf-8") != result:
            raise SystemExit("Endpoint map is stale; regenerate it.")
        print("Endpoint map matches all route/controller/service definitions and OpenAPI.")
    else:
        target.write_text(result, encoding="utf-8")
        print("Exported complete endpoint map to docs/ENDPOINT_MAP.md")

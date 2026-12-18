"""T031 (US4): статическая проверка централизации Shared Store Layer (FR-010/SC-007).

AST-скан production-путей: пакетов `packages/*/src` (КРОМЕ store-layer) и
`scripts/*.py` (не тесты). Скан ЯВНО покрывает `packages/reporting/` и report-путь
core (решение вариант A, 2026-12-17): в reporting прямых store-ссылок быть не должно.

Семантика detections (без списка исключений для CORE):
- WRITE-обходы: вызовы `.save()/.add()/.mark_seen()/.remove()` вне store-layer,
  если receiver — инстанциация store-класса или объект read-API слоя (запись должна
  идти только через write-API). Неизвестные receivers (напр. `set.add`) не помечаются
  (ограничение статического анализа задокументировано).
- READ-обходы: вызовы `.filter_new()/.entries()/.by_url()/.contains()` вне store-layer,
  если receiver — инстанциация store-класса (обход read-API). Вызовы на объектах,
  полученных из read-API слоя (`layer.read_*()`), РАЗРЕШЕНЫ контрактом store-layer
  (read-only чтение загруженного store'а), поэтому не помечаются.
- Инстанциация store-классов (`DedupStore()/PendingStore()/ScoreStore()/ResolvedStore()`)
  вне store-layer = обход загрузки слоя = violation.

LEGACY-SCOPE (отдельный scope, НЕ валит тест): `packages/upwork-mcp/src`,
`packages/linkedin-mcp/src` — legacy MCP-серверы сохранены до T042 как rollback-
поверхность (решение пользователя 2026-12-17); их прямые store-обходы фиксируются
сканом как KNOWN-LEGACY и удаляются вместе с пакетами в T042. Это разрешение
конфликта T031/T042: CORE-скан строг и без исключений; legacy объявлен отдельно
и не обходит FR-010 для текущего приложения (адаптеры/core/cli/MCP чисты).
"""
from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STORE_CLASSES = {"DedupStore", "PendingStore", "ScoreStore", "ResolvedStore"}
WRITERS = {"save", "add", "mark_seen", "remove"}
READERS = {"filter_new", "entries", "by_url", "contains"}
STORE_LAYER = REPO / "packages" / "store-layer"
LEGACY_DIRS = [REPO / "packages" / "upwork-mcp" / "src",
               REPO / "packages" / "linkedin-mcp" / "src"]


def _scan_files():
    files = []
    for pkg in sorted((REPO / "packages").iterdir()):
        src = pkg / "src"
        if not src.is_dir() or pkg == STORE_LAYER:
            continue
        files.extend(sorted(src.rglob("*.py")))
    files.extend(p for p in sorted((REPO / "scripts").glob("*.py"))
                 if not p.name.startswith("test_") and p.name != "conftest.py")
    return files


def _is_legacy(path: Path) -> bool:
    return any(path.is_relative_to(d) for d in LEGACY_DIRS)


def _assignments(tree: ast.AST) -> dict[str, str]:
    """var -> unparse(assigned expr) внутри всех функций модуля."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign) and len(sub.targets) == 1 \
                        and isinstance(sub.targets[0], ast.Name):
                    out[sub.targets[0].id] = ast.unparse(sub.value)
    return out


def _receiver_tag(receiver: ast.expr, assigns: dict[str, str]) -> str:
    text = ast.unparse(receiver)
    if any(f"{c}(" in text for c in STORE_CLASSES):
        return "storeclass"
    if "read_" in text:
        return "readapi"
    if isinstance(receiver, ast.Name) and receiver.id in assigns:
        src = assigns[receiver.id]
        if any(f"{c}(" in src for c in STORE_CLASSES):
            return "storeclass"
        if "read_" in src:
            return "readapi"
    return "unknown"


def scan() -> tuple[list[str], list[str]]:
    """Возвращает (core_violations, legacy_violations) в виде 'file:line: detail'."""
    core, legacy = [], []
    for path in _scan_files():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assigns = _assignments(tree)
        for node in ast.walk(tree):
            detail = None
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id in STORE_CLASSES:
                detail = f"store-class instantiation {node.func.id}()"
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                tag = _receiver_tag(node.func.value, assigns)
                attr = node.func.attr
                if attr in WRITERS and (
                    tag == "storeclass" or (tag == "readapi" and attr in ("save", "mark_seen"))
                ):
                    detail = f"write {attr}() outside layer (receiver={tag})"
                elif attr in READERS and tag == "storeclass":
                    detail = f"read {attr}() bypassing read-API (receiver={tag})"
            if detail:
                item = f"{path.relative_to(REPO)}:{getattr(node, 'lineno', 0)}: {detail}"
                (legacy if _is_legacy(path) else core).append(item)
    return core, legacy


def test_no_direct_store_access_outside_layer():
    core, _ = scan()
    assert core == [], "FR-010/SC-007 violations (core scope):\n" + "\n".join(core)


def test_legacy_scope_known_or_absent_post_t042():
    _, legacy = scan()
    legacy_present = (REPO / "packages" / "upwork-mcp").exists() or \
        (REPO / "packages" / "linkedin-mcp").exists()
    if legacy_present:
        # Legacy MCP сохранён до T042 (решение пользователя 2026-12-17): обходы
        # зафиксированы как KNOWN-LEGACY и удаляются вместе с пакетами в T042.
        assert legacy, "ожидались известные legacy-обходы до T042"
        files = {item.split(":")[0] for item in legacy}
        assert files <= {"packages/upwork-mcp/src/upwork_mcp/server.py",
                         "packages/upwork-mcp/src/upwork_mcp/tools/remote_boards.py",
                         "packages/linkedin-mcp/src/server.py"}, files
    else:
        # Пост-T042: legacy-пакеты удалены — legacy-scope пуст; CORE-контроль
        # обходов Store Layer остаётся строгим (test_no_direct_store_access...).
        assert legacy == [], legacy


def test_scan_covers_reporting_and_core():
    covered = {str(p.relative_to(REPO)) for p in _scan_files()}
    assert any(c.startswith("packages/reporting/src/") for c in covered)
    assert any(c.startswith("packages/careerpilot-core/src/") for c in covered)
    assert any(c.startswith("packages/filtering/src/") for c in covered)
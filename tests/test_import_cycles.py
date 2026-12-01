"""パッケージ構成のテスト: モジュールやサブパッケージが import で循環していないか確かめる。"""

import ast
import re
from pathlib import Path

import shaberryta

PACKAGE_DIR = Path(shaberryta.__file__).parent
STATIC_DIR = PACKAGE_DIR / "static"

# import 文 / export 文の from と、動的 import() の相対指定
JS_IMPORT = re.compile(
    r"""(?:import|export)[^'"]*?from\s*['"](\.[^'"]+)['"]|import\s*\(\s*['"](\.[^'"]+)['"]"""
)


def _module_name(path: Path) -> str:
    parts = list(path.relative_to(PACKAGE_DIR.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _python_graph() -> dict[str, set[str]]:
    paths = {_module_name(p): p for p in PACKAGE_DIR.rglob("*.py")}
    graph: dict[str, set[str]] = {}
    for name, path in paths.items():
        targets: list[str] = []
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                targets += [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    parent = name.split(".")
                    if path.name != "__init__.py":
                        parent = parent[:-1]
                    parent = parent[: len(parent) - (node.level - 1)]
                    base = ".".join([*parent, base] if base else parent)
                targets += [base] + [f"{base}.{alias.name}" for alias in node.names]
        deps = set()
        for target in targets:
            # 「from パッケージ import 関数」も拾えるよう、存在するモジュールまで縮める
            while target and target not in paths:
                target = target.rpartition(".")[0]
            if target and target != name:
                deps.add(target)
        graph[name] = deps
    return graph


def _js_graph() -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {}
    for path in STATIC_DIR.glob("*.js"):
        deps = set()
        for match in JS_IMPORT.finditer(path.read_text(encoding="utf-8")):
            target = (path.parent / (match.group(1) or match.group(2))).resolve()
            if target.parent == STATIC_DIR.resolve():
                deps.add(target.name)
        graph[path.name] = deps
    return graph


def _cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """2つ以上のモジュールからなる強連結成分(= 循環)を返す。"""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    found: list[list[str]] = []

    def visit(v: str) -> None:
        index[v] = low[v] = len(index)
        stack.append(v)
        on_stack.add(v)
        for w in graph.get(v, ()):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            component = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                component.append(w)
                if w == v:
                    break
            if len(component) > 1:
                found.append(sorted(component))

    for v in graph:
        if v not in index:
            visit(v)
    return found


def test_cycles_detects_loop():
    """検出の仕組みそのものが、循環を見逃さないこと。"""
    graph = {"a": {"b"}, "b": {"c"}, "c": {"a"}, "d": {"a"}}
    assert _cycles(graph) == [["a", "b", "c"]]


def test_python_modules_have_no_import_cycle():
    """Python のモジュール同士が循環して、読み込み順で壊れる構成にならないこと。"""
    graph = _python_graph()
    assert "shaberryta.app" in graph
    assert _cycles(graph) == []


def test_subpackages_have_no_mutual_dependency():
    """サブパッケージ同士の依存が一方向に保たれ、責務の境界が崩れないこと。"""

    def package_of(module: str) -> str:
        return ".".join(module.split(".")[:2])

    graph: dict[str, set[str]] = {}
    for module, deps in _python_graph().items():
        package = package_of(module)
        graph.setdefault(package, set()).update(
            package_of(d) for d in deps if package_of(d) != package
        )
    assert _cycles(graph) == []


def test_js_modules_have_no_import_cycle():
    """フロントエンドのモジュール同士が循環して、初期化順で壊れる構成にならないこと。"""
    graph = _js_graph()
    assert "app.js" in graph
    assert _cycles(graph) == []

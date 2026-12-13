#!/usr/bin/env python3
"""Gera o índice determinístico do código vivo (.sdd/state/.sdd-code-map.json) e o grafo de contexto."""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

from _sdd_common import (
    CODE_MAP_PATH,
    find_project_root,
    iter_repo_files,
    match_any_glob,
    normalize_path,
    parse_arch_config,
    read_text_norm,
    utc_now,
    write_json_atomic,
)
from _sdd_graph import build_code_graph

DEFAULT_GLOBS = {
    "route_files": ["**/urls.py", "**/routes.py", "**/router.py", "**/routes/*.ts", "**/routes/*.js"],
    "test_files": ["**/test_*.py", "**/tests.py", "**/tests/*.py", "**/*.test.ts", "**/*.spec.ts"],
    "migration_globs": ["**/migrations/*.py", "**/migrations/*.sql"],
}


def extract_routes(text: str) -> list[str]:
    routes: list[str] = []
    app_match = re.search(r'app_name\s*=\s*["\']([\w-]+)["\']', text)
    ns = app_match.group(1) if app_match else ""
    for name in re.findall(r'name\s*=\s*["\']([\w:-]+)["\']', text):
        full = f"{ns}:{name}" if (ns and ":" not in name) else name
        if full not in routes:
            routes.append(full)
    for dec_path in re.findall(r'@(?:app|router)\.(?:get|post|put|patch|delete)\(\s*["\']([^"\']+)["\']', text):
        if dec_path not in routes:
            routes.append(dec_path)
    return routes


def extract_models(text: str) -> list[str]:
    return re.findall(
        r"class\s+([A-Z]\w+)\s*\([^)]*(?:Model|Base|SQLModel|Schema)[^)]*\)\s*:",
        text,
    )


def build_code_map(root: Path, persist_graph: bool = True) -> dict[str, Any]:
    try:
        cfg = parse_arch_config(root)
    except Exception:
        cfg = DEFAULT_GLOBS

    route_files: dict[str, list[str]] = {}
    models: dict[str, list[str]] = {}
    templates: list[str] = []
    test_files: list[str] = []
    migrations: list[str] = []

    for fpath in iter_repo_files(root):
        rel = normalize_path(str(fpath.relative_to(root)))
        ext = fpath.suffix.lower()
        if match_any_glob(rel, cfg["migration_globs"]):
            migrations.append(rel)
            continue
        if match_any_glob(rel, cfg["test_files"]):
            test_files.append(rel)
            continue
        if ext in {".html", ".htm", ".vue", ".jsx", ".tsx"}:
            templates.append(rel)
        if match_any_glob(rel, cfg["route_files"]):
            try:
                route_files[rel] = extract_routes(read_text_norm(fpath))
            except Exception:
                route_files[rel] = []
        if ext == ".py" and fpath.stat().st_size < 512_000:
            try:
                found = extract_models(read_text_norm(fpath))
                if found:
                    models[rel] = found
            except Exception:
                pass

    should_persist_graph = persist_graph and (root / ".sdd" / "state").is_dir()
    graph = build_code_graph(root, persist=should_persist_graph)
    gstats = graph.get("stats", {})

    return {
        "schema_version": "7.0",
        "generated_at": utc_now(),
        "route_files": dict(sorted(route_files.items())),
        "models": dict(sorted(models.items())),
        "templates": sorted(templates),
        "test_files": sorted(test_files),
        "migration_count": len(migrations),
        "graph_nodes": int(gstats.get("nodes", 0)),
        "graph_edges": int(gstats.get("edges", 0)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Atualiza .sdd/state/.sdd-code-map.json e o grafo de contexto")
    parser.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)
    root = find_project_root(args.root)
    (root / ".sdd" / "state").mkdir(parents=True, exist_ok=True)
    code_map = build_code_map(root, persist_graph=True)
    write_json_atomic(root / CODE_MAP_PATH, code_map)
    print(
        f"[discovery] OK: {len(code_map['route_files'])} arquivos de rota, "
        f"{sum(len(v) for v in code_map['models'].values())} models, "
        f"{len(code_map['templates'])} templates, {len(code_map['test_files'])} testes, "
        f"grafo({code_map['graph_nodes']} nós / {code_map['graph_edges']} arestas)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

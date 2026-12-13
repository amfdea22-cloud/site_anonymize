#!/usr/bin/env python3
"""Grafo leve de contexto e dependências (stdlib-only) do SDD Orchestrator v7.3.1."""
from __future__ import annotations

import ast
import json
import posixpath
import re
from collections import deque
from pathlib import Path
from typing import Any

from _sdd_common import (
    CODE_GRAPH_PATH,
    iter_repo_files,
    match_any_glob,
    normalize_path,
    parse_arch_config,
    path_key,
    read_text_norm,
    utc_now,
    write_json_atomic,
)

GRAPH_SCHEMA_VERSION = "7.3"
MAX_GRAPH_FILE_BYTES = 512_000
DEFAULT_MAX_DEPTH = 2
DEFAULT_HUB_THRESHOLD = 15
DEFAULT_MAX_CODE = 12
DEFAULT_MAX_TESTS = 8

SOURCE_ROOT_PREFIXES = ("src/", "backend/", "app/")
PY_EXTS = {".py"}
TEMPLATE_EXTS = {".html", ".htm", ".jinja", ".jinja2", ".njk"}
JS_EXTS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue"}
GRAPH_PARSED_EXTS = PY_EXTS | TEMPLATE_EXTS | JS_EXTS
JS_RESOLVE_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue")

DEFAULT_MIGRATION_GLOBS = ["**/migrations/*.py", "**/migrations/*.sql"]

EDGE_WEIGHTS = {
    "anchor": 0,
    "render": 1,
    "template": 1,
    "route": 2,
    "import": 3,
    "stem": 4,
}

# Regexes para templates, rotas e fallback de imports
PY_RENDER_RE = re.compile(
    r"""\b(?:render|render_to_string|get_template|TemplateResponse)\s*\(\s*(?:[^,)]{0,120},\s*)?["']([^"'\n]+\.(?:html|htm|jinja|jinja2|njk))["']"""
)
PY_TEMPLATE_ATTR_RE = re.compile(
    r"""\btemplate_name\s*=\s*["']([^"'\n]+\.(?:html|htm|jinja|jinja2|njk))["']"""
)
PY_URL_INCLUDE_RE = re.compile(
    r"""\binclude\s*\(\s*["']([A-Za-z_][\w.]*)["']"""
)
PY_FALLBACK_IMPORT_RE = re.compile(r"^\s*import\s+([A-Za-z_][\w.,\s]*)", re.MULTILINE)
PY_FALLBACK_FROM_RE = re.compile(
    r"^\s*from\s+(\.*[A-Za-z_][\w.]*|\.+)\s+import\s+([A-Za-z0-9_,\s*()]+)", re.MULTILINE
)
TPL_TAG_RE = re.compile(
    r"""\{%-?\s*(?:extends|include)\s+["']([^"'\n]+)["']"""
)
JS_IMPORT_RE = re.compile(
    r"""(?:\b(?:import|export)\s+(?:[^'";]{0,300}?\s+from\s+)?|\brequire\s*\(\s*|\bimport\s*\(\s*)["'](\.{1,2}/[^"'\n]+)["']"""
)
DYNAMIC_TOKENS = ("{{", "{%", "{", "$", "%s")


def _is_static_ref(ref: str) -> bool:
    s = ref.strip()
    if not s or len(s) > 240:
        return False
    return not any(tok in s for tok in DYNAMIC_TOKENS)


def _extract_py_imports_ast(text: str) -> list[dict[str, Any]]:
    tree = ast.parse(text)
    found: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name:
                    found.append({"module": alias.name, "names": [], "level": 0})
        elif isinstance(node, ast.ImportFrom):
            names = [a.name for a in node.names if a.name and a.name != "*"]
            found.append(
                {
                    "module": node.module or "",
                    "names": sorted(set(names)),
                    "level": int(node.level or 0),
                }
            )
    return found


def _extract_py_imports_regex(text: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for m in PY_FALLBACK_IMPORT_RE.finditer(text):
        for part in m.group(1).split(","):
            mod = part.strip().split()[0] if part.strip() else ""
            if mod:
                found.append({"module": mod, "names": [], "level": 0})
    for m in PY_FALLBACK_FROM_RE.finditer(text):
        raw_mod = m.group(1).strip()
        level = len(raw_mod) - len(raw_mod.lstrip("."))
        mod = raw_mod.lstrip(".")
        raw_names = m.group(2).replace("(", "").replace(")", "")
        names: list[str] = []
        for part in raw_names.split(","):
            tok = part.strip().split()[0] if part.strip() else ""
            if tok and tok != "*":
                names.append(tok)
        found.append({"module": mod, "names": sorted(set(names)), "level": level})
    return found


def extract_raw_refs(ext: str, text: str) -> dict[str, Any]:
    ext = ext.lower()
    py_imports: list[dict[str, Any]] = []
    templates: set[str] = set()
    url_includes: set[str] = set()
    js_imports: set[str] = set()

    if ext in PY_EXTS:
        try:
            py_imports = _extract_py_imports_ast(text)
        except (SyntaxError, ValueError):
            py_imports = _extract_py_imports_regex(text)
        for m in PY_RENDER_RE.finditer(text):
            ref = m.group(1).strip()
            if _is_static_ref(ref):
                templates.add(normalize_path(ref))
        for m in PY_TEMPLATE_ATTR_RE.finditer(text):
            ref = m.group(1).strip()
            if _is_static_ref(ref):
                templates.add(normalize_path(ref))
        for m in PY_URL_INCLUDE_RE.finditer(text):
            mod = m.group(1).strip()
            if mod:
                url_includes.add(mod)
    elif ext in TEMPLATE_EXTS:
        for m in TPL_TAG_RE.finditer(text):
            ref = m.group(1).strip()
            if _is_static_ref(ref):
                templates.add(normalize_path(ref))
    elif ext in JS_EXTS:
        for m in JS_IMPORT_RE.finditer(text):
            ref = m.group(1).strip()
            if _is_static_ref(ref):
                js_imports.add(ref)

    # Deduplica py_imports mantendo determinismo
    seen_imp: set[tuple[int, str, tuple[str, ...]]] = set()
    uniq_py: list[dict[str, Any]] = []
    for imp in py_imports:
        key = (int(imp.get("level", 0)), str(imp.get("module", "")), tuple(imp.get("names", [])))
        if key not in seen_imp:
            seen_imp.add(key)
            uniq_py.append({"level": key[0], "module": key[1], "names": list(key[2])})
    uniq_py.sort(key=lambda x: (x["level"], x["module"], x["names"]))

    return {
        "py_imports": uniq_py,
        "templates": sorted(templates),
        "url_includes": sorted(url_includes),
        "js_imports": sorted(js_imports),
    }


def _build_py_module_index(all_files: list[str], file_cache: dict[str, Any] | None = None) -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}

    def _reg(mod_name: str, rel: str) -> None:
        if not mod_name:
            return
        bucket = index.setdefault(mod_name, [])
        if rel not in bucket:
            bucket.append(rel)

    for rel in all_files:
        if not rel.endswith(".py"):
            continue
        # Ignora __init__.py vazios (boilerplate Django) para não gerar arestas/hubs fantasmas
        if rel == "__init__.py" or rel.endswith("/__init__.py"):
            if file_cache is not None:
                meta = file_cache.get(rel)
                if isinstance(meta, dict) and int(meta.get("size", 0)) == 0:
                    continue
        candidates = [rel]
        for pref in SOURCE_ROOT_PREFIXES:
            if rel.startswith(pref):
                candidates.append(rel[len(pref):])
        for cand in candidates:
            if cand.endswith("/__init__.py"):
                dotted = cand[: -len("/__init__.py")].replace("/", ".")
            elif cand == "__init__.py":
                dotted = ""
            else:
                dotted = cand[:-3].replace("/", ".")
            _reg(dotted, rel)
    return index


def _build_template_index(all_files: list[str]) -> tuple[dict[str, str], dict[str, list[str]], dict[str, list[str]]]:
    exact_map: dict[str, str] = {}
    after_tpl_map: dict[str, list[str]] = {}
    basename_map: dict[str, list[str]] = {}

    for rel in all_files:
        ext = Path(rel).suffix.lower()
        if ext not in TEMPLATE_EXTS:
            continue
        exact_map[path_key(rel)] = rel
        lower_rel = rel.lower()
        if "/templates/" in lower_rel:
            idx = lower_rel.rfind("/templates/")
            suffix = rel[idx + len("/templates/"):]
            after_tpl_map.setdefault(path_key(suffix), []).append(rel)
        elif lower_rel.startswith("templates/"):
            suffix = rel[len("templates/"):]
            after_tpl_map.setdefault(path_key(suffix), []).append(rel)
        bname = Path(rel).name
        basename_map.setdefault(path_key(bname), []).append(rel)

    return exact_map, after_tpl_map, basename_map


def _resolve_py_module(dotted: str, py_index: dict[str, list[str]]) -> list[str]:
    if not dotted:
        return []
    hits = py_index.get(dotted)
    if hits:
        return hits
    return []


def _resolve_py_import(src: str, imp: dict[str, Any], py_index: dict[str, list[str]]) -> list[str]:
    level = int(imp.get("level", 0))
    mod = str(imp.get("module", "")).strip()
    names = list(imp.get("names", []))
    resolved: list[str] = []

    if level > 0:
        # Calcula pacote base do arquivo fonte (tratando src/, backend/, app/ se necessário)
        base_variants: list[str] = [src]
        for pref in SOURCE_ROOT_PREFIXES:
            if src.startswith(pref):
                base_variants.append(src[len(pref):])
        for variant in base_variants:
            parts = variant.split("/")
            pkg_parts = parts[:-1]  # diretório do arquivo (para __init__.py ou módulo normal)
            up = level - 1
            if up > len(pkg_parts):
                continue
            anchor_parts = pkg_parts[: len(pkg_parts) - up] if up > 0 else list(pkg_parts)
            base_dotted = ".".join(p for p in anchor_parts if p)
            if mod:
                full_mod = f"{base_dotted}.{mod}" if base_dotted else mod
                unmatched = False
                for nm in names:
                    cand = f"{full_mod}.{nm}"
                    hits = _resolve_py_module(cand, py_index)
                    if hits:
                        resolved.extend(hits)
                    else:
                        unmatched = True
                if unmatched or not names:
                    resolved.extend(_resolve_py_module(full_mod, py_index))
            else:
                unmatched = False
                for nm in names:
                    cand = f"{base_dotted}.{nm}" if base_dotted else nm
                    hits = _resolve_py_module(cand, py_index)
                    if hits:
                        resolved.extend(hits)
                    else:
                        unmatched = True
                if (unmatched or not names) and base_dotted:
                    resolved.extend(_resolve_py_module(base_dotted, py_index))
            if resolved:
                break
    else:
        if names and mod:
            unmatched = False
            for nm in names:
                hits = _resolve_py_module(f"{mod}.{nm}", py_index)
                if hits:
                    resolved.extend(hits)
                else:
                    unmatched = True
            if unmatched:
                resolved.extend(_resolve_py_module(mod, py_index))
        elif mod:
            hits = _resolve_py_module(mod, py_index)
            if hits:
                resolved.extend(hits)
            elif "." in mod:
                # Fallback para import a.b.c onde a.b é o módulo
                parts = mod.split(".")
                for cut in range(len(parts) - 1, 0, -1):
                    ph = _resolve_py_module(".".join(parts[:cut]), py_index)
                    if ph:
                        resolved.extend(ph)
                        break

    return [r for r in resolved if r != src]


def _resolve_template(
    ref: str,
    src: str,
    exact_map: dict[str, str],
    after_tpl_map: dict[str, list[str]],
    basename_map: dict[str, list[str]],
) -> list[str]:
    clean = normalize_path(ref).lstrip("/")
    k = path_key(clean)
    if k in exact_map and exact_map[k] != src:
        return [exact_map[k]]
    if k in after_tpl_map:
        hits = [h for h in after_tpl_map[k] if h != src]
        if len(hits) == 1:
            return hits
        if len(hits) > 1:
            # Desambigua priorizando mesma pasta raiz/app
            src_top = src.split("/")[0] if "/" in src else ""
            same_app = [h for h in hits if h.startswith(src_top + "/")] if src_top else []
            return same_app or hits
    if "/" not in clean and k in basename_map:
        # Só usa basename se for único no repositório (R1-4)
        hits = [h for h in basename_map[k] if h != src]
        if len(hits) == 1:
            return hits
    return []


def _resolve_js_import(src: str, ref: str, file_key_map: dict[str, str]) -> list[str]:
    src_dir = posixpath.dirname(src)
    joined = posixpath.normpath(posixpath.join(src_dir, ref)) if src_dir else posixpath.normpath(ref)
    if joined.startswith(".."):
        return []
    candidates = [joined]
    if not Path(joined).suffix:
        for ext in JS_RESOLVE_EXTS:
            candidates.append(joined + ext)
        for ext in (".ts", ".tsx", ".js", ".jsx"):
            candidates.append(f"{joined}/index{ext}")
    for cand in candidates:
        hit = file_key_map.get(path_key(cand))
        if hit and hit != src:
            return [hit]
    return []


def _load_existing_cache(root: Path) -> dict[str, Any]:
    gpath = root / CODE_GRAPH_PATH
    if not gpath.is_file():
        return {}
    try:
        data = json.loads(read_text_norm(gpath))
        if data.get("schema_version") == GRAPH_SCHEMA_VERSION and isinstance(data.get("file_cache"), dict):
            return data["file_cache"]
    except Exception:
        pass
    return {}


def build_code_graph(root: Path, persist: bool = True) -> dict[str, Any]:
    try:
        cfg = parse_arch_config(root)
        mig_globs = cfg.get("migration_globs", DEFAULT_MIGRATION_GLOBS)
    except Exception:
        mig_globs = DEFAULT_MIGRATION_GLOBS

    old_cache = _load_existing_cache(root)
    all_files: list[str] = []
    file_paths: dict[str, Path] = {}

    for fpath in iter_repo_files(root):
        rel = normalize_path(str(fpath.relative_to(root)))
        if match_any_glob(rel, mig_globs):
            continue
        all_files.append(rel)
        file_paths[rel] = fpath

    all_files.sort()
    file_key_map = {path_key(r): r for r in all_files}
    new_cache: dict[str, Any] = {}
    cache_hits = 0
    cache_misses = 0

    for rel in all_files:
        ext = Path(rel).suffix.lower()
        if ext not in GRAPH_PARSED_EXTS:
            continue
        fpath = file_paths[rel]
        try:
            st = fpath.stat()
        except OSError:
            continue
        if st.st_size > MAX_GRAPH_FILE_BYTES:
            continue

        cached = old_cache.get(rel)
        if (
            isinstance(cached, dict)
            and cached.get("mtime_ns") == st.st_mtime_ns
            and cached.get("size") == st.st_size
            and isinstance(cached.get("refs"), dict)
        ):
            new_cache[rel] = cached
            cache_hits += 1
        else:
            try:
                text = read_text_norm(fpath)
            except Exception:
                continue
            refs = extract_raw_refs(ext, text)
            new_cache[rel] = {
                "mtime_ns": st.st_mtime_ns,
                "size": st.st_size,
                "refs": refs,
            }
            cache_misses += 1

    py_index = _build_py_module_index(all_files, new_cache)
    exact_tpl, after_tpl, base_tpl = _build_template_index(all_files)

    edges: dict[str, list[dict[str, str]]] = {}
    total_edges = 0

    for src, meta in sorted(new_cache.items()):
        refs = meta["refs"]
        ext = Path(src).suffix.lower()
        edge_map: dict[str, str] = {}

        def _add_edge(dst: str, kind: str) -> None:
            if not dst or dst == src:
                return
            prev = edge_map.get(dst)
            if prev is None or EDGE_WEIGHTS.get(kind, 9) < EDGE_WEIGHTS.get(prev, 9):
                edge_map[dst] = kind

        for imp in refs.get("py_imports", []):
            for dst in _resolve_py_import(src, imp, py_index):
                _add_edge(dst, "import")

        for mod in refs.get("url_includes", []):
            for dst in _resolve_py_module(mod, py_index):
                _add_edge(dst, "route")

        tpl_kind = "render" if ext in PY_EXTS else "template"
        for tref in refs.get("templates", []):
            for dst in _resolve_template(tref, src, exact_tpl, after_tpl, base_tpl):
                _add_edge(dst, tpl_kind)

        for jref in refs.get("js_imports", []):
            for dst in _resolve_js_import(src, jref, file_key_map):
                _add_edge(dst, "import")

        if edge_map:
            sorted_edges = [{"target": dst, "kind": k} for dst, k in sorted(edge_map.items())]
            edges[src] = sorted_edges
            total_edges += len(sorted_edges)

    graph_payload = {
        "schema_version": GRAPH_SCHEMA_VERSION,
        "generated_at": utc_now(),
        "file_cache": new_cache,
        "edges": edges,
        "stats": {
            "nodes": len(new_cache),
            "edges": total_edges,
            "cache_hits": cache_hits,
            "cache_misses": cache_misses,
        },
    }

    if persist:
        write_json_atomic(root / CODE_GRAPH_PATH, graph_payload)

    return graph_payload


def _same_scope_rank(rel: str, targets: set[str]) -> int:
    rel_parent = posixpath.dirname(rel)
    rel_top = rel.split("/")[0] if "/" in rel else ""
    target_parents = {posixpath.dirname(t) for t in targets}
    if rel_parent in target_parents:
        return 0
    if rel_top:
        target_tops = {t.split("/")[0] for t in targets if "/" in t}
        if rel_top in target_tops:
            return 1
    return 2


def query_impact_graph(
    graph: dict[str, Any],
    direct_targets: set[str],
    test_globs: list[str],
    extra_hits: dict[str, tuple[str, str]] | None = None,
    max_depth: int = DEFAULT_MAX_DEPTH,
    hub_threshold: int = DEFAULT_HUB_THRESHOLD,
    max_code: int = DEFAULT_MAX_CODE,
    max_tests: int = DEFAULT_MAX_TESTS,
) -> dict[str, Any]:
    edges: dict[str, list[dict[str, str]]] = graph.get("edges", {})
    all_nodes: set[str] = set(graph.get("file_cache", {}).keys()) | set(edges.keys())
    for dst_list in edges.values():
        for e in dst_list:
            all_nodes.add(e["target"])

    node_key_map = {path_key(n): n for n in all_nodes}
    resolved_targets: set[str] = set()
    for t in direct_targets:
        norm = normalize_path(t)
        resolved_targets.add(node_key_map.get(path_key(norm), norm))

    # Constrói adjacência direta (uses) e reversa (used_by) em memória
    forward: dict[str, list[tuple[str, str]]] = {}
    reverse: dict[str, list[tuple[str, str]]] = {}
    for src, dst_list in edges.items():
        for e in dst_list:
            dst = e["target"]
            kind = e["kind"]
            forward.setdefault(src, []).append((dst, kind))
            reverse.setdefault(dst, []).append((src, kind))

    # 1. BFS reverso (quem depende do alvo), max_depth=2, corte de hub apenas em depth >= 1 (R1-5 + R2-2)
    hits: dict[str, tuple[int, str, str]] = {}  # file -> (depth, kind, via)
    hubs_skipped: set[str] = set()
    queue: deque[tuple[str, int]] = deque((t, 0) for t in sorted(resolved_targets))
    expanded: set[str] = set()

    while queue:
        curr, depth = queue.popleft()
        if depth >= max_depth:
            continue
        if curr in expanded:
            continue
        expanded.add(curr)

        dependents = reverse.get(curr, [])
        if depth >= 1 and len(dependents) > hub_threshold:
            hubs_skipped.add(curr)
            continue

        for dep, kind in dependents:
            if dep in resolved_targets:
                continue
            cand_depth = depth + 1
            prev = hits.get(dep)
            cand_score = (cand_depth, EDGE_WEIGHTS.get(kind, 9))
            prev_score = (prev[0], EDGE_WEIGHTS.get(prev[1], 9)) if prev else None
            if prev is None or cand_score < prev_score:
                hits[dep] = (cand_depth, kind, curr)
            # Não expande através de arquivos de teste (evita ruído transversal)
            if cand_depth < max_depth and not match_any_glob(dep, test_globs):
                queue.append((dep, cand_depth))

    # 2. Arestas diretas (uses — 1 salto apenas, sem rebote para used_by; R2-2)
    direct_deps: list[dict[str, str]] = []
    seen_fdeps: set[str] = set()
    for t in sorted(resolved_targets):
        for dst, kind in sorted(forward.get(t, []), key=lambda x: (EDGE_WEIGHTS.get(x[1], 9), x[0])):
            if dst in resolved_targets or dst in seen_fdeps:
                continue
            seen_fdeps.add(dst)
            direct_deps.append({"file": dst, "kind": kind, "from": t})

    # 3. Incorpora hits extras (âncoras explícitas e fallback stem para extensões sem parser)
    for rel, (kind, via) in (extra_hits or {}).items():
        if rel in resolved_targets:
            continue
        prev = hits.get(rel)
        cand_score = (1, EDGE_WEIGHTS.get(kind, 9))
        prev_score = (prev[0], EDGE_WEIGHTS.get(prev[1], 9)) if prev else None
        if prev is None or cand_score < prev_score:
            hits[rel] = (1, kind, via)

    # 4. Ranking determinístico sem viés alfabético + tetos separados (R2-3)
    code_items: list[tuple[tuple[int, int, int, str], str, int, str, str]] = []
    test_items: list[tuple[tuple[int, int, int, str], str, int, str, str]] = []

    for rel, (depth, kind, via) in hits.items():
        sort_key = (depth, _same_scope_rank(rel, resolved_targets), EDGE_WEIGHTS.get(kind, 9), rel)
        entry = (sort_key, rel, depth, kind, via)
        if match_any_glob(rel, test_globs):
            test_items.append(entry)
        else:
            code_items.append(entry)

    code_items.sort(key=lambda x: x[0])
    test_items.sort(key=lambda x: x[0])

    code_capped = code_items[:max_code]
    test_capped = test_items[:max_tests]

    impacted_direct = [
        {"file": rel, "kind": kind, "via": via}
        for _, rel, depth, kind, via in code_capped
        if depth == 1
    ]
    impacted_indirect = [
        {"file": rel, "kind": kind, "via": via}
        for _, rel, depth, kind, via in code_capped
        if depth >= 2
    ]
    impacted_tests_detail = [
        {"file": rel, "kind": kind, "via": via, "depth": depth}
        for _, rel, depth, kind, via in test_capped
    ]

    return {
        "impacted_code": [rel for _, rel, _, _, _ in code_capped],
        "impacted_tests": [rel for _, rel, _, _, _ in test_capped],
        "impacted_direct": impacted_direct,
        "impacted_indirect": impacted_indirect,
        "direct_dependencies": direct_deps[:max_code],
        "impacted_tests_detail": impacted_tests_detail,
        "hubs_skipped": sorted(hubs_skipped),
        "truncated": {
            "code": max(0, len(code_items) - max_code),
            "tests": max(0, len(test_items) - max_tests),
            "dependencies": max(0, len(direct_deps) - max_code),
        },
        "graph_stats": graph.get("stats", {"nodes": 0, "edges": 0}),
    }

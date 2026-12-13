#!/usr/bin/env python3
"""Mapeia arquivos impactados antes de ALTERAR/REMOVER ou /sdd-fix usando o grafo de contexto v7.3.1."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from _sdd_common import (
    STORIES_DIR,
    anchor_matches,
    find_project_root,
    iter_repo_files,
    load_state,
    match_any_glob,
    normalize_path,
    parse_arch_config,
    parse_surface_contract,
    read_text_norm,
)
from _sdd_graph import (
    DEFAULT_HUB_THRESHOLD,
    DEFAULT_MAX_CODE,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_TESTS,
    GRAPH_PARSED_EXTS,
    MAX_GRAPH_FILE_BYTES,
    build_code_graph,
    query_impact_graph,
)


def _scan_anchors_and_non_graph_fallbacks(
    root: Path,
    targets: set[str],
    anchors: set[str],
    mig_globs: list[str],
) -> dict[str, tuple[str, str]]:
    """Executa varredura textual apenas quando há âncoras explícitas ou alvos sem parser de grafo (R1-6 + R2-4)."""
    non_graph_targets = {t for t in targets if Path(t).suffix.lower() not in GRAPH_PARSED_EXTS}
    if not anchors and not non_graph_targets:
        return {}

    stems = {Path(t).stem: t for t in non_graph_targets if len(Path(t).stem) >= 3}
    hits: dict[str, tuple[str, str]] = {}

    for fpath in iter_repo_files(root):
        try:
            if fpath.stat().st_size > MAX_GRAPH_FILE_BYTES:
                continue
        except OSError:
            continue
        rel = normalize_path(str(fpath.relative_to(root)))
        if rel in targets or match_any_glob(rel, mig_globs):
            continue
        try:
            content = read_text_norm(fpath)
        except Exception:
            continue

        matched_anchor = next((a for a in sorted(anchors) if anchor_matches(content, a, fpath.suffix)), None)
        if matched_anchor:
            hits[rel] = ("anchor", matched_anchor)
            continue

        if non_graph_targets:
            matched_target = next((t for t in sorted(non_graph_targets) if t in content), None)
            if matched_target:
                hits[rel] = ("stem", matched_target)
                continue
            for stem, orig_t in sorted(stems.items()):
                if f"/{stem}" in content or f".{stem}" in content or f"import {stem}" in content:
                    hits[rel] = ("stem", orig_t)
                    break

    return hits


def analyze_impact(
    root: Path,
    story_id: str | None,
    files: list[str],
    max_depth: int = DEFAULT_MAX_DEPTH,
    hub_threshold: int = DEFAULT_HUB_THRESHOLD,
    max_code: int = DEFAULT_MAX_CODE,
    max_tests: int = DEFAULT_MAX_TESTS,
) -> dict[str, Any]:
    targets: set[str] = {normalize_path(f) for f in files if f.strip()}
    anchors: set[str] = set()

    if story_id:
        story_path = root / STORIES_DIR / f"{story_id}.md"
        if not story_path.exists():
            raise FileNotFoundError(f"Story não encontrada: {story_path}")
        rows = parse_surface_contract(read_text_norm(story_path))
        for row in rows:
            if row["action"] in {"ALTERAR", "REMOVER"}:
                if row["target_file"]:
                    targets.add(row["target_file"])
                if row["entry_file"] not in {"LAYOUT", "ROOT", "API"}:
                    targets.add(row["entry_file"])
                if row["anchor"]:
                    anchors.add(row["anchor"])

    try:
        cfg = parse_arch_config(root)
        test_globs = cfg["test_files"]
        mig_globs = cfg["migration_globs"]
    except Exception:
        test_globs = ["**/test_*.py", "**/tests.py"]
        mig_globs = ["**/migrations/*.py", "**/migrations/*.sql"]

    # Só persiste cache se .sdd/state/ já existir e não estiver em phase='review' (R2-1)
    can_persist = (root / ".sdd" / "state").is_dir()
    if can_persist:
        try:
            if load_state(root).get("phase") == "review":
                can_persist = False
        except Exception:
            pass

    graph = build_code_graph(root, persist=can_persist)
    extra_hits = _scan_anchors_and_non_graph_fallbacks(root, targets, anchors, mig_globs)
    res = query_impact_graph(
        graph=graph,
        direct_targets=targets,
        test_globs=test_globs,
        extra_hits=extra_hits,
        max_depth=max_depth,
        hub_threshold=hub_threshold,
        max_code=max_code,
        max_tests=max_tests,
    )

    return {
        "story": story_id or "",
        "direct_targets": sorted(targets),
        "anchors_checked": sorted(anchors),
        "impacted_code": res["impacted_code"],
        "impacted_tests": res["impacted_tests"],
        "impacted_direct": res["impacted_direct"],
        "impacted_indirect": res["impacted_indirect"],
        "direct_dependencies": res["direct_dependencies"],
        "impacted_tests_detail": res["impacted_tests_detail"],
        "hubs_skipped": res["hubs_skipped"],
        "truncated": res["truncated"],
        "graph_stats": res["graph_stats"],
    }


def _fmt_entries(items: list[dict[str, Any]], key_via: str = "via") -> str:
    if not items:
        return "-"
    parts = []
    for it in items:
        via = it.get(key_via, "")
        kind = it.get("kind", "")
        if via and kind:
            parts.append(f"{it['file']} ({kind} <- {via})")
        elif kind:
            parts.append(f"{it['file']} ({kind})")
        else:
            parts.append(it["file"])
    return ", ".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analisador de impacto com grafo de contexto SDD v7.3.1")
    parser.add_argument("--story", default=None)
    parser.add_argument("--files", nargs="*", default=[])
    parser.add_argument("--max-depth", type=int, default=DEFAULT_MAX_DEPTH)
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--root", type=Path, default=None)
    args = parser.parse_args(argv)

    if not args.story and not args.files:
        print("[impact] Informe --story US-XXX ou --files ...", file=sys.stderr)
        return 1

    root = find_project_root(args.root)
    report = analyze_impact(root, args.story, args.files, max_depth=max(1, min(args.max_depth, 2)))
    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        trunc = report["truncated"]
        print(f"[impact] Alvos diretos ({len(report['direct_targets'])}): {', '.join(report['direct_targets']) or '-'}")
        print(f"[impact] Impacto direto — 1 salto ({len(report['impacted_direct'])}): {_fmt_entries(report['impacted_direct'])}")
        print(f"[impact] Impacto indireto — 2 saltos ({len(report['impacted_indirect'])}): {_fmt_entries(report['impacted_indirect'])}")
        if report["direct_dependencies"]:
            print(f"[impact] Depende de — 1 salto ({len(report['direct_dependencies'])}): {_fmt_entries(report['direct_dependencies'], key_via='from')}")
        t_suffix = f" (+{trunc['tests']} omitidos)" if trunc["tests"] else ""
        print(f"[impact] Testes relacionados ({len(report['impacted_tests_detail'])}{t_suffix}): {_fmt_entries(report['impacted_tests_detail'])}")
        if trunc["code"]:
            print(f"[impact] Nota: +{trunc['code']} arquivo(s) de código omitido(s) pelo teto de contexto (top {DEFAULT_MAX_CODE}).")
        if report["hubs_skipped"]:
            print(f"[impact] Hubs não expandidos no 2º salto (> {DEFAULT_HUB_THRESHOLD} dep.): {', '.join(report['hubs_skipped'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

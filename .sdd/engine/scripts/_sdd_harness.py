#!/usr/bin/env python3
"""Módulo Harness Engineering da Onda 1 (v7.3.1) — stdlib-only.

Pilares:
1. Revisão Cross-Model por papel (agent_models + sync_project_agents com compatibilidade Claude/OpenCode).
2. Guardrails de Teste (AST Python + fallback JS/TS) + Linter escopado por família + Auto-Mock qualificado + File Bloat.
3. Memória Episódica Escopada com Progressive Disclosure (LESSONS_LEARNED.md).
4. Telemetria JSONL passiva resiliente + comando stats.
"""
from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
from urllib.parse import urlparse
from collections import Counter
from pathlib import Path
from typing import Any

from _sdd_common import (
    ENGINE_DIR,
    is_layer1_managed_path,
    LESSONS_PATH,
    SMOKE_FAILURES_DIR,
    SMOKE_TARGETS_PATH,
    TELEMETRY_PATH,
    match_any_glob,
    normalize_path,
    parse_arch_config,
    read_text_norm,
    resolve_venv_command,
    strip_comments,
    utc_now,
    write_json_atomic,
    write_utf8_nobom,
)

CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".vue", ".go", ".rs", ".java", ".rb", ".php", ".cs",
}

LINTER_EXTENSIONS_BY_TOOL: dict[str, set[str]] = {
    "ruff": {".py"},
    "flake8": {".py"},
    "mypy": {".py"},
    "pylint": {".py"},
    "bandit": {".py"},
    "pyright": {".py"},
    "eslint": {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs", ".vue"},
    "biome": {".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"},
    "oxlint": {".js", ".ts", ".jsx", ".tsx"},
    "golangci-lint": {".go"},
    "rubocop": {".rb"},
    "phpstan": {".php"},
}

GENERIC_MODULE_STEMS = {
    "views", "models", "forms", "urls", "utils", "helpers", "index", "app",
    "main", "serializers", "schemas", "admin", "tasks", "signals", "types",
    "config", "constants", "routes", "router", "controllers", "services",
}

FALLBACK_TAUTOLOGY_PATTERNS = [
    re.compile(r"^\s*assert\s+True\b"),
    re.compile(r"^\s*assert\s+not\s+False\b"),
    re.compile(r"^\s*assert\s+(\d+|['\"][^'\"]*['\"])\s*==\s*\1\b"),
    re.compile(r"\bexpect\s*\(\s*(true|false|\d+|['\"][^'\"]*['\"])\s*\)\.(?:toBe|toEqual|toStrictEqual)\s*\(\s*\1\s*\)"),
]

STRING_MOCK_RE = re.compile(
    r"(?:mock\.patch|monkeypatch\.setattr|vi\.mock|jest\.mock)\s*\(\s*[\"']([^\"']+)[\"']"
)
PATCH_OBJECT_RE = re.compile(
    r"mock\.patch\.object\s*\(\s*([A-Za-z_]\w*)\s*,\s*[\"']([^\"']+)[\"']"
)

LESSON_LINE_RE = re.compile(r"^\s*-\s*\[([^\]]+)\]\s+(.+?)\s*$")
ERROR_CODE_RE = re.compile(r"^([A-Z][A-Z0-9_]{2,}):")
CLAUDE_MODEL_ALIASES = {"sonnet", "opus", "haiku", "inherit"}


# ---------- Pilar A: Cross-Model Routing ----------

def model_provider_family(model_id: str) -> str:
    m = model_id.strip().lower()
    if not m:
        return ""
    if "/" in m:
        return m.split("/", 1)[0]
    for fam in ("claude", "anthropic", "gpt", "o1", "o3", "o4", "openai", "gemini", "google", "deepseek", "qwen", "llama"):
        if m.startswith(fam):
            if fam in {"claude", "anthropic"}:
                return "anthropic"
            if fam in {"gpt", "o1", "o3", "o4", "openai"}:
                return "openai"
            if fam in {"gemini", "google"}:
                return "google"
            return fam
    return m.split("-", 1)[0]


def normalize_claude_model(model_id: str) -> tuple[str, str | None]:
    """Retorna (modelo_valido_claude, aviso_opcional). Omite provedores externos incompatíveis."""
    m = model_id.strip()
    if not m:
        return "", None
    low = m.lower()
    if low in CLAUDE_MODEL_ALIASES or low.startswith("claude-"):
        return m, None
    if low.startswith("anthropic/"):
        stripped = m.split("/", 1)[1].strip()
        if stripped.lower().startswith("claude-") or stripped.lower() in CLAUDE_MODEL_ALIASES:
            return stripped, None
    return "", (
        f"WARN_CLAUDE_MODEL_SKIPPED: modelo '{m}' não é nativo do Claude Code; "
        "mantido em .opencode/agents/ e omitido em .claude/agents/ para evitar falha de subagente."
    )


def check_model_diversity(cfg: dict[str, Any]) -> list[str]:
    models = cfg.get("agent_models", {})
    b_model = models.get("builder", "").strip()
    a_model = models.get("auditor", "").strip()
    if not b_model or not a_model:
        return []
    if b_model.lower() == a_model.lower() or model_provider_family(b_model) == model_provider_family(a_model):
        return [
            f"WARN_SAME_MODEL_FAMILY: builder ('{b_model}') e auditor ('{a_model}') pertencem à mesma família. "
            "Para revisão Cross-Model efetiva, prefira provedores distintos."
        ]
    return []


def sync_project_agents(root: Path, agent_models: dict[str, str] | None = None) -> tuple[list[str], list[str], list[str]]:
    """Re-renderiza agentes locais instalados no projeto aplicando sdd-runtime.agent_models.

    Retorna: (updated_files, errors, warnings).
    """
    from render_cli_shortcuts import render_native_agent_content

    if agent_models is None:
        cfg = parse_arch_config(root)
        agent_models = cfg.get("agent_models", {})

    manifest_candidates = [
        root / ENGINE_DIR / "commands.manifest.json",
        root / "cli-shortcuts" / "commands.manifest.json",
    ]
    manifest_path = next((p for p in manifest_candidates if p.is_file()), None)
    if not manifest_path:
        return [], [f"MISSING_MANIFEST: commands.manifest.json não encontrado em {ENGINE_DIR}/."], []

    manifest = json.loads(read_text_norm(manifest_path))
    role_map = {
        "sdd-builder": agent_models.get("builder", "").strip(),
        "sdd-auditor": agent_models.get("auditor", "").strip(),
    }

    updated: list[str] = []
    warnings: list[str] = []
    target_dirs = [
        ("opencode", root / ".opencode" / "agents"),
        ("claude", root / ".claude" / "agents"),
    ]
    for target_name, ag_dir in target_dirs:
        if not ag_dir.is_dir():
            continue
        for ag_cfg in manifest.get("native_agents", []):
            name = ag_cfg["name"]
            dst = ag_dir / f"{name}.md"
            if not dst.is_file():
                continue
            model_val = role_map.get(name, "")
            if target_name == "claude":
                model_val, warn = normalize_claude_model(model_val)
                if warn and warn not in warnings:
                    warnings.append(warn)
            rendered = render_native_agent_content(target_name, ag_cfg, model=model_val)
            write_utf8_nobom(dst, rendered)
            updated.append(normalize_path(str(dst.relative_to(root))))
    return updated, [], warnings


# ---------- Pilar B: Linter por Família + AST Anti-Tautologia + Auto-Mock Qualificado + File Bloat ----------

def infer_linter_extensions(cfg: dict[str, Any]) -> set[str]:
    explicit = cfg.get("lint_extensions") or []
    if explicit:
        return set(explicit)
    lint_cmd = cfg.get("lint_cmd") or []
    for token in lint_cmd:
        base = Path(token.strip()).stem.lower()
        if base in LINTER_EXTENSIONS_BY_TOOL:
            return set(LINTER_EXTENSIONS_BY_TOOL[base])
    return set(CODE_EXTENSIONS)


def run_diff_linter(root: Path, cfg: dict[str, Any], changed_files: list[str]) -> list[str]:
    lint_cmd = cfg.get("lint_cmd") or []
    if not lint_cmd:
        return []
    allowed_exts = infer_linter_extensions(cfg)
    targets: list[str] = []
    for rel in sorted(set(changed_files)):
        if rel.startswith(ENGINE_DIR + "/") or is_layer1_managed_path(rel):
            continue
        if match_any_glob(rel, cfg["migration_globs"]):
            continue
        fpath = root / rel
        if fpath.is_file() and fpath.suffix.lower() in allowed_exts:
            targets.append(rel)
    if not targets:
        return []

    cmd = resolve_venv_command([*lint_cmd, *targets], root)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        return [f"LINT_CMD_NOT_FOUND: linter '{lint_cmd[0]}' não encontrado no ambiente (.venv/PATH)."]
    if proc.returncode != 0:
        out = (proc.stdout + "\n" + proc.stderr).strip()[-1200:]
        return [f"LINT_FAILED: {' '.join(cmd)}\n{out}"]
    return []


def _is_literal_node(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(_is_literal_node(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(
            (k is not None and _is_literal_node(k) and _is_literal_node(v))
            for k, v in zip(node.keys, node.values)
        )
    return False


def _literal_value(node: ast.AST) -> Any:
    return ast.literal_eval(node)


def _is_tautological_python_expr(expr: ast.AST) -> bool:
    # assert True / assert 1 / assert "ok"
    if isinstance(expr, ast.Constant) and bool(expr.value) is True:
        return True
    # assert not False / assert not 0 / assert not None
    if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
        if isinstance(expr.operand, ast.Constant) and bool(expr.operand.value) is False:
            return True
    # assert 1 == 1 / assert True is True / assert None is None / assert [] == []
    if isinstance(expr, ast.Compare) and len(expr.ops) == 1 and len(expr.comparators) == 1:
        op = expr.ops[0]
        left, right = expr.left, expr.comparators[0]
        if isinstance(op, (ast.Eq, ast.Is)) and _is_literal_node(left) and _is_literal_node(right):
            try:
                return _literal_value(left) == _literal_value(right)
            except Exception:
                return False
        if isinstance(op, (ast.NotEq, ast.IsNot)) and _is_literal_node(left) and _is_literal_node(right):
            try:
                return _literal_value(left) != _literal_value(right)
            except Exception:
                return False
    return False


def _check_python_ast_tautologies(fpath: Path, rel: str, added_linenos: set[int] | None) -> list[str]:
    text = read_text_norm(fpath)
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError:
        return []

    raw_lines = text.splitlines()
    errors: list[str] = []
    for node in ast.walk(tree):
        lineno = getattr(node, "lineno", None)
        if lineno is None:
            continue
        if added_linenos is not None and lineno not in added_linenos:
            continue

        if isinstance(node, ast.Assert) and _is_tautological_python_expr(node.test):
            snippet = raw_lines[lineno - 1].strip() if 0 < lineno <= len(raw_lines) else "assert ..."
            errors.append(f"TEST_TAUTOLOGY: asserção trivial em '{rel}:{lineno}': `{snippet}`")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            fname = node.func.attr
            args = node.args
            taut = False
            if fname == "assertTrue" and len(args) >= 1 and _is_tautological_python_expr(args[0]):
                taut = True
            elif fname == "assertFalse" and len(args) >= 1 and isinstance(args[0], ast.Constant) and bool(args[0].value) is False:
                taut = True
            elif fname == "assertEqual" and len(args) >= 2 and _is_literal_node(args[0]) and _is_literal_node(args[1]):
                try:
                    taut = _literal_value(args[0]) == _literal_value(args[1])
                except Exception:
                    taut = False
            if taut:
                snippet = raw_lines[lineno - 1].strip() if 0 < lineno <= len(raw_lines) else f"{fname}(...)"
                errors.append(f"TEST_TAUTOLOGY: asserção trivial em '{rel}:{lineno}': `{snippet}`")
    return errors


def check_test_tautologies(
    root: Path,
    cfg: dict[str, Any],
    added_by_file: dict[str, list[str]],
    added_linenos_by_file: dict[str, set[int]] | None = None,
) -> list[str]:
    errors: list[str] = []
    candidate_files = sorted(set(added_by_file.keys()) | set((added_linenos_by_file or {}).keys()))
    for rel in candidate_files:
        if not match_any_glob(rel, cfg["test_files"]):
            continue
        fpath = root / rel
        if rel.endswith(".py") and fpath.is_file():
            linenos = added_linenos_by_file.get(rel) if added_linenos_by_file is not None else None
            errors.extend(_check_python_ast_tautologies(fpath, rel, linenos))
            continue
        for line in added_by_file.get(rel, []):
            for pat in FALLBACK_TAUTOLOGY_PATTERNS:
                if pat.search(line):
                    errors.append(f"TEST_TAUTOLOGY: asserção trivial detectada em '{rel}': `{line.strip()}`")
                    break
    return errors


def check_self_mock_warnings(root: Path, cfg: dict[str, Any], changed_files: list[str]) -> list[str]:
    warnings: list[str] = []
    unique_stems: set[str] = set()
    generic_qualified: dict[str, set[str]] = {}  # stem -> {parent_pkg, ...}
    test_targets: list[str] = []

    for rel in sorted(set(changed_files)):
        if rel.startswith(ENGINE_DIR + "/") or is_layer1_managed_path(rel) or match_any_glob(rel, cfg["migration_globs"]):
            continue
        if match_any_glob(rel, cfg["test_files"]):
            test_targets.append(rel)
            continue
        p = Path(rel)
        if p.suffix.lower() not in CODE_EXTENSIONS:
            continue
        stem = p.stem
        if len(stem) < 3 or stem == "__init__":
            continue
        parent = p.parent.name if p.parent.name else ""
        if stem.lower() in GENERIC_MODULE_STEMS:
            if parent:
                generic_qualified.setdefault(stem, set()).add(parent)
        else:
            unique_stems.add(stem)

    if (not unique_stems and not generic_qualified) or not test_targets:
        return []

    for trel in test_targets:
        tpath = root / trel
        if not tpath.is_file():
            continue
        clean = strip_comments(read_text_norm(tpath), tpath.suffix)

        # 1. Mocks por string: mock.patch("..."), monkeypatch.setattr("..."), vi.mock("..."), jest.mock("...")
        for m in STRING_MOCK_RE.finditer(clean):
            target_str = m.group(1)
            parts = [tok for tok in re.split(r"[./\\:]", target_str) if tok]
            part_set = set(parts)
            matched: list[str] = sorted(part_set & unique_stems)
            for idx in range(len(parts) - 1):
                parent_tok, stem_tok = parts[idx], parts[idx + 1]
                if stem_tok in generic_qualified and parent_tok in generic_qualified[stem_tok]:
                    matched.append(f"{parent_tok}.{stem_tok}")
            if matched:
                warnings.append(
                    f"WARN_SELF_MOCK: '{trel}' mocka '{target_str}' (módulo tocado na fatia: {', '.join(sorted(set(matched)))}) — "
                    "Auditor deve confirmar que a regra real foi exercitada."
                )

        # 2. mock.patch.object(modulo, "attr")
        for m in PATCH_OBJECT_RE.finditer(clean):
            obj_name, attr_name = m.group(1), m.group(2)
            hit = False
            if obj_name in unique_stems:
                hit = True
            elif obj_name in generic_qualified:
                for parent_pkg in generic_qualified[obj_name]:
                    if re.search(rf"\b(?:from\s+[\w.]*{re.escape(parent_pkg)}\s+import\s+[^\n]*\b{re.escape(obj_name)}\b|import\s+[\w.]*{re.escape(parent_pkg)}\.{re.escape(obj_name)}\b)", clean):
                        hit = True
                        break
            if hit:
                warnings.append(
                    f"WARN_SELF_MOCK: '{trel}' usa mock.patch.object({obj_name}, '{attr_name}') sobre módulo tocado na fatia — "
                    "Auditor deve confirmar que a regra real foi exercitada."
                )
    return warnings


def check_file_bloat_warnings(root: Path, cfg: dict[str, Any], changed_files: list[str]) -> list[str]:
    limit = int(cfg.get("max_file_lines", 400))
    if limit <= 0:
        return []
    warnings: list[str] = []
    for rel in sorted(set(changed_files)):
        if rel.startswith(ENGINE_DIR + "/") or is_layer1_managed_path(rel):
            continue
        if match_any_glob(rel, cfg["test_files"]) or match_any_glob(rel, cfg["migration_globs"]):
            continue
        fpath = root / rel
        if not fpath.is_file() or fpath.suffix.lower() not in CODE_EXTENSIONS:
            continue
        n_lines = len(read_text_norm(fpath).splitlines())
        if n_lines > limit:
            warnings.append(
                f"WARN_FILE_BLOAT: '{rel}' tem {n_lines} linhas (teto recomendado: {limit}). "
                "Considere extrair responsabilidades para manter coesão."
            )
    return warnings


# ---------- Pilar C: Memória Episódica Escopada ----------

def parse_lessons(root: Path) -> list[dict[str, str]]:
    lpath = root / LESSONS_PATH
    if not lpath.is_file():
        return []
    lessons: list[dict[str, str]] = []
    for line in read_text_norm(lpath).splitlines():
        m = LESSON_LINE_RE.match(line)
        if not m:
            continue
        scope = m.group(1).strip()
        rule = m.group(2).strip()
        if scope and rule:
            lessons.append({"scope": scope, "rule": rule})
    return lessons


def select_scoped_lessons(root: Path, target_files: list[str], limit: int = 5) -> list[dict[str, str]]:
    lessons = parse_lessons(root)
    if not lessons or not target_files:
        return []
    norm_targets = [normalize_path(f) for f in target_files if f.strip()]
    specific: list[dict[str, str]] = []
    wildcard: list[dict[str, str]] = []

    for item in reversed(lessons):
        scope = item["scope"]
        if scope in {"*", "**", "**/*"}:
            wildcard.append(item)
        elif any(match_any_glob(tf, [scope]) for tf in norm_targets):
            specific.append(item)

    selected = specific[:limit]
    if len(selected) < limit:
        selected.extend(wildcard[: limit - len(selected)])
    return selected


def add_lesson(root: Path, scope: str, rule: str) -> tuple[bool, str]:
    scope_clean = " ".join(scope.strip().strip("[]").split())
    rule_clean = " ".join(rule.strip().split())
    if not scope_clean or "[" in scope_clean or "]" in scope_clean:
        return False, "INVALID_LESSON: --scope inválido (use glob limpo como 'templates/**' ou '*', sem colchetes internos)."
    if not rule_clean:
        return False, "INVALID_LESSON: --rule não pode ser vazio."
    if len(rule_clean) > 160:
        return False, f"LESSON_TOO_LONG: regra tem {len(rule_clean)} caracteres (máx. 160)."

    existing = parse_lessons(root)
    key_new = (scope_clean.lower(), rule_clean.lower())
    for item in existing:
        if (item["scope"].lower(), item["rule"].lower()) == key_new:
            return True, f"Lição já registrada (deduplicada): [{scope_clean}] {rule_clean}"

    lpath = root / LESSONS_PATH
    if lpath.is_file():
        content = read_text_norm(lpath).rstrip("\n")
    else:
        content = (
            "# Lições Aprendidas do Projeto (Memória Episódica Escopada)\n\n"
            "> Formato: `- [<glob>] <regra prática em até 160 caracteres>` (use `[*]` para regra global).\n"
        )
    new_line = f"- [{scope_clean}] {rule_clean}"
    write_utf8_nobom(lpath, f"{content}\n{new_line}\n")
    return True, f"Lição registrada em {LESSONS_PATH}: {new_line}"


# ---------- Pilar D: Telemetria JSONL Resiliente + Stats ----------

def extract_codes(messages: list[str]) -> list[str]:
    codes: list[str] = []
    for msg in messages:
        m = ERROR_CODE_RE.match(msg.strip())
        if m:
            codes.append(m.group(1))
    return codes


def record_telemetry(root: Path, event: str, data: dict[str, Any]) -> None:
    try:
        tpath = root / TELEMETRY_PATH
        tpath.parent.mkdir(parents=True, exist_ok=True)
        entry = {"ts": utc_now(), "event": event, **data}
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with open(tpath, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(line)
    except OSError:
        pass


def compute_stats(root: Path) -> dict[str, Any]:
    tpath = root / TELEMETRY_PATH
    if not tpath.is_file():
        return {
            "total_events": 0,
            "stories_finalized": 0,
            "first_pass_count": 0,
            "first_pass_rate": 0.0,
            "total_rejections": 0,
            "avg_rejections_per_story": 0.0,
            "total_build_checks": 0,
            "build_pass_rate": 0.0,
            "total_fixes": 0,
            "fix_close_attempts": 0,
            "smoke_checks": 0,
            "smoke_failures": 0,
            "top_errors": [],
            "top_warnings": [],
        }

    events: list[dict[str, Any]] = []
    for raw in read_text_norm(tpath).splitlines():
        raw = raw.strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                events.append(parsed)
        except Exception:
            continue

    finalized = [e for e in events if e.get("event") == "finalize_story"]
    rejections = [e for e in events if e.get("event") == "reject_story"]
    builds = [e for e in events if e.get("event") == "check_build"]
    fix_events = [e for e in events if e.get("event") == "fix_close"]
    fixes_ok = [e for e in fix_events if e.get("ok", True)]

    first_pass = sum(1 for e in finalized if e.get("first_pass_approval"))
    n_fin = len(finalized)
    n_builds = len(builds)
    builds_ok = sum(1 for e in builds if e.get("ok"))

    err_counter: Counter[str] = Counter()
    warn_counter: Counter[str] = Counter()
    smoke_events = [e for e in events if e.get("event") == "smoke_check"]
    standalone_smoke = [e for e in smoke_events if e.get("stage") in {"finalize", "manual"}]
    for e in (*builds, *fix_events, *standalone_smoke):
        for c in e.get("error_codes", []):
            err_counter[c] += 1
        for w in e.get("warn_codes", []):
            warn_counter[w] += 1

    return {
        "total_events": len(events),
        "stories_finalized": n_fin,
        "first_pass_count": first_pass,
        "first_pass_rate": round((first_pass / n_fin) * 100.0, 1) if n_fin else 0.0,
        "total_rejections": len(rejections),
        "avg_rejections_per_story": round(len(rejections) / n_fin, 2) if n_fin else 0.0,
        "total_build_checks": n_builds,
        "build_pass_rate": round((builds_ok / n_builds) * 100.0, 1) if n_builds else 0.0,
        "total_fixes": len(fixes_ok),
        "fix_close_attempts": len(fix_events),
        "smoke_checks": len(smoke_events),
        "smoke_failures": sum(1 for e in smoke_events if not e.get("ok", True)),
        "top_errors": [{"code": k, "count": v} for k, v in err_counter.most_common(5)],
        "top_warnings": [{"code": k, "count": v} for k, v in warn_counter.most_common(5)],
    }


# ---------- Pilar E (Onda 2): Browser-in-the-Loop Leve & Opt-in ----------

PARAM_ROUTE_RE = re.compile(r"(<[^>]+>|\{[^}]+\}|:[A-Za-z_]\w*|\*)")
ATTR_ANCHOR_RE = re.compile(r'^([\w:-]+)\s*=\s*["\'](.+)["\']$')
ROUTE_HINT_RE = re.compile(r"\((/[^)\s]+)\)")
WEB_SURFACE_KINDS = {"ROTA", "MENU", "COMPONENTE"}
UI_FILE_EXTENSIONS = {".html", ".htm", ".js", ".ts", ".jsx", ".tsx", ".vue", ".css", ".scss"}
LOCAL_SMOKE_HOSTS = {"localhost", "127.0.0.1", "::1"}


def is_parametrized_route(route_path: str) -> bool:
    return PARAM_ROUTE_RE.search(route_path) is not None


def is_local_url(url: str) -> bool:
    if not url:
        return True
    host = (urlparse(url).hostname or "").lower()
    return host in LOCAL_SMOKE_HOSTS


def extract_component_route_hint(identifier: str) -> str:
    m = ROUTE_HINT_RE.search(identifier)
    if m:
        return m.group(1)
    clean = identifier.strip()
    if clean.startswith("/") and " " not in clean:
        return clean
    return ""


def anchor_to_css_selector(anchor: str) -> str:
    clean = anchor.strip()
    m = ATTR_ANCHOR_RE.match(clean)
    if m:
        return f"[{m.group(1)}='{m.group(2)}']"
    if clean.startswith(("#", ".", "[")):
        return clean
    return f"[data-sdd='{clean}']"


def build_smoke_targets(
    story_id: str,
    rows: list[dict[str, Any]],
    cfg: dict[str, Any],
) -> dict[str, Any]:
    routes: list[dict[str, Any]] = []
    components: list[dict[str, Any]] = []
    menus: list[dict[str, Any]] = []

    for row in rows:
        act = row.get("action", "")
        kind = row.get("kind", "")
        if act == "REMOVER" or kind not in WEB_SURFACE_KINDS:
            continue
        ident = row.get("identifier", "").strip()
        anchor = row.get("anchor", "").strip()
        if kind == "ROTA":
            routes.append(
                {
                    "action": act,
                    "path": ident,
                    "anchor": anchor,
                    "parametrized": is_parametrized_route(ident),
                }
            )
        elif kind == "COMPONENTE":
            hint = extract_component_route_hint(ident)
            components.append(
                {
                    "action": act,
                    "identifier": ident,
                    "target_file": row.get("target_file", ""),
                    "anchor": anchor,
                    "selector": anchor_to_css_selector(anchor),
                    "route_hint": hint,
                    "route_hint_parametrized": is_parametrized_route(hint) if hint else False,
                }
            )
        elif kind == "MENU":
            menus.append(
                {
                    "action": act,
                    "identifier": ident,
                    "anchor": anchor,
                }
            )

    return {
        "schema_version": "7.2",
        "story": story_id,
        "base_url": cfg.get("smoke_base_url", ""),
        "default_routes": list(cfg.get("smoke_default_routes", [])),
        "routes": routes,
        "components": components,
        "menus": menus,
    }


def has_web_surface(rows: list[dict[str, Any]]) -> bool:
    return any(
        row.get("action") != "REMOVER" and row.get("kind") in WEB_SURFACE_KINDS
        for row in rows
    )


def touches_ui_files(files: list[str]) -> bool:
    return any(Path(f).suffix.lower() in UI_FILE_EXTENSIONS for f in files)


def should_run_smoke(
    cfg: dict[str, Any],
    stage: str,
    rows: list[dict[str, Any]] | None,
    delta_files: list[str] | None = None,
) -> bool:
    if not cfg.get("interface_visual"):
        return False
    if not cfg.get("smoke_cmd"):
        return False
    smoke_on = cfg.get("smoke_on", "build")
    if stage == "build" and smoke_on not in {"build", "both"}:
        return False
    if stage == "finalize" and smoke_on not in {"finalize", "both"}:
        return False
    if stage == "fix":
        # C4 + R2-4: /sdd-fix sempre valida superficie web independente de smoke_on;
        # em --story NONE (rows vazio), só dispara se smoke_default_routes estiver configurado e o diff tocar UI.
        if rows:
            return has_web_surface(rows)
        return bool(cfg.get("smoke_default_routes")) and bool(delta_files) and touches_ui_files(delta_files)
    if rows is not None and not has_web_surface(rows):
        return False
    return True


def check_smoke_config(root: Path, cfg: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    smoke_cmd = cfg.get("smoke_cmd") or []
    if not smoke_cmd:
        return warnings
    if not cfg.get("interface_visual"):
        warnings.append(
            "WARN_SMOKE_NO_UI: smoke_cmd configurado, mas interface_visual=false (smoke será ignorado)."
        )
        return warnings
    base_url = cfg.get("smoke_base_url", "")
    if base_url and not is_local_url(base_url):
        warnings.append(
            f"WARN_SMOKE_NON_LOCAL_URL: smoke_base_url ('{base_url}') não é local (localhost/127.0.0.1/::1). "
            "Evite apontar smoke tests para ambientes remotos/produção."
        )
    resolved = resolve_venv_command(smoke_cmd, root)
    exe = resolved[0]
    exe_path = Path(exe)
    if not exe_path.is_file() and not shutil.which(exe):
        warnings.append(
            f"WARN_SMOKE_CMD_MISSING: executável '{exe}' de smoke_cmd não encontrado (.venv/node_modules/PATH)."
        )
    if len(smoke_cmd) >= 2 and smoke_cmd[0] in {"python", "python3"} and smoke_cmd[1].endswith(".py"):
        script_p = root / smoke_cmd[1]
        if not script_p.is_file():
            warnings.append(
                f"WARN_SMOKE_SCRIPT_MISSING: script '{smoke_cmd[1]}' de smoke_cmd não existe no projeto."
            )
    return warnings


def run_smoke_check(
    root: Path,
    cfg: dict[str, Any],
    story_id: str,
    rows: list[dict[str, Any]],
    stage: str = "manual",
) -> tuple[bool, list[str], list[str], dict[str, Any]]:
    """Executa smoke_cmd (Browser-in-the-Loop opt-in).

    Retorna: (ok, errors, warnings, targets_payload).
    """
    smoke_cmd = cfg.get("smoke_cmd") or []
    targets = build_smoke_targets(story_id, rows, cfg)
    if not smoke_cmd:
        return True, [], ["WARN_SMOKE_DISABLED: smoke_cmd não configurado em docs/arquitetura.md."], targets

    targets_file = root / SMOKE_TARGETS_PATH
    write_json_atomic(targets_file, targets)

    env = os.environ.copy()
    env["SDD_SMOKE_TARGETS"] = str(targets_file)
    env["SDD_SMOKE_STORY"] = story_id
    env["SDD_SMOKE_BASE_URL"] = cfg.get("smoke_base_url", "")
    env["SDD_SMOKE_FAILURES_DIR"] = str(root / SMOKE_FAILURES_DIR)
    env["SDD_SMOKE_STAGE"] = stage

    resolved = resolve_venv_command(smoke_cmd, root)
    timeout_sec = int(cfg.get("smoke_timeout_sec", 60))

    try:
        proc = subprocess.run(
            resolved,
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
        )
    except FileNotFoundError:
        return False, [f"SMOKE_CMD_NOT_FOUND: comando '{resolved[0]}' não encontrado."], [], targets
    except subprocess.TimeoutExpired:
        return False, [f"SMOKE_TIMEOUT: smoke_cmd excedeu {timeout_sec}s ({' '.join(resolved)})."], [], targets

    if proc.returncode != 0:
        out = (proc.stdout + "\n" + proc.stderr).strip()[-1500:]
        return False, [f"SMOKE_FAILED: {' '.join(resolved)}\n{out}"], [], targets

    warns: list[str] = []
    if targets["routes"] and all(r["parametrized"] for r in targets["routes"]):
        warns.append(
            "WARN_SMOKE_ONLY_PARAM_ROUTES: todas as rotas da story são parametrizadas; verifique cobertura no runner."
        )
    for line in (proc.stdout or "").splitlines():
        if line.strip().startswith("WARN_SMOKE_"):
            warns.append(line.strip())
    return True, [], warns, targets

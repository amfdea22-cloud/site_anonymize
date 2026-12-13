#!/usr/bin/env python3
"""Biblioteca compartilhada stdlib-only do SDD Orchestrator v7.3.1."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tokenize
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from typing import Any


def read_framework_version() -> str:
    here = Path(__file__).resolve()
    for candidate in (here.parents[1] / "VERSION", here.parents[2] / "VERSION"):
        if candidate.is_file():
            val = candidate.read_text(encoding="utf-8-sig").strip()
            if val:
                return val
    return "7.3.1"


SCHEMA_VERSION = "7.0"
FRAMEWORK_VERSION = read_framework_version()
DEFAULT_LANGUAGE = "pt-BR"
ENGINE_DIR = ".sdd/engine"
STATE_PATH = ".sdd/state/.sdd-state.json"
CODE_MAP_PATH = ".sdd/state/.sdd-code-map.json"
CODE_GRAPH_PATH = ".sdd/state/.sdd-code-graph.json"
TELEMETRY_PATH = ".sdd/state/.sdd-telemetry.jsonl"
SMOKE_TARGETS_PATH = ".sdd/state/.sdd-smoke-targets.json"
SMOKE_FAILURES_DIR = ".sdd/state/smoke-failures"
LESSONS_PATH = ".sdd/state/LESSONS_LEARNED.md"
VISAO_PATH = "docs/visao.md"
REQUISITOS_PATH = "docs/requisitos.md"
ARQ_PATH = "docs/arquitetura.md"
DESIGN_PATH = "DESIGN.md"
DESIGN_PROTOTYPES_DIR = "design-prototypes"
STORIES_DIR = "docs/stories"

VALID_ACTIONS = {"CRIAR", "ALTERAR", "REMOVER"}
VALID_TYPES = {"ROTA", "MENU", "COMPONENTE", "API", "CLI", "JOB"}
RESERVED_ENTRIES = {"LAYOUT", "ROOT", "API"}

ACTION_ALIASES = {
    "CRIAR": "CRIAR", "CREATE": "CRIAR", "ADD": "CRIAR", "CREAR": "CRIAR", "NEW": "CRIAR",
    "ALTERAR": "ALTERAR", "UPDATE": "ALTERAR", "MODIFY": "ALTERAR", "EDIT": "ALTERAR", "MODIFICAR": "ALTERAR",
    "REMOVER": "REMOVER", "REMOVE": "REMOVER", "DELETE": "REMOVER", "ELIMINAR": "REMOVER",
}

TYPE_ALIASES = {
    "ROTA": "ROTA", "ROUTE": "ROTA", "RUTA": "ROTA", "PAGE": "ROTA",
    "MENU": "MENU", "MENÚ": "MENU",
    "COMPONENTE": "COMPONENTE", "COMPONENT": "COMPONENTE",
    "API": "API",
    "CLI": "CLI",
    "JOB": "JOB",
}

HEADER_PREFIXES_MULTILANG = ("aç", "ac", "action", "acción", "accion")

IGNORE_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", ".sdd",
    ".sdd-legacy-backup", "dist", "build", ".next", ".nuxt",
    DESIGN_PROTOTYPES_DIR,
}
IGNORE_DIRS_LOWER = {d.lower() for d in IGNORE_DIRS}

EPHEMERAL_MANAGED_FILES = {STATE_PATH, CODE_MAP_PATH, CODE_GRAPH_PATH, TELEMETRY_PATH, SMOKE_TARGETS_PATH}
LAYER1_MANAGED = EPHEMERAL_MANAGED_FILES | {REQUISITOS_PATH}
LAYER1_MANAGED_PREFIXES = (SMOKE_FAILURES_DIR + "/", DESIGN_PROTOTYPES_DIR + "/")
FRAMEWORK_TRACKED_PREFIXES = (".sdd/engine/", ".opencode/", ".claude/", ".gemini/", ".agent/")
FRAMEWORK_TRACKED_FILES = {"AGENTS.md", ".gitignore"}
BOOTSTRAP_EXEMPT_PREFIXES = FRAMEWORK_TRACKED_PREFIXES
BOOTSTRAP_EXEMPT_FILES = {
    "AGENTS.md", ".gitignore", VISAO_PATH, REQUISITOS_PATH,
    ARQ_PATH, DESIGN_PATH, ".sdd/state/LESSONS_LEARNED.md",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_project_root(start: Path | None = None) -> Path:
    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".sdd").exists() or (candidate / ".git").exists():
            return candidate
    return cur


def normalize_path(path_str: str) -> str:
    p = path_str.strip().strip("`").replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def path_key(path_str: str) -> str:
    norm = normalize_path(path_str)
    return norm.lower() if os.name == "nt" else norm


def is_framework_managed_path(rel_path: str) -> bool:
    rel = normalize_path(rel_path)
    k = path_key(rel)
    if k in {path_key(f) for f in FRAMEWORK_TRACKED_FILES}:
        return True
    return any(rel.startswith(pref) for pref in FRAMEWORK_TRACKED_PREFIXES)


def is_ephemeral_managed_path(rel_path: str) -> bool:
    """Arquivos/diretórios locais efêmeros ou ignorados no Git (exclui REQUISITOS_PATH, que é versionado)."""
    k = path_key(rel_path)
    if k in {path_key(p) for p in EPHEMERAL_MANAGED_FILES}:
        return True
    if k == path_key(DESIGN_PROTOTYPES_DIR) or k == path_key(SMOKE_FAILURES_DIR):
        return True
    return any(k.startswith(path_key(pref)) for pref in LAYER1_MANAGED_PREFIXES)


def is_layer1_managed_path(rel_path: str) -> bool:
    k = path_key(rel_path)
    if k == path_key(REQUISITOS_PATH):
        return True
    return is_ephemeral_managed_path(rel_path)


def read_text_norm(path: Path) -> str:
    text = path.read_text(encoding="utf-8-sig")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_utf8_nobom(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".sddtmp_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(norm)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def write_json_atomic(path: Path, payload: Any) -> None:
    content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    write_utf8_nobom(path, content)


def sha256_text(text: str) -> str:
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_text(read_text_norm(path))


def glob_match(rel_path: str, pattern: str) -> bool:
    rel = normalize_path(rel_path)
    pat = normalize_path(pattern)
    flags = re.IGNORECASE if os.name == "nt" else 0
    parts: list[str] = ["^"]
    i = 0
    n = len(pat)
    while i < n:
        if pat[i : i + 3] == "**/":
            parts.append("(?:.+/)?")
            i += 3
        elif pat[i : i + 2] == "**":
            parts.append(".*")
            i += 2
        elif pat[i] == "*":
            parts.append("[^/]*")
            i += 1
        elif pat[i] == "?":
            parts.append("[^/]")
            i += 1
        else:
            parts.append(re.escape(pat[i]))
            i += 1
    parts.append("$")
    return re.match("".join(parts), rel, flags=flags) is not None


def match_any_glob(rel_path: str, globs: list[str]) -> bool:
    return any(glob_match(rel_path, g) for g in globs)


def run_git(args: list[str], root: Path) -> tuple[int, str, str]:
    cmd = ["git", "-c", "core.quotepath=false", *args]
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", "git não encontrado no PATH."


def has_git_head(root: Path) -> bool:
    rc, _, _ = run_git(["rev-parse", "--verify", "HEAD"], root)
    return rc == 0


def git_status_porcelain(root: Path) -> list[tuple[str, str]]:
    rc, out, err = run_git(["-c", "core.quotepath=false", "status", "--porcelain", "-uall"], root)
    if rc != 0:
        raise RuntimeError(f"git status falhou: {err.strip()}")
    entries: list[tuple[str, str]] = []
    for raw in out.splitlines():
        if len(raw) < 4:
            continue
        xy = raw[:2]
        path_part = raw[3:].rstrip("\r\n")
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        if path_part.startswith('"') and path_part.endswith('"'):
            path_part = path_part[1:-1]
        entries.append((xy, normalize_path(path_part)))
    return entries


def default_state() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "active_story": "",
        "phase": "idle",
        "story_sha256": "",
        "visao_sha256": "",
        "arquitetura_sha256": "",
        "approved_files": [],
        "approved_at": "",
        "build_fingerprint": "",
        "review_attempts": 0,
        "last_review_reason": "",
        "last_commit": "",
        "active_fix": None,
    }


def load_state(root: Path) -> dict[str, Any]:
    path = root / STATE_PATH
    if not path.exists():
        return default_state()
    data = json.loads(read_text_norm(path))
    merged = default_state()
    merged.update(data)
    return merged


def save_state(root: Path, state: dict[str, Any]) -> None:
    write_json_atomic(root / STATE_PATH, state)


def parse_arch_config(root: Path) -> dict[str, Any]:
    arq = root / ARQ_PATH
    if not arq.exists():
        raise FileNotFoundError(f"Arquivo obrigatório ausente: {ARQ_PATH}")
    text = read_text_norm(arq)
    match = re.search(r"```json\s+sdd-runtime\s*\n(.*?)\n```", text, flags=re.DOTALL)
    if not match:
        raise ValueError(f"Bloco '```json sdd-runtime' não encontrado em {ARQ_PATH}")
    cfg = json.loads(match.group(1))
    required = {
        "project_type": str,
        "interface_visual": bool,
        "routing_mode": str,
        "route_files": list,
        "test_files": list,
        "migration_globs": list,
        "test_cmd_story": list,
        "test_cmd_full": list,
    }
    for key, expected_type in required.items():
        if key not in cfg or not isinstance(cfg[key], expected_type):
            raise ValueError(f"Chave inválida ou ausente em sdd-runtime: '{key}'")
    if cfg["routing_mode"] not in {"explicit", "file_based"}:
        raise ValueError("sdd-runtime.routing_mode deve ser 'explicit' ou 'file_based'")
    if not cfg["test_cmd_full"]:
        raise ValueError("sdd-runtime.test_cmd_full não pode ser vazio")
    lang = cfg.get("language", DEFAULT_LANGUAGE)
    if not isinstance(lang, str) or not lang.strip():
        raise ValueError("sdd-runtime.language deve ser uma string não vazia (ex.: 'pt-BR')")
    cfg["language"] = lang.strip()

    lint_cmd = cfg.get("lint_cmd", [])
    if not isinstance(lint_cmd, list) or not all(isinstance(x, str) for x in lint_cmd):
        raise ValueError("sdd-runtime.lint_cmd deve ser uma lista de strings (ex.: ['ruff', 'check'])")
    cfg["lint_cmd"] = lint_cmd

    raw_exts = cfg.get("lint_extensions", [])
    if not isinstance(raw_exts, list) or not all(isinstance(x, str) and x.strip() for x in raw_exts):
        raise ValueError("sdd-runtime.lint_extensions deve ser uma lista de extensões (ex.: ['.py'])")
    cfg["lint_extensions"] = [
        (x.strip().lower() if x.strip().startswith(".") else "." + x.strip().lower())
        for x in raw_exts
    ]

    max_lines = cfg.get("max_file_lines", 400)
    if isinstance(max_lines, bool) or not isinstance(max_lines, int) or max_lines < 0:
        raise ValueError("sdd-runtime.max_file_lines deve ser um inteiro >= 0")
    cfg["max_file_lines"] = max_lines

    raw_models = cfg.get("agent_models", {})
    if not isinstance(raw_models, dict):
        raise ValueError("sdd-runtime.agent_models deve ser um objeto JSON {'builder': '...', 'auditor': '...'}")
    builder_m = raw_models.get("builder", "")
    auditor_m = raw_models.get("auditor", "")
    if not isinstance(builder_m, str) or not isinstance(auditor_m, str):
        raise ValueError("sdd-runtime.agent_models.builder e auditor devem ser strings")
    for role_name, mval in (("builder", builder_m), ("auditor", auditor_m)):
        if any(ch in mval for ch in ("\n", "\r", '"', "'")):
            raise ValueError(f"sdd-runtime.agent_models.{role_name} contém caracteres inválidos para YAML")
    cfg["agent_models"] = {"builder": builder_m.strip(), "auditor": auditor_m.strip()}

    smoke_cmd = cfg.get("smoke_cmd", [])
    if not isinstance(smoke_cmd, list) or not all(isinstance(x, str) for x in smoke_cmd):
        raise ValueError("sdd-runtime.smoke_cmd deve ser uma lista de strings (ex.: ['python', 'scripts/sdd_smoke.py'])")
    cfg["smoke_cmd"] = smoke_cmd

    smoke_base_url = cfg.get("smoke_base_url", "")
    if not isinstance(smoke_base_url, str):
        raise ValueError("sdd-runtime.smoke_base_url deve ser uma string (ex.: 'http://127.0.0.1:8000')")
    smoke_base_url = smoke_base_url.strip().rstrip("/")
    if smoke_base_url:
        parsed_u = urlparse(smoke_base_url)
        if parsed_u.scheme not in {"http", "https"} or not parsed_u.hostname:
            raise ValueError("sdd-runtime.smoke_base_url deve usar esquema http:// ou https:// com host válido")
    cfg["smoke_base_url"] = smoke_base_url

    smoke_timeout = cfg.get("smoke_timeout_sec", 60)
    if isinstance(smoke_timeout, bool) or not isinstance(smoke_timeout, int) or smoke_timeout <= 0:
        raise ValueError("sdd-runtime.smoke_timeout_sec deve ser um inteiro > 0")
    cfg["smoke_timeout_sec"] = smoke_timeout

    smoke_on = cfg.get("smoke_on", "build")
    if not isinstance(smoke_on, str) or smoke_on.strip().lower() not in {"build", "finalize", "both"}:
        raise ValueError("sdd-runtime.smoke_on deve ser 'build', 'finalize' ou 'both'")
    cfg["smoke_on"] = smoke_on.strip().lower()

    smoke_default_routes = cfg.get("smoke_default_routes", [])
    if not isinstance(smoke_default_routes, list) or not all(isinstance(x, str) and x.strip() for x in smoke_default_routes):
        raise ValueError("sdd-runtime.smoke_default_routes deve ser uma lista de caminhos (ex.: ['/', '/chamados/'])")
    cfg["smoke_default_routes"] = [
        (r.strip() if r.strip().startswith("/") else "/" + r.strip())
        for r in smoke_default_routes
    ]
    return cfg


def extract_numbered_section(text: str, sec_num: int) -> str:
    m = re.search(
        rf"^##\s+{sec_num}\.\s+.*?\n(.*?)(?=^##\s+|\Z)",
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    return m.group(1) if m else ""


def parse_surface_contract(story_text: str) -> list[dict[str, Any]]:
    block = extract_numbered_section(story_text, 3)
    if not block:
        return []
    rows: list[dict[str, Any]] = []
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [c.strip().strip("`") for c in stripped.strip("|").split("|")]
        if len(cells) < 6:
            continue
        first_low = cells[0].lower()
        if any(first_low.startswith(pref) for pref in HEADER_PREFIXES_MULTILANG):
            continue
        if all(set(c) <= set(":- ") for c in cells):
            continue
        raw_action = cells[0].upper()
        raw_kind = cells[1].upper()
        entry_val = cells[4].strip()
        rows.append(
            {
                "action": ACTION_ALIASES.get(raw_action, raw_action),
                "kind": TYPE_ALIASES.get(raw_kind, raw_kind),
                "identifier": cells[2],
                "target_file": normalize_path(cells[3]),
                "entry_file": entry_val.upper() if entry_val.upper() in RESERVED_ENTRIES else normalize_path(entry_val),
                "anchor": cells[5],
            }
        )
    return rows


def parse_story_acs(story_text: str) -> list[str]:
    block = extract_numbered_section(story_text, 4)
    if not block:
        return []
    found = re.findall(r"\b(AC-(?:\d{2}|AUTH))\b", block)
    seen: list[str] = []
    for item in found:
        if item not in seen:
            seen.append(item)
    return seen


def story_has_sec5_checkboxes(story_text: str) -> bool:
    block = extract_numbered_section(story_text, 5)
    if not block:
        return False
    return re.search(r"^\s*-\s*\[[ xX~]\]", block, flags=re.MULTILINE) is not None


def count_story_lines_excl_addenda(story_text: str) -> int:
    head = re.split(r"^##\s+(?:Adendos|Addenda|Anexos)\b", story_text, maxsplit=1, flags=re.MULTILINE | re.IGNORECASE)[0]
    return len(head.rstrip("\n").splitlines())


def count_design_lines_excl_sec4(design_text: str) -> int:
    stripped = re.sub(
        r"^##\s+4\.\s+.*?(?=^##\s+|\Z)",
        "",
        design_text,
        flags=re.MULTILINE | re.DOTALL,
    )
    return len(stripped.rstrip("\n").splitlines())


def extract_design_sec4(design_text: str) -> str:
    return extract_numbered_section(design_text, 4)


def parse_backlog(root: Path) -> list[dict[str, Any]]:
    path = root / REQUISITOS_PATH
    if not path.exists():
        return []
    items: list[dict[str, Any]] = []
    lines = read_text_norm(path).splitlines()
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith("|") or not stripped.endswith("|"):
            continue
        cells = [c.strip().strip("`") for c in stripped.strip("|").split("|")]
        if len(cells) < 5 or not re.match(r"^\[[ ~xX]\]$", cells[0]):
            continue
        deps_raw = cells[4].strip()
        deps = []
        if deps_raw and deps_raw.lower() not in {"-", "—", "nenhuma", "n/a", "none", "ninguna"}:
            deps = [d.strip().strip("`") for d in re.split(r"[,;]", deps_raw) if d.strip()]
        items.append(
            {
                "status": cells[0].lower(),
                "id": cells[1],
                "title": cells[2],
                "priority": cells[3],
                "depends_on": deps,
                "line_idx": idx,
            }
        )
    return items


def update_backlog_status(root: Path, story_id: str, new_status: str) -> str:
    path = root / REQUISITOS_PATH
    original = read_text_norm(path)
    lines = original.splitlines()
    updated = False
    for idx, line in enumerate(lines):
        if re.search(rf"\|\s*`?{re.escape(story_id)}`?\s*\|", line):
            new_line = re.sub(r"(\|\s*`?)\[[ ~xX]\](`?\s*\|)", rf"\g<1>{new_status}\g<2>", line, count=1)
            if new_line != line:
                lines[idx] = new_line
                updated = True
                break
            if re.search(rf"\|\s*`?{re.escape(new_status)}`?\s*\|", line):
                updated = True
                break
    if not updated:
        raise ValueError(f"Story '{story_id}' não encontrada em {REQUISITOS_PATH}")
    write_utf8_nobom(path, "\n".join(lines) + "\n")
    return original



PRIORITY_ALIASES = {
    "critica": "Crítica",
    "crítica": "Crítica",
    "critical": "Crítica",
    "p0": "Crítica",
    "alta": "Alta",
    "high": "Alta",
    "p1": "Alta",
    "media": "Média",
    "média": "Média",
    "medium": "Média",
    "p2": "Média",
    "baixa": "Baixa",
    "baja": "Baixa",
    "low": "Baixa",
    "p3": "Baixa",
}

EMPTY_DEP_TOKENS = {"", "-", "—", "nenhuma", "n/a", "none", "ninguna"}


def next_backlog_story_id(root: Path, existing_items: list[dict[str, Any]] | None = None) -> str:
    items = existing_items if existing_items is not None else parse_backlog(root)
    max_num = 0
    for it in items:
        m = re.match(r"^US-(\d+)$", it["id"].strip().upper())
        if m:
            max_num = max(max_num, int(m.group(1)))
    stories_dir = root / STORIES_DIR
    if stories_dir.is_dir():
        for sp in stories_dir.glob("US-*.md"):
            m = re.match(r"^US-(\d+)$", sp.stem.upper())
            if m:
                max_num = max(max_num, int(m.group(1)))
    next_num = max_num + 1
    return f"US-{next_num:03d}"


def add_backlog_story(
    root: Path,
    title: str,
    priority: str = "Alta",
    depends: list[str] | None = None,
    story_id: str | None = None,
) -> dict[str, Any]:
    path = root / REQUISITOS_PATH
    if not path.is_file():
        raise FileNotFoundError(
            f"MISSING_REQUISITOS: {REQUISITOS_PATH} não encontrado. Execute /sdd-init ou /sdd-discovery primeiro."
        )

    title_clean = " ".join(title.replace("|", "-").strip().strip("`").split())
    if not title_clean or set(title_clean) <= {"-", "—"}:
        raise ValueError("INVALID_STORY_TITLE: informe uma descrição objetiva para a fatia.")
    if re.match(r"^US-\d+$", title_clean, flags=re.IGNORECASE):
        raise ValueError(
            f"INVALID_STORY_TITLE: '{title_clean}' parece um ID de story, não uma descrição. "
            "Informe o objetivo da fatia em 1 linha."
        )
    if len(title_clean) > 200:
        raise ValueError(f"STORY_TITLE_TOO_LONG: título tem {len(title_clean)} caracteres (máx. 200).")

    prio_key = priority.strip().lower()
    if prio_key not in PRIORITY_ALIASES:
        raise ValueError(
            f"INVALID_PRIORITY: '{priority}' inválida. Use Crítica, Alta, Média ou Baixa."
        )
    prio_norm = PRIORITY_ALIASES[prio_key]

    items = parse_backlog(root)
    existing_ids = {it["id"].upper() for it in items}

    for it in items:
        if it["status"] in {"[ ]", "[~]"} and it["title"].strip().lower() == title_clean.lower():
            raise ValueError(
                f"DUPLICATE_STORY_TITLE: já existe fatia pendente/ativa com esse título ({it['id']})."
            )

    if story_id:
        sid = story_id.strip().upper()
        if not re.match(r"^US-\d{3,}$", sid):
            raise ValueError(f"INVALID_STORY_ID: '{story_id}' deve seguir o formato US-XXX (ex.: US-004).")
        if sid in existing_ids:
            raise ValueError(f"DUPLICATE_STORY_ID: '{sid}' já existe em {REQUISITOS_PATH}.")
        if (root / STORIES_DIR / f"{sid}.md").is_file():
            raise ValueError(f"STORY_FILE_EXISTS: {STORIES_DIR}/{sid}.md já existe no repositório.")
    else:
        sid = next_backlog_story_id(root, items)

    deps_clean: list[str] = []
    for raw_dep in (depends or []):
        for part in re.split(r"[,;]", raw_dep):
            tok = part.strip().strip("`")
            if tok.lower() in EMPTY_DEP_TOKENS:
                continue
            dep_id = tok.upper()
            if dep_id == sid:
                raise ValueError(f"SELF_DEPENDENCY: '{sid}' não pode depender de si mesma.")
            if dep_id not in existing_ids:
                raise ValueError(f"UNKNOWN_DEPENDENCY: dependência '{dep_id}' não existe em {REQUISITOS_PATH}.")
            if dep_id not in deps_clean:
                deps_clean.append(dep_id)

    deps_cell = ", ".join(f"`{d}`" for d in deps_clean) if deps_clean else "—"
    new_row = f"| `[ ]` | `{sid}` | {title_clean} | {prio_norm} | {deps_cell} |"

    original = read_text_norm(path)
    lines = original.splitlines()

    if items:
        insert_idx = items[-1]["line_idx"] + 1
    else:
        sep_idx = None
        for idx, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("|") and stripped.endswith("|"):
                cells = [c.strip() for c in stripped.strip("|").split("|")]
                if len(cells) >= 5 and all(c and set(c) <= set(":- ") and "-" in c for c in cells):
                    sep_idx = idx
                    break
        if sep_idx is None:
            raise ValueError(
                f"MALFORMED_BACKLOG: tabela Markdown de 5 colunas não encontrada em {REQUISITOS_PATH}."
            )
        insert_idx = sep_idx + 1

    lines.insert(insert_idx, new_row)
    write_utf8_nobom(path, "\n".join(lines) + "\n")

    return {
        "id": sid,
        "title": title_clean,
        "priority": prio_norm,
        "depends_on": deps_clean,
        "row": new_row,
    }


def strip_comments(text: str, ext: str) -> str:
    ext = ext.lower()
    if ext in {".html", ".htm", ".xml", ".vue"}:
        return re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    if ext == ".py":
        try:
            out: list[str] = []
            prev_end = (1, 0)
            for tok in tokenize.generate_tokens(io.StringIO(text).readline):
                if tok.type == tokenize.COMMENT:
                    continue
                srow, scol = tok.start
                if srow > prev_end[0]:
                    out.append("\n" * (srow - prev_end[0]))
                    out.append(" " * scol)
                elif scol > prev_end[1]:
                    out.append(" " * (scol - prev_end[1]))
                out.append(tok.string)
                prev_end = tok.end
            return "".join(out)
        except tokenize.TokenError:
            return re.sub(r"(?m)^\s*#.*$", "", text)
    if ext in {".js", ".ts", ".jsx", ".tsx", ".css", ".scss", ".go", ".java"}:
        no_block = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
        return re.sub(r"(?<!:)//[^\n]*", "", no_block)
    return text


def anchor_matches(content: str, anchor: str, ext: str = "") -> bool:
    clean = strip_comments(content, ext) if ext else content
    attr = re.match(r'^([\w:-]+)\s*=\s*["\'](.+)["\']$', anchor.strip())
    if attr:
        key, val = re.escape(attr.group(1)), re.escape(attr.group(2))
        return re.search(rf'{key}\s*=\s*["\']{val}["\']', clean) is not None
    esc = re.escape(anchor.strip())
    return re.search(rf"(?<![\w:-]){esc}(?![\w:-])", clean) is not None


def backend_route_matches(content: str, anchor: str, ext: str = "") -> bool:
    if anchor_matches(content, anchor, ext):
        return True
    if ":" in anchor:
        ns, name = anchor.split(":", 1)
        return anchor_matches(content, ns, ext) and anchor_matches(content, name, ext)
    return False


def resolve_venv_command(cmd_list: list[str], root: Path) -> list[str]:
    if not cmd_list:
        return cmd_list
    exe = cmd_list[0]
    venv_dirs = [root / ".venv", root / "venv"]
    for vdir in venv_dirs:
        if os.name == "nt":
            scripts = vdir / "Scripts"
            for suffix in ("", ".exe", ".cmd", ".bat"):
                cand = scripts / f"{exe}{suffix}"
                if cand.is_file():
                    return [str(cand), *cmd_list[1:]]
        else:
            cand = vdir / "bin" / exe
            if cand.is_file():
                return [str(cand), *cmd_list[1:]]
    if exe in {"python", "python3"}:
        return [sys.executable, *cmd_list[1:]]
    node_bin = root / "node_modules" / ".bin"
    if node_bin.is_dir():
        suffixes = (".cmd", ".exe", "") if os.name == "nt" else ("",)
        for suffix in suffixes:
            cand = node_bin / f"{exe}{suffix}"
            if cand.is_file():
                return [str(cand), *cmd_list[1:]]
    which_bin = shutil.which(exe)
    if which_bin:
        return [which_bin, *cmd_list[1:]]
    return list(cmd_list)


def iter_repo_files(root: Path) -> list[Path]:
    result: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d.lower() not in IGNORE_DIRS_LOWER]
        base = Path(dirpath)
        for fname in filenames:
            result.append(base / fname)
    return result

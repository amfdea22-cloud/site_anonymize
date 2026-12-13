#!/usr/bin/env python3
"""Máquina de Estados e Portão Determinístico do SDD Orchestrator v7.3.1."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from _sdd_common import (
    ARQ_PATH,
    BOOTSTRAP_EXEMPT_FILES,
    BOOTSTRAP_EXEMPT_PREFIXES,
    CODE_MAP_PATH,
    DESIGN_PATH,
    DESIGN_PROTOTYPES_DIR,
    ENGINE_DIR,
    LESSONS_PATH,
    REQUISITOS_PATH,
    RESERVED_ENTRIES,
    STATE_PATH,
    STORIES_DIR,
    VALID_ACTIONS,
    VALID_TYPES,
    VISAO_PATH,
    add_backlog_story,
    anchor_matches,
    backend_route_matches,
    count_design_lines_excl_sec4,
    count_story_lines_excl_addenda,
    default_state,
    extract_design_sec4,
    find_project_root,
    git_status_porcelain,
    has_git_head,
    is_framework_managed_path,
    is_ephemeral_managed_path,
    is_layer1_managed_path,
    iter_repo_files,
    load_state,
    match_any_glob,
    normalize_path,
    parse_arch_config,
    parse_backlog,
    parse_story_acs,
    parse_surface_contract,
    path_key,
    read_text_norm,
    resolve_venv_command,
    run_git,
    save_state,
    sha256_file,
    story_has_sec5_checkboxes,
    update_backlog_status,
    utc_now,
    write_json_atomic,
    write_utf8_nobom,
)
from discovery import build_code_map
from _sdd_harness import (
    add_lesson,
    check_file_bloat_warnings,
    check_model_diversity,
    check_self_mock_warnings,
    check_smoke_config,
    check_test_tautologies,
    compute_stats,
    extract_codes,
    record_telemetry,
    run_diff_linter,
    run_smoke_check,
    should_run_smoke,
    select_scoped_lessons,
    sync_project_agents,
)

SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{30,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]
ASSERTION_RE = re.compile(r"\b(assert\w*|expect|should|status_code|assertContains|assertRedirects|assertEqual)\b")
DEBUG_PRINT_RE = re.compile(r"\b(?:print\s*\(|console\.log\s*\()")
BARE_EXCEPT_PASS_RE = re.compile(r"except\b[^:\n]*:\s*(?:\n\s*|\s+)pass\b")
DEBUG_TRUE_RE = re.compile(r"^\s*DEBUG\s*=\s*True\b")


def story_file(root: Path, story_id: str) -> Path:
    return root / STORIES_DIR / f"{story_id}.md"


def emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    status = "PASS" if payload.get("ok") else "FAIL"
    print(f"[eval_gate:{payload.get('command')}] {status}")
    for err in payload.get("errors", []):
        print(f"  ERROR: {err}")
    for warn in payload.get("warnings", []):
        print(f"  WARN:  {warn}")
    for key in ("phase", "story", "language", "commit", "message"):
        if payload.get(key):
            print(f"  {key}: {payload[key]}")
    if payload.get("scoped_lessons"):
        print("  Lições aplicáveis (Memória Episódica):")
        for les in payload["scoped_lessons"]:
            print(f"    - [{les['scope']}] {les['rule']}")


def validate_doc_caps(root: Path, story_id: str | None, cfg: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    visao = root / VISAO_PATH
    if visao.exists() and len(read_text_norm(visao).splitlines()) > 80:
        errors.append(f"DOC_CAP: {VISAO_PATH} ultrapassou o teto de 80 linhas.")
    arq = root / ARQ_PATH
    if arq.exists() and len(read_text_norm(arq).splitlines()) > 120:
        errors.append(f"DOC_CAP: {ARQ_PATH} ultrapassou o teto de 120 linhas.")
    if cfg.get("interface_visual"):
        design = root / DESIGN_PATH
        if not design.exists():
            errors.append(f"MISSING_DESIGN: interface_visual=true exige /{DESIGN_PATH} na raiz.")
        elif count_design_lines_excl_sec4(read_text_norm(design)) > 90:
            errors.append(f"DOC_CAP: {DESIGN_PATH} (excl. Seção 4) ultrapassou 90 linhas.")
    if story_id:
        spath = story_file(root, story_id)
        if not spath.exists():
            errors.append(f"MISSING_STORY: {STORIES_DIR}/{story_id}.md não encontrado.")
        else:
            stext = read_text_norm(spath)
            if count_story_lines_excl_addenda(stext) > 80:
                errors.append(f"DOC_CAP: {story_id}.md ultrapassou 80 linhas (excluindo ## Adendos).")
            if story_has_sec5_checkboxes(stext):
                errors.append(f"MUTABLE_DOD: Seção 5 de {story_id}.md não pode conter checkboxes '[ ]'/'[x]'.")
    return errors


def validate_story_structure(story_id: str, story_text: str) -> tuple[list[str], list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    rows = parse_surface_contract(story_text)
    if not rows:
        errors.append(f"EMPTY_SURFACE: {story_id}.md precisa de ao menos 1 linha no Contrato de Superfície.")
    new_routes = 0
    for idx, row in enumerate(rows, start=1):
        if row["action"] not in VALID_ACTIONS:
            errors.append(f"INVALID_ACTION: linha {idx} do contrato usa ação inválida '{row['action']}'.")
        if row["kind"] not in VALID_TYPES:
            errors.append(f"INVALID_TYPE: linha {idx} do contrato usa tipo inválido '{row['kind']}'.")
        if not row["anchor"]:
            errors.append(f"EMPTY_ANCHOR: linha {idx} do contrato sem Âncora Verificável.")
        if row["kind"] == "ROTA" and row["action"] == "CRIAR":
            new_routes += 1
        if row["kind"] == "MENU" and row["entry_file"] != "LAYOUT":
            errors.append(f"INVALID_MENU_ENTRY: linha {idx} (MENU) deve usar Arquivo de Entrada = LAYOUT.")
        if row["entry_file"] == "ROOT" and story_id != "US-000":
            errors.append(f"INVALID_ROOT_ENTRY: linha {idx} usa ROOT fora da US-000.")
        if row["target_file"] and is_ephemeral_managed_path(row["target_file"]):
            errors.append(
                f"INVALID_TARGET_PATH: linha {idx} aponta para caminho local/protótipo '{row['target_file']}' "
                "(protótipos em design-prototypes/ são somente referência de estilo)."
            )
        if row["entry_file"] not in RESERVED_ENTRIES and is_ephemeral_managed_path(row["entry_file"]):
            errors.append(
                f"INVALID_ENTRY_PATH: linha {idx} aponta para caminho local/protótipo '{row['entry_file']}'."
            )
    if story_id != "US-000" and new_routes > 2:
        errors.append(f"STORY_BUDGET: {story_id} declara {new_routes} novas ROTAs (máx. 2).")

    acs = parse_story_acs(story_text)
    non_auth = [a for a in acs if a != "AC-AUTH"]
    if not non_auth:
        errors.append(f"EMPTY_AC: {story_id}.md precisa de ao menos 1 critério AC-01.")
    if len(non_auth) > 5:
        errors.append(f"STORY_BUDGET: {story_id} declara {len(non_auth)} critérios AC (máx. 5 + AC-AUTH).")
    return errors, rows, acs


def validate_surface_code(root: Path, rows: list[dict[str, Any]], cfg: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    repo_files = iter_repo_files(root)
    backend_routes = [
        f for f in repo_files
        if match_any_glob(normalize_path(str(f.relative_to(root))), cfg["route_files"])
    ]
    design_sec4 = extract_design_sec4(read_text_norm(root / DESIGN_PATH)) if (root / DESIGN_PATH).exists() else ""

    for row in rows:
        act, kind = row["action"], row["kind"]
        target = root / row["target_file"]
        entry_raw = row["entry_file"]
        anchor = row["anchor"]

        if act in {"CRIAR", "ALTERAR"}:
            if not target.is_file():
                errors.append(f"MISSING_TARGET: {kind} '{row['identifier']}' exige arquivo '{row['target_file']}'.")
                continue

            if kind == "MENU":
                if not anchor_matches(read_text_norm(target), anchor, target.suffix):
                    errors.append(f"ORPHAN_MENU: âncora '{anchor}' ausente em '{row['target_file']}'.")
                if cfg.get("interface_visual") and not anchor_matches(design_sec4, anchor):
                    errors.append(f"DESIGN_MENU_DRIFT: âncora '{anchor}' ausente na Seção 4 de {DESIGN_PATH}.")
            elif kind == "COMPONENTE":
                if not anchor_matches(read_text_norm(target), anchor, target.suffix):
                    errors.append(f"MISSING_COMPONENT: âncora '{anchor}' ausente em '{row['target_file']}'.")
                if entry_raw not in RESERVED_ENTRIES and path_key(entry_raw) != path_key(row["target_file"]):
                    epath = root / entry_raw
                    if not epath.is_file() or not anchor_matches(read_text_norm(epath), anchor, epath.suffix):
                        errors.append(f"ORPHAN_COMPONENT: âncora '{anchor}' ausente em '{entry_raw}'.")
            elif kind == "ROTA":
                if entry_raw != "ROOT":
                    epath = root / entry_raw
                    if not epath.is_file():
                        errors.append(f"MISSING_ENTRY: arquivo de entrada '{entry_raw}' não existe.")
                    elif not anchor_matches(read_text_norm(epath), anchor, epath.suffix):
                        errors.append(f"ORPHAN_ROUTE: ponto de entrada '{entry_raw}' não referencia '{anchor}'.")
                if cfg["routing_mode"] == "explicit":
                    if not any(backend_route_matches(read_text_norm(rf), anchor, rf.suffix) for rf in backend_routes):
                        errors.append(f"UNREGISTERED_ROUTE: rota '{anchor}' não encontrada em route_files {cfg['route_files']}.")
            elif kind == "API":
                if cfg["routing_mode"] == "explicit":
                    if not any(backend_route_matches(read_text_norm(rf), anchor, rf.suffix) for rf in backend_routes):
                        errors.append(f"UNREGISTERED_API: endpoint '{anchor}' não encontrado em route_files.")
                if entry_raw not in RESERVED_ENTRIES:
                    epath = root / entry_raw
                    if not epath.is_file() or not anchor_matches(read_text_norm(epath), anchor, epath.suffix):
                        errors.append(f"ORPHAN_API: '{entry_raw}' não referencia '{anchor}'.")
            elif kind in {"CLI", "JOB"}:
                epath = root / entry_raw
                if not epath.is_file() or not anchor_matches(read_text_norm(epath), anchor, epath.suffix):
                    errors.append(f"UNREGISTERED_{kind}: âncora '{anchor}' ausente em '{entry_raw}'.")

        elif act == "REMOVER":
            check_path = target if kind in {"MENU", "COMPONENTE"} else (None if entry_raw in RESERVED_ENTRIES else root / entry_raw)
            if check_path and check_path.is_file() and anchor_matches(read_text_norm(check_path), anchor, check_path.suffix):
                errors.append(f"LEFTOVER_ANCHOR: ação REMOVER mas '{anchor}' ainda existe em '{normalize_path(str(check_path.relative_to(root)))}'.")

    return errors


def validate_bdd_traceability(root: Path, acs: list[str], cfg: dict[str, Any]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    test_files = [
        f for f in iter_repo_files(root)
        if match_any_glob(normalize_path(str(f.relative_to(root))), cfg["test_files"])
    ]
    contents = [(normalize_path(str(f.relative_to(root))), read_text_norm(f)) for f in test_files]

    for ac in acs:
        found_in = None
        has_assert = False
        pat = re.compile(rf"\b{re.escape(ac)}\b")
        for rel, text in contents:
            m = pat.search(text)
            if m:
                found_in = rel
                window = text[m.start() : m.start() + 1200]
                if ASSERTION_RE.search(window):
                    has_assert = True
                    break
        if not found_in:
            errors.append(f"MISSING_TEST_AC: critério '{ac}' não referenciado em nenhum arquivo de teste.")
        elif not has_assert:
            warnings.append(f"WARN_CHECK_ASSERTION: '{ac}' encontrado em '{found_in}', mas sem padrão óbvio de asserção próximo — Auditor deve inspecionar.")
    return errors, warnings


def check_spec_integrity(root: Path, state: dict[str, Any], story_id: str) -> list[str]:
    errors: list[str] = []
    spath = story_file(root, story_id)
    if not spath.exists() or sha256_file(spath) != state.get("story_sha256"):
        errors.append(f"SPEC_TAMPERED: {STORIES_DIR}/{story_id}.md foi alterado após lock-story.")
    vpath = root / VISAO_PATH
    if state.get("visao_sha256") and (not vpath.exists() or sha256_file(vpath) != state.get("visao_sha256")):
        errors.append(f"VISAO_TAMPERED: {VISAO_PATH} foi alterado durante o build.")
    apath = root / ARQ_PATH
    if story_id != "US-000" and state.get("arquitetura_sha256"):
        if not apath.exists() or sha256_file(apath) != state.get("arquitetura_sha256"):
            errors.append(f"ARQ_TAMPERED: {ARQ_PATH} foi alterado durante o build.")
    return errors


def check_scope_and_migrations(
    root: Path,
    state: dict[str, Any],
    story_id: str,
    cfg: dict[str, Any],
) -> tuple[list[str], list[str], list[str]]:
    errors: list[str] = []
    dirty_entries = git_status_porcelain(root)
    approved_keys = {path_key(p) for p in state.get("approved_files", [])}
    lessons_key = path_key(LESSONS_PATH)
    active_story_key = path_key(f"{STORIES_DIR}/{story_id}.md")
    visao_key = path_key(VISAO_PATH)
    no_head_bootstrap = story_id == "US-000" and not has_git_head(root)

    new_migrations: list[str] = []
    extra_files: list[str] = []
    changed_test_files: list[str] = []

    arq_key = path_key(ARQ_PATH)
    for xy, rel in dirty_entries:
        k = path_key(rel)
        if is_layer1_managed_path(rel) or k == lessons_key or k == active_story_key or k == visao_key:
            continue
        if story_id == "US-000" and k == arq_key:
            continue
        if no_head_bootstrap and (
            k in {path_key(f) for f in BOOTSTRAP_EXEMPT_FILES}
            or any(rel.startswith(pref) for pref in BOOTSTRAP_EXEMPT_PREFIXES)
        ):
            continue

        if match_any_glob(rel, cfg["migration_globs"]):
            if "?" in xy or "A" in xy:
                new_migrations.append(rel)
                continue
            errors.append(f"IMMUTABLE_MIGRATION_EDITED: migração rastreada '{rel}' não pode ser editada ou removida.")
            continue

        if match_any_glob(rel, cfg["test_files"]):
            changed_test_files.append(rel)

        if k not in approved_keys:
            extra_files.append(rel)

    if extra_files:
        errors.append(
            "SCOPE_DRIFT: arquivos fora do Manifesto aprovado: "
            + ", ".join(sorted(extra_files))
            + " (use approve-files --human-confirmed --delta --files ...)"
        )
    return errors, new_migrations, changed_test_files


def file_digest(root: Path, rel: str) -> str:
    fpath = root / rel
    if not fpath.is_file():
        return "MISSING"
    try:
        return sha256_file(fpath)
    except Exception:
        return hashlib.sha256(fpath.read_bytes()).hexdigest()


def compute_worktree_fingerprint(root: Path, story_id: str) -> str:
    lessons_k = path_key(LESSONS_PATH)
    h = hashlib.sha256()
    for xy, rel in sorted(git_status_porcelain(root)):
        if is_layer1_managed_path(rel) or path_key(rel) == lessons_k:
            continue
        h.update(f"{xy}:{rel}:{file_digest(root, rel)}\n".encode("utf-8"))
    h.update(f"story:{story_id}\n".encode("utf-8"))
    return h.hexdigest()


HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def collect_added_diff(root: Path) -> tuple[dict[str, list[str]], dict[str, set[int]]]:
    """Retorna (linhas_adicionadas_por_arquivo, numeros_de_linha_adicionados_por_arquivo)."""
    added_by_file: dict[str, list[str]] = {}
    linenos_by_file: dict[str, set[int]] = {}

    if has_git_head(root):
        rc, diff_out, _ = run_git(["-c", "core.quotepath=false", "diff", "-U0", "HEAD"], root)
        if rc == 0:
            cur_file = ""
            cur_lineno = 0
            for line in diff_out.splitlines():
                if line.startswith("+++ b/"):
                    cand_file = normalize_path(line[6:])
                    cur_file = "" if is_layer1_managed_path(cand_file) else cand_file
                elif line.startswith("@@ "):
                    hm = HUNK_RE.match(line)
                    if hm:
                        cur_lineno = int(hm.group(1))
                elif line.startswith("+") and not line.startswith("+++") and cur_file:
                    added_by_file.setdefault(cur_file, []).append(line[1:])
                    if cur_lineno > 0:
                        linenos_by_file.setdefault(cur_file, set()).add(cur_lineno)
                        cur_lineno += 1

    for xy, rel in git_status_porcelain(root):
        if is_layer1_managed_path(rel):
            continue
        if "?" in xy and (root / rel).is_file():
            try:
                flines = read_text_norm(root / rel).splitlines()
                added_by_file[rel] = flines
                linenos_by_file[rel] = set(range(1, len(flines) + 1))
            except Exception:
                pass
    return added_by_file, linenos_by_file


def check_static_hygiene(
    root: Path,
    cfg: dict[str, Any],
    target_files: list[str] | None = None,
    added_by_file: dict[str, list[str]] | None = None,
) -> list[str]:
    errors: list[str] = []
    if added_by_file is None:
        added_by_file, _ = collect_added_diff(root)

    allowed_keys = {path_key(f) for f in target_files} if target_files is not None else None
    is_cli = cfg.get("project_type") == "cli"

    for rel, lines in added_by_file.items():
        if allowed_keys is not None and path_key(rel) not in allowed_keys:
            continue
        if rel.startswith(ENGINE_DIR + "/") or is_layer1_managed_path(rel) or rel.endswith(".md") or rel.endswith(".json"):
            continue
        is_test = match_any_glob(rel, cfg["test_files"])
        joined = "\n".join(lines)
        for pat in SECRET_PATTERNS:
            if pat.search(joined):
                errors.append(f"HYGIENE_SECRET: possível credencial real detectada em '{rel}'.")
        if BARE_EXCEPT_PASS_RE.search(joined):
            errors.append(f"HYGIENE_EXCEPT_PASS: bloco 'except: pass' vazio adicionado em '{rel}'.")
        for line in lines:
            if not is_test and DEBUG_TRUE_RE.search(line):
                errors.append(f"HYGIENE_DEBUG: 'DEBUG = True' adicionado em '{rel}'.")
            if not is_cli and not is_test and DEBUG_PRINT_RE.search(line):
                errors.append(f"HYGIENE_PRINT: sobra de debug (print/console.log) adicionada em '{rel}'.")
                break
    return errors


def build_story_test_cmd(cfg: dict[str, Any], changed_test_files: list[str]) -> list[str]:
    base = list(cfg.get("test_cmd_story") or cfg["test_cmd_full"])
    if not changed_test_files:
        return list(cfg["test_cmd_full"])
    is_django_manage = len(base) >= 3 and base[1].endswith("manage.py") and base[2] == "test"
    if is_django_manage:
        dotted = []
        for tf in changed_test_files:
            if tf.endswith(".py"):
                dotted.append(tf[:-3].replace("/", "."))
        return [*base, *dotted] if dotted else base
    return [*base, *changed_test_files]


def run_tests(root: Path, cmd_list: list[str]) -> tuple[bool, str]:
    resolved = resolve_venv_command(cmd_list, root)
    try:
        proc = subprocess.run(
            resolved,
            cwd=str(root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError:
        return False, f"Comando de testes não encontrado: {' '.join(resolved)}"
    out = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, out[-1500:]


def git_identity_ok(root: Path) -> bool:
    rc1, u, _ = run_git(["config", "user.name"], root)
    rc2, e, _ = run_git(["config", "user.email"], root)
    return rc1 == 0 and rc2 == 0 and bool(u.strip()) and bool(e.strip())


def find_uncommitted_framework_files(root: Path) -> list[str]:
    if not has_git_head(root):
        return []
    try:
        entries = git_status_porcelain(root)
    except Exception:
        return []
    return sorted(rel for _, rel in entries if is_framework_managed_path(rel))


# ---------- Subcomandos da FSM ----------

def cmd_init_state(root: Path, as_json: bool) -> int:
    spath = root / STATE_PATH
    if not spath.exists():
        save_state(root, default_state())
        msg = f"Estado inicial criado em {STATE_PATH}."
    else:
        msg = f"Estado já existente preservado em {STATE_PATH}."
    emit({"command": "init-state", "ok": True, "phase": load_state(root)["phase"], "message": msg}, as_json)
    return 0


def cmd_doctor(root: Path, as_json: bool) -> int:
    errors: list[str] = []
    warnings: list[str] = []
    if sys.version_info < (3, 10):
        errors.append(f"Python >= 3.10 obrigatório (atual: {sys.version.split()[0]}).")
    rc, _, _ = run_git(["rev-parse", "--is-inside-work-tree"], root)
    if rc == 127:
        errors.append("Git não encontrado no PATH.")
    elif rc != 0:
        errors.append("Diretório não é um repositório Git inicializado.")
    elif not git_identity_ok(root):
        errors.append("Git sem user.name ou user.email configurados.")
    if not (root / ENGINE_DIR / "SKILL.md").exists():
        errors.append(f"Motor ausente: {ENGINE_DIR}/SKILL.md.")
    active_lang = "pt-BR"
    agent_models: dict[str, str] = {"builder": "", "auditor": ""}
    try:
        cfg = parse_arch_config(root)
        active_lang = cfg["language"]
        agent_models = cfg.get("agent_models", agent_models)
        warnings.extend(check_model_diversity(cfg))
        warnings.extend(check_smoke_config(root, cfg))
        errors.extend(validate_doc_caps(root, None, cfg))
        resolved = resolve_venv_command(cfg["test_cmd_full"], root)
        if not resolved:
            errors.append("test_cmd_full vazio.")
    except Exception as exc:
        errors.append(f"Configuração de arquitetura inválida: {exc}")
    if not (root / STATE_PATH).exists():
        warnings.append(f"{STATE_PATH} ainda não existe (rode init-state).")
    fw_dirty = find_uncommitted_framework_files(root)
    if fw_dirty:
        warnings.append(
            f"FRAMEWORK_UPGRADE_UNCOMMITTED: {len(fw_dirty)} arquivo(s) do framework sem commit "
            f"({', '.join(fw_dirty[:5])}{'...' if len(fw_dirty) > 5 else ''}). "
            "Commite o upgrade do framework antes da próxima story."
        )
    proto_dir = root / DESIGN_PROTOTYPES_DIR
    if proto_dir.is_dir():
        proto_files = [p for p in proto_dir.rglob("*") if p.is_file()]
        if proto_files:
            gi_path = root / ".gitignore"
            gi_txt = read_text_norm(gi_path) if gi_path.is_file() else ""
            if not any(
                line.strip().lstrip("/").rstrip("/") in {DESIGN_PROTOTYPES_DIR, f"{DESIGN_PROTOTYPES_DIR}/*"}
                for line in gi_txt.splitlines()
                if not line.strip().startswith("#")
            ):
                warnings.append(
                    f"WARN_PROTOTYPES_UNIGNORED: pasta '{DESIGN_PROTOTYPES_DIR}/' contém {len(proto_files)} arquivo(s), "
                    f"mas não está listada em .gitignore. Adicione '{DESIGN_PROTOTYPES_DIR}/' ao .gitignore ou rode o upgrade."
                )
            if rc == 0:
                rc_ls, ls_out, _ = run_git(["-c", "core.quotepath=false", "ls-files", "--", DESIGN_PROTOTYPES_DIR], root)
                if rc_ls == 0:
                    tracked_protos = [
                        normalize_path(l) for l in ls_out.splitlines()
                        if l.strip() and path_key(normalize_path(l)).startswith(path_key(DESIGN_PROTOTYPES_DIR + "/"))
                    ]
                    if tracked_protos:
                        warnings.append(
                            f"WARN_PROTOTYPES_TRACKED: {len(tracked_protos)} arquivo(s) em '{DESIGN_PROTOTYPES_DIR}/' "
                            f"estão rastreados no Git. Remova do índice com `git rm -r --cached {DESIGN_PROTOTYPES_DIR}`."
                        )
    ok = not errors
    emit({"command": "doctor", "ok": ok, "language": active_lang, "agent_models": agent_models, "errors": errors, "warnings": warnings}, as_json)
    return 0 if ok else 1


def cmd_lock_story(root: Path, story_id: str, as_json: bool) -> int:
    state = load_state(root)
    errors: list[str] = []
    if state["phase"] != "idle":
        errors.append(f"FSM_BLOCK: phase atual é '{state['phase']}' (story '{state['active_story']}'). Exige 'idle'.")
        emit({"command": "lock-story", "ok": False, "errors": errors}, as_json)
        return 1

    if story_id != "US-000":
        fw_dirty = find_uncommitted_framework_files(root)
        if fw_dirty:
            errors.append(
                f"FRAMEWORK_UPGRADE_UNCOMMITTED: há {len(fw_dirty)} arquivo(s) do framework sem commit "
                f"({', '.join(fw_dirty[:5])}{'...' if len(fw_dirty) > 5 else ''}). "
                'Execute `git add AGENTS.md .gitignore .sdd/engine .opencode .claude .gemini .agent && git commit -m "chore(sdd): upgrade framework"` antes de iniciar a story.'
            )
    cfg = parse_arch_config(root)
    backlog = {item["id"]: item for item in parse_backlog(root)}
    if story_id not in backlog:
        errors.append(f"UNKNOWN_STORY: '{story_id}' não consta em {REQUISITOS_PATH}.")
    else:
        for dep in backlog[story_id]["depends_on"]:
            if dep not in backlog or backlog[dep]["status"] != "[x]":
                errors.append(f"UNMET_DEPENDENCY: '{story_id}' depende de '{dep}', que ainda não está [x].")

    errors.extend(validate_doc_caps(root, story_id, cfg))
    spath = story_file(root, story_id)
    if spath.exists():
        st_errors, _, _ = validate_story_structure(story_id, read_text_norm(spath))
        errors.extend(st_errors)

    if errors:
        emit({"command": "lock-story", "ok": False, "errors": errors}, as_json)
        return 1

    update_backlog_status(root, story_id, "[~]")
    state.update(
        {
            "active_story": story_id,
            "phase": "story_locked",
            "story_sha256": sha256_file(spath),
            "visao_sha256": sha256_file(root / VISAO_PATH) if (root / VISAO_PATH).exists() else "",
            "arquitetura_sha256": sha256_file(root / ARQ_PATH) if (root / ARQ_PATH).exists() else "",
            "approved_files": [],
            "approved_at": "",
            "build_fingerprint": "",
            "review_attempts": 0,
            "last_review_reason": "",
        }
    )
    save_state(root, state)
    emit({"command": "lock-story", "ok": True, "story": story_id, "phase": "story_locked"}, as_json)
    return 0


def cmd_approve_files(root: Path, story_id: str, files: list[str], human_confirmed: bool, delta: bool, as_json: bool) -> int:
    state = load_state(root)
    errors: list[str] = []
    if not human_confirmed:
        errors.append("HUMAN_CONFIRM_REQUIRED: approve-files exige --human-confirmed após confirmação explícita do usuário.")
    if state["active_story"] != story_id:
        errors.append(f"STORY_MISMATCH: story ativa é '{state['active_story']}', recebido '{story_id}'.")
    allowed_phases = {"build"} if delta else {"story_locked", "blocked_human"}
    if state["phase"] not in allowed_phases:
        errors.append(f"FSM_BLOCK: phase '{state['phase']}' não permite approve-files (delta={delta}).")
    errors.extend(check_spec_integrity(root, state, story_id))
    if errors:
        emit({"command": "approve-files", "ok": False, "errors": errors}, as_json)
        return 1

    derived: set[str] = set()
    rows = parse_surface_contract(read_text_norm(story_file(root, story_id)))
    for row in rows:
        if row["target_file"]:
            derived.add(row["target_file"])
        if row["entry_file"] not in RESERVED_ENTRIES:
            derived.add(row["entry_file"])
        if row["kind"] == "MENU":
            derived.add(DESIGN_PATH)

    requested_files = [normalize_path(f) for f in files if f.strip()]
    forbidden = sorted(f for f in (set(requested_files) | derived) if is_ephemeral_managed_path(f))
    if forbidden:
        emit(
            {
                "command": "approve-files",
                "ok": False,
                "errors": [
                    "FORBIDDEN_APPROVED_FILE: arquivos locais/efêmeros ou protótipos não podem entrar no Manifesto "
                    f"(são somente-leitura e ignorados no Git): {', '.join(forbidden)}"
                ],
            },
            as_json,
        )
        return 1

    existing = set(state.get("approved_files", [])) if delta else set()
    merged = sorted(existing | derived | set(requested_files))
    state["approved_files"] = merged
    state["approved_at"] = utc_now()
    state["phase"] = "build"
    save_state(root, state)
    scoped_lessons = select_scoped_lessons(root, merged, limit=5)
    emit(
        {
            "command": "approve-files",
            "ok": True,
            "story": story_id,
            "phase": "build",
            "approved_files": merged,
            "scoped_lessons": scoped_lessons,
        },
        as_json,
    )
    return 0


def cmd_check_build(root: Path, story_id: str, as_json: bool) -> int:
    state = load_state(root)
    errors: list[str] = []
    warnings: list[str] = []
    if state["active_story"] != story_id or state["phase"] != "build":
        errors.append(f"FSM_BLOCK: esperado active_story='{story_id}' em phase='build' (atual: '{state['active_story']}' / '{state['phase']}').")
        emit({"command": "check-build", "ok": False, "errors": errors}, as_json)
        return 1

    cfg = parse_arch_config(root)
    errors.extend(check_spec_integrity(root, state, story_id))
    errors.extend(validate_doc_caps(root, story_id, cfg))

    stext = read_text_norm(story_file(root, story_id))
    st_errors, rows, acs = validate_story_structure(story_id, stext)
    errors.extend(st_errors)
    errors.extend(validate_surface_code(root, rows, cfg))

    scope_errors, _, changed_tests = check_scope_and_migrations(root, state, story_id, cfg)
    errors.extend(scope_errors)

    bdd_errors, bdd_warns = validate_bdd_traceability(root, acs, cfg)
    errors.extend(bdd_errors)
    warnings.extend(bdd_warns)

    added_by_file, added_linenos = collect_added_diff(root)
    dirty_files = [rel for _, rel in git_status_porcelain(root) if not is_layer1_managed_path(rel)]
    errors.extend(check_static_hygiene(root, cfg, added_by_file=added_by_file))
    errors.extend(check_test_tautologies(root, cfg, added_by_file, added_linenos))
    warnings.extend(check_self_mock_warnings(root, cfg, dirty_files))
    warnings.extend(check_file_bloat_warnings(root, cfg, dirty_files))
    if not errors:
        errors.extend(run_diff_linter(root, cfg, dirty_files))

    if not errors:
        tcmd = build_story_test_cmd(cfg, changed_tests)
        ok_tests, test_out = run_tests(root, tcmd)
        if not ok_tests:
            errors.append(f"TESTS_FAILED: {' '.join(tcmd)}\n{test_out}")

    if not errors and should_run_smoke(cfg, "build", rows):
        ok_sm, sm_errs, sm_warns, _ = run_smoke_check(root, cfg, story_id, rows, stage="build")
        record_telemetry(
            root,
            "smoke_check",
            {
                "story": story_id,
                "stage": "build",
                "ok": ok_sm,
                "error_codes": extract_codes(sm_errs),
                "warn_codes": extract_codes(sm_warns),
            },
        )
        warnings.extend(sm_warns)
        if not ok_sm:
            errors.extend(sm_errs)

    record_telemetry(
        root,
        "check_build",
        {
            "story": story_id,
            "ok": not errors,
            "error_codes": extract_codes(errors),
            "warn_codes": extract_codes(warnings),
            "files_count": len(state.get("approved_files", [])),
        },
    )

    if errors:
        emit({"command": "check-build", "ok": False, "errors": errors, "warnings": warnings}, as_json)
        return 1

    state["build_fingerprint"] = compute_worktree_fingerprint(root, story_id)
    state["phase"] = "review"
    save_state(root, state)
    emit(
        {
            "command": "check-build",
            "ok": True,
            "story": story_id,
            "phase": "review",
            "warnings": warnings,
            "message": "Todos os portões verdes. Pronto para /sdd-review.",
        },
        as_json,
    )
    return 0


def cmd_check_review(root: Path, story_id: str, as_json: bool) -> int:
    state = load_state(root)
    errors: list[str] = []
    warnings: list[str] = []
    if state["active_story"] != story_id or state["phase"] != "review":
        errors.append(f"FSM_BLOCK: esperado active_story='{story_id}' em phase='review' (atual: '{state['active_story']}' / '{state['phase']}').")
        emit({"command": "check-review", "ok": False, "errors": errors}, as_json)
        return 1

    cfg = parse_arch_config(root)
    errors.extend(check_spec_integrity(root, state, story_id))
    if compute_worktree_fingerprint(root, story_id) != state.get("build_fingerprint"):
        errors.append("AUDITOR_WROTE_CODE: arquivos do repositório mudaram após check-build.")

    stext = read_text_norm(story_file(root, story_id))
    _, rows, acs = validate_story_structure(story_id, stext)
    errors.extend(validate_surface_code(root, rows, cfg))
    bdd_errors, bdd_warns = validate_bdd_traceability(root, acs, cfg)
    errors.extend(bdd_errors)
    warnings.extend(bdd_warns)
    dirty_files = [rel for _, rel in git_status_porcelain(root) if not is_layer1_managed_path(rel)]
    warnings.extend(check_self_mock_warnings(root, cfg, dirty_files))
    warnings.extend(check_file_bloat_warnings(root, cfg, dirty_files))
    scoped_lessons = select_scoped_lessons(root, state.get("approved_files", []), limit=5)

    ok = not errors
    emit(
        {
            "command": "check-review",
            "ok": ok,
            "story": story_id,
            "phase": state["phase"],
            "errors": errors,
            "warnings": warnings,
            "scoped_lessons": scoped_lessons,
        },
        as_json,
    )
    return 0 if ok else 1


def cmd_reject_story(root: Path, story_id: str, actor: str, reason: str, as_json: bool) -> int:
    state = load_state(root)
    errors: list[str] = []
    if actor != "auditor":
        errors.append("ACTOR_FORBIDDEN: reject-story exige --actor auditor.")
    if state["active_story"] != story_id or state["phase"] != "review":
        errors.append(f"FSM_BLOCK: reject-story exige phase='review' para '{story_id}'.")
    if not errors and compute_worktree_fingerprint(root, story_id) != state.get("build_fingerprint"):
        errors.append("AUDITOR_WROTE_CODE: Auditor não pode alterar arquivos do projeto.")
    if errors:
        emit({"command": "reject-story", "ok": False, "errors": errors}, as_json)
        return 1

    attempts = int(state.get("review_attempts", 0)) + 1
    state["review_attempts"] = attempts
    state["last_review_reason"] = reason.strip()
    state["phase"] = "blocked_human" if attempts >= 3 else "build"
    save_state(root, state)
    record_telemetry(
        root,
        "reject_story",
        {
            "story": story_id,
            "attempt": attempts,
            "blocked_human": state["phase"] == "blocked_human",
        },
    )
    emit(
        {
            "command": "reject-story",
            "ok": True,
            "story": story_id,
            "phase": state["phase"],
            "review_attempts": attempts,
            "message": "Circuit Breaker acionado (3ª reprovação): decisão humana obrigatória."
            if state["phase"] == "blocked_human"
            else f"Devolvido para build (tentativa {attempts}/2).",
        },
        as_json,
    )
    return 0


def cmd_finalize_story(root: Path, story_id: str, actor: str, as_json: bool) -> int:
    state = load_state(root)
    errors: list[str] = []
    if actor != "auditor":
        errors.append("ACTOR_FORBIDDEN: finalize-story exige --actor auditor.")
    if state["active_story"] != story_id or state["phase"] != "review":
        errors.append(f"FSM_BLOCK: finalize-story exige phase='review' para '{story_id}'.")
    if errors:
        emit({"command": "finalize-story", "ok": False, "errors": errors}, as_json)
        return 1
    if not git_identity_ok(root):
        errors.append("GIT_IDENTITY_MISSING: configure git user.name e user.email antes de finalizar.")
    if not errors:
        errors.extend(check_spec_integrity(root, state, story_id))
        if compute_worktree_fingerprint(root, story_id) != state.get("build_fingerprint"):
            errors.append("AUDITOR_WROTE_CODE: arquivos alterados após check-build.")
    if errors:
        emit({"command": "finalize-story", "ok": False, "errors": errors}, as_json)
        return 1

    cfg = parse_arch_config(root)
    scope_errors, new_migrations, _ = check_scope_and_migrations(root, state, story_id, cfg)
    if scope_errors:
        emit({"command": "finalize-story", "ok": False, "errors": scope_errors}, as_json)
        return 1

    ok_tests, test_out = run_tests(root, cfg["test_cmd_full"])
    if not ok_tests:
        emit({"command": "finalize-story", "ok": False, "errors": [f"FULL_TESTS_FAILED:\n{test_out}"]}, as_json)
        return 1

    stext_fin = read_text_norm(story_file(root, story_id))
    _, rows_fin, _ = validate_story_structure(story_id, stext_fin)
    if should_run_smoke(cfg, "finalize", rows_fin):
        ok_sm, sm_errs, sm_warns, _ = run_smoke_check(root, cfg, story_id, rows_fin, stage="finalize")
        record_telemetry(
            root,
            "smoke_check",
            {
                "story": story_id,
                "stage": "finalize",
                "ok": ok_sm,
                "error_codes": extract_codes(sm_errs),
                "warn_codes": extract_codes(sm_warns),
            },
        )
        if not ok_sm:
            emit({"command": "finalize-story", "ok": False, "errors": sm_errs, "warnings": sm_warns}, as_json)
            return 1

    backlog_map = {item["id"]: item for item in parse_backlog(root)}
    title = backlog_map.get(story_id, {}).get("title", "entrega vertical")
    orig_req = update_backlog_status(root, story_id, "[x]")

    dirty_set = {rel for _, rel in git_status_porcelain(root)}
    stage_paths: set[str] = {
        f"{STORIES_DIR}/{story_id}.md",
        REQUISITOS_PATH,
        *state.get("approved_files", []),
        *new_migrations,
    }
    for doc in (VISAO_PATH, ARQ_PATH, DESIGN_PATH, LESSONS_PATH):
        if doc in dirty_set:
            stage_paths.add(doc)
    if story_id == "US-000" and not has_git_head(root):
        for rel in dirty_set:
            if rel in BOOTSTRAP_EXEMPT_FILES or any(rel.startswith(p) for p in BOOTSTRAP_EXEMPT_PREFIXES):
                stage_paths.add(rel)

    to_stage = sorted(p for p in stage_paths if not is_ephemeral_managed_path(p) and (p in dirty_set or (root / p).exists()))
    rc_add, _, err_add = run_git(["add", "--", *to_stage], root)
    if rc_add != 0:
        write_utf8_nobom(root / REQUISITOS_PATH, orig_req)
        run_git(["reset"], root)
        emit({"command": "finalize-story", "ok": False, "errors": [f"GIT_ADD_FAILED: {err_add.strip()}"]}, as_json)
        return 1

    commit_msg = f"feat({story_id}): {title[:65]}"
    rc_cm, _, err_cm = run_git(["commit", "-m", commit_msg], root)
    if rc_cm != 0:
        write_utf8_nobom(root / REQUISITOS_PATH, orig_req)
        run_git(["reset"], root)
        emit({"command": "finalize-story", "ok": False, "errors": [f"GIT_COMMIT_FAILED: {err_cm.strip()}"]}, as_json)
        return 1

    _, commit_hash, _ = run_git(["rev-parse", "--short", "HEAD"], root)
    prev_attempts = int(state.get("review_attempts", 0))
    n_approved = len(state.get("approved_files", []))
    write_json_atomic(root / CODE_MAP_PATH, build_code_map(root))
    record_telemetry(
        root,
        "finalize_story",
        {
            "story": story_id,
            "review_attempts": prev_attempts,
            "first_pass_approval": prev_attempts == 0,
            "files_count": n_approved,
        },
    )
    state.update(
        {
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
            "last_commit": commit_hash.strip(),
        }
    )
    save_state(root, state)
    emit({"command": "finalize-story", "ok": True, "story": story_id, "phase": "idle", "commit": commit_hash.strip()}, as_json)
    return 0


def cmd_unlock_story(root: Path, story_id: str, reason: str, as_json: bool) -> int:
    state = load_state(root)
    if state["active_story"] != story_id or state["phase"] not in {"story_locked", "build", "review", "blocked_human"}:
        emit({"command": "unlock-story", "ok": False, "errors": [f"FSM_BLOCK: não há story '{story_id}' travada para desbloqueio."]}, as_json)
        return 1
    state.update(
        {
            "phase": "idle",
            "story_sha256": "",
            "visao_sha256": "",
            "arquitetura_sha256": "",
            "build_fingerprint": "",
            "last_review_reason": f"unlocked: {reason.strip()}",
        }
    )
    save_state(root, state)
    emit({"command": "unlock-story", "ok": True, "story": story_id, "phase": "idle", "message": "Edição da story liberada. Reaprove com lock-story."}, as_json)
    return 0


def cmd_abort(root: Path, target: str, as_json: bool) -> int:
    state = load_state(root)
    if target == "fix":
        state["active_fix"] = None
        save_state(root, state)
        emit({"command": "abort", "ok": True, "message": "active_fix cancelado sem alterar active_story."}, as_json)
        return 0
    if target == "story":
        sid = state.get("active_story", "")
        if sid:
            try:
                update_backlog_status(root, sid, "[ ]")
            except Exception:
                pass
        active_fix = state.get("active_fix")
        fresh = default_state()
        fresh["active_fix"] = active_fix
        fresh["last_commit"] = state.get("last_commit", "")
        save_state(root, fresh)
        emit({"command": "abort", "ok": True, "phase": "idle", "message": f"Story '{sid}' abortada e revertida para [ ]."}, as_json)
        return 0
    emit({"command": "abort", "ok": False, "errors": ["Alvo inválido (use story ou fix)."]}, as_json)
    return 1


def cmd_fix_start(root: Path, desc: str, as_json: bool) -> int:
    state = load_state(root)
    dirty = [rel for _, rel in git_status_porcelain(root) if not is_layer1_managed_path(rel)]
    if state["phase"] in {"build", "review"} and dirty:
        emit(
            {
                "command": "fix-start",
                "ok": False,
                "errors": [
                    f"DIRTY_STORY_WORKTREE: há story ativa ('{state['active_story']}') com alterações pendentes. "
                    "Faça git stash, commit WIP ou branch separada antes do /sdd-fix."
                ],
            },
            as_json,
        )
        return 1
    baseline_hashes = {rel: file_digest(root, rel) for rel in sorted(dirty)}
    state["active_fix"] = {"desc": desc.strip(), "baseline_hashes": baseline_hashes, "started_at": utc_now()}
    save_state(root, state)
    emit({"command": "fix-start", "ok": True, "message": f"Hotfix iniciado: {desc.strip()}"}, as_json)
    return 0


def cmd_fix_close(root: Path, story_ref: str, as_json: bool) -> int:
    state = load_state(root)
    fix = state.get("active_fix")
    if not fix:
        emit({"command": "fix-close", "ok": False, "errors": ["NO_ACTIVE_FIX: execute fix-start primeiro."]}, as_json)
        return 1
    if not git_identity_ok(root):
        emit({"command": "fix-close", "ok": False, "errors": ["GIT_IDENTITY_MISSING: configure git user.name e user.email."]}, as_json)
        return 1

    cfg = parse_arch_config(root)
    baseline_hashes: dict[str, str] = {path_key(k): v for k, v in fix.get("baseline_hashes", {}).items()}
    dirty_entries = git_status_porcelain(root)
    delta_files: list[str] = []
    errors: list[str] = []

    for xy, rel in dirty_entries:
        k = path_key(rel)
        if is_layer1_managed_path(rel):
            continue
        if k in baseline_hashes and baseline_hashes[k] == file_digest(root, rel):
            continue
        if match_any_glob(rel, cfg["migration_globs"]) and not ("?" in xy or "A" in xy):
            errors.append(f"IMMUTABLE_MIGRATION_EDITED: migração rastreada '{rel}' não pode ser editada.")
        delta_files.append(rel)

    lessons_key = path_key(LESSONS_PATH)
    non_lesson_deltas = [f for f in delta_files if path_key(f) != lessons_key]
    if not non_lesson_deltas:
        errors.append("EMPTY_FIX: nenhum arquivo de código/teste alterado para fechar o fix.")
    if not any(match_any_glob(f, cfg["test_files"]) for f in non_lesson_deltas):
        errors.append("MISSING_REGRESSION_TEST: /sdd-fix exige ao menos 1 arquivo de teste criado ou atualizado.")

    story_target = None if story_ref.upper() == "NONE" else story_ref
    scope = story_target or "core"
    fix_rows: list[dict[str, Any]] = []
    fix_warnings: list[str] = []
    if story_target:
        errors.extend(validate_doc_caps(root, story_target, cfg))
        spath = story_file(root, story_target)
        if spath.exists():
            st_errors, fix_rows, _ = validate_story_structure(story_target, read_text_norm(spath))
            errors.extend(st_errors)
            errors.extend(validate_surface_code(root, fix_rows, cfg))

    added_by_file, added_linenos = collect_added_diff(root)
    delta_keys = {path_key(d) for d in delta_files}
    delta_added = {k: v for k, v in added_by_file.items() if path_key(k) in delta_keys}
    delta_linenos = {k: v for k, v in added_linenos.items() if path_key(k) in delta_keys}
    errors.extend(check_static_hygiene(root, cfg, target_files=delta_files, added_by_file=added_by_file))
    errors.extend(check_test_tautologies(root, cfg, delta_added, delta_linenos))
    if not errors:
        errors.extend(run_diff_linter(root, cfg, non_lesson_deltas))
    if not errors:
        ok_tests, test_out = run_tests(root, cfg["test_cmd_full"])
        if not ok_tests:
            errors.append(f"FULL_TESTS_FAILED:\n{test_out}")
    if not errors and should_run_smoke(cfg, "fix", fix_rows, delta_files=non_lesson_deltas):
        ok_sm, sm_errs, sm_warns, _ = run_smoke_check(root, cfg, scope, fix_rows, stage="fix")
        record_telemetry(
            root,
            "smoke_check",
            {
                "story": scope,
                "stage": "fix",
                "ok": ok_sm,
                "error_codes": extract_codes(sm_errs),
                "warn_codes": extract_codes(sm_warns),
            },
        )
        fix_warnings.extend(sm_warns)
        if not ok_sm:
            errors.extend(sm_errs)

    if errors:
        record_telemetry(
            root,
            "fix_close",
            {
                "story": scope,
                "ok": False,
                "error_codes": extract_codes(errors),
                "warn_codes": extract_codes(fix_warnings),
                "delta_files_count": len(delta_files),
            },
        )
        emit({"command": "fix-close", "ok": False, "errors": errors, "warnings": fix_warnings}, as_json)
        return 1

    rc_add, _, err_add = run_git(["add", "--", *sorted(delta_files)], root)
    if rc_add != 0:
        run_git(["reset"], root)
        emit({"command": "fix-close", "ok": False, "errors": [f"GIT_ADD_FAILED: {err_add.strip()}"]}, as_json)
        return 1

    rc_cm, _, err_cm = run_git(["commit", "-m", f"fix({scope}): {fix['desc'][:65]}"], root)
    if rc_cm != 0:
        run_git(["reset"], root)
        emit({"command": "fix-close", "ok": False, "errors": [f"GIT_COMMIT_FAILED: {err_cm.strip()}"]}, as_json)
        return 1

    _, commit_hash, _ = run_git(["rev-parse", "--short", "HEAD"], root)
    write_json_atomic(root / CODE_MAP_PATH, build_code_map(root))
    record_telemetry(
        root,
        "fix_close",
        {
            "story": scope,
            "ok": True,
            "error_codes": [],
            "warn_codes": extract_codes(fix_warnings),
            "delta_files_count": len(delta_files),
        },
    )
    if story_target and story_target == state.get("active_story"):
        state["story_sha256"] = sha256_file(story_file(root, story_target))
    state["active_fix"] = None
    state["last_commit"] = commit_hash.strip()
    save_state(root, state)
    emit({"command": "fix-close", "ok": True, "commit": commit_hash.strip(), "warnings": fix_warnings, "message": f"Hotfix fechado ({scope})."}, as_json)
    return 0




def cmd_add_story(
    root: Path,
    title: str,
    priority: str,
    depends: list[str],
    story_id: str | None,
    commit_flag: bool,
    as_json: bool,
) -> int:
    state = load_state(root)
    if commit_flag:
        if state.get("phase") not in {"", "idle"}:
            emit(
                {
                    "command": "add-story",
                    "ok": False,
                    "errors": [
                        f"FSM_BLOCK: --commit bloqueado com story ativa '{state.get('active_story')}' "
                        f"em phase='{state['phase']}' (evita commitar status [~] parcial). "
                        "Rode add-story sem --commit para enfileirar."
                    ],
                },
                as_json,
            )
            return 1
        rc_repo, _, _ = run_git(["rev-parse", "--is-inside-work-tree"], root)
        if rc_repo != 0:
            emit(
                {
                    "command": "add-story",
                    "ok": False,
                    "errors": ["NOT_A_GIT_REPO: repositório Git não inicializado para usar --commit."],
                },
                as_json,
            )
            return 1
        if not git_identity_ok(root):
            emit(
                {
                    "command": "add-story",
                    "ok": False,
                    "errors": ["GIT_IDENTITY_MISSING: configure git user.name e user.email antes de usar --commit."],
                },
                as_json,
            )
            return 1

    req_path = root / REQUISITOS_PATH
    orig_req = read_text_norm(req_path) if req_path.is_file() else None
    try:
        entry = add_backlog_story(root, title=title, priority=priority, depends=depends, story_id=story_id)
    except Exception as exc:
        emit({"command": "add-story", "ok": False, "errors": [str(exc)]}, as_json)
        return 1

    commit_hash = ""
    warnings: list[str] = []
    if commit_flag:
        rc_add, _, err_add = run_git(["add", "--", REQUISITOS_PATH], root)
        if rc_add != 0:
            if orig_req is not None:
                write_utf8_nobom(req_path, orig_req)
            run_git(["reset"], root)
            emit({"command": "add-story", "ok": False, "errors": [f"GIT_ADD_FAILED: {err_add.strip()}"]}, as_json)
            return 1
        rc_cm, _, err_cm = run_git(["commit", "-m", f"docs(backlog): add {entry['id']} - {entry['title'][:50]}"], root)
        if rc_cm != 0:
            if orig_req is not None:
                write_utf8_nobom(req_path, orig_req)
            run_git(["reset"], root)
            emit({"command": "add-story", "ok": False, "errors": [f"GIT_COMMIT_FAILED: {err_cm.strip()}"]}, as_json)
            return 1
        _, short_h, _ = run_git(["rev-parse", "--short", "HEAD"], root)
        commit_hash = short_h.strip()

    emit(
        {
            "command": "add-story",
            "ok": True,
            "story": entry["id"],
            "title": entry["title"],
            "priority": entry["priority"],
            "depends_on": entry["depends_on"],
            "commit": commit_hash,
            "warnings": warnings,
            "message": f"Fatia {entry['id']} adicionada em {REQUISITOS_PATH}: {entry['title']}",
        },
        as_json,
    )
    return 0


def cmd_add_lesson(root: Path, scope: str, rule: str, as_json: bool) -> int:
    ok, msg = add_lesson(root, scope, rule)
    if ok:
        emit({"command": "add-lesson", "ok": True, "message": msg}, as_json)
        return 0
    emit({"command": "add-lesson", "ok": False, "errors": [msg]}, as_json)
    return 1


def cmd_sync_agents(root: Path, commit_flag: bool, force: bool, as_json: bool) -> int:
    state = load_state(root)
    if state.get("phase") not in {"", "idle"} and not force:
        emit(
            {
                "command": "sync-agents",
                "ok": False,
                "errors": [
                    f"FSM_BLOCK: phase atual é '{state['phase']}' (story '{state['active_story']}'). "
                    "Finalize/aborte a story antes de sincronizar agentes (ou use --force)."
                ],
            },
            as_json,
        )
        return 1

    try:
        cfg = parse_arch_config(root)
    except Exception as exc:
        emit({"command": "sync-agents", "ok": False, "errors": [str(exc)]}, as_json)
        return 1

    updated, errs, sync_warns = sync_project_agents(root, cfg.get("agent_models"))
    warns = [*check_model_diversity(cfg), *sync_warns]
    if errs:
        emit({"command": "sync-agents", "ok": False, "errors": errs, "warnings": warns}, as_json)
        return 1

    commit_hash = ""
    if updated and commit_flag:
        if not git_identity_ok(root):
            emit({"command": "sync-agents", "ok": False, "errors": ["GIT_IDENTITY_MISSING: configure git user.name e user.email."], "warnings": warns}, as_json)
            return 1
        rc_add, _, err_add = run_git(["add", "--", *sorted(updated)], root)
        if rc_add != 0:
            run_git(["reset"], root)
            emit({"command": "sync-agents", "ok": False, "errors": [f"GIT_ADD_FAILED: {err_add.strip()}"], "warnings": warns}, as_json)
            return 1
        rc_cm, _, err_cm = run_git(["commit", "-m", "chore(sdd): sync native agent models"], root)
        if rc_cm != 0:
            run_git(["reset"], root)
            warns.append(f"Commit não criado ({err_cm.strip() or 'sem alterações no diff'}).")
        else:
            _, short_h, _ = run_git(["rev-parse", "--short", "HEAD"], root)
            commit_hash = short_h.strip()
    elif updated and has_git_head(root):
        warns.append(
            "Lembrete: commite os agentes atualizados antes da próxima story "
            "(ou execute `eval_gate.py sync-agents --commit`)."
        )

    emit(
        {
            "command": "sync-agents",
            "ok": True,
            "updated_agents": updated,
            "agent_models": cfg.get("agent_models"),
            "commit": commit_hash,
            "warnings": warns,
            "message": f"{len(updated)} agente(s) local(is) sincronizado(s).",
        },
        as_json,
    )
    return 0



def cmd_smoke(root: Path, story_id: str | None, as_json: bool) -> int:
    state = load_state(root)
    sid = story_id or state.get("active_story", "")
    if not sid:
        emit({"command": "smoke", "ok": False, "errors": ["MISSING_STORY: informe --story US-XXX ou tenha uma story ativa."]}, as_json)
        return 1
    try:
        cfg = parse_arch_config(root)
    except Exception as exc:
        emit({"command": "smoke", "ok": False, "errors": [str(exc)]}, as_json)
        return 1
    spath = story_file(root, sid)
    if not spath.is_file():
        emit({"command": "smoke", "ok": False, "errors": [f"MISSING_STORY: {STORIES_DIR}/{sid}.md não encontrado."]}, as_json)
        return 1
    rows = parse_surface_contract(read_text_norm(spath))
    ok_sm, errs, warns, targets = run_smoke_check(root, cfg, sid, rows, stage="manual")
    record_telemetry(
        root,
        "smoke_check",
        {
            "story": sid,
            "stage": "manual",
            "ok": ok_sm,
            "error_codes": extract_codes(errs),
            "warn_codes": extract_codes(warns),
        },
    )
    emit(
        {
            "command": "smoke",
            "ok": ok_sm,
            "story": sid,
            "errors": errs,
            "warnings": warns,
            "targets": targets,
            "message": ("Smoke test ignorado (smoke_cmd não configurado)." if any("WARN_SMOKE_DISABLED" in w for w in warns) else ("Smoke test aprovado." if ok_sm else "Smoke test reprovado.")),
        },
        as_json,
    )
    return 0 if ok_sm else 1


def cmd_stats(root: Path, as_json: bool) -> int:
    st = compute_stats(root)
    payload = {"command": "stats", "ok": True, **st}
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    print("[eval_gate:stats] Telemetria do Harness SDD")
    print(f"  Stories finalizadas:    {st['stories_finalized']} (First-Pass: {st['first_pass_count']} / {st['first_pass_rate']}%)")
    print(f"  Reprovações no review:  {st['total_rejections']} (média/story: {st['avg_rejections_per_story']})")
    print(f"  Checks de build:        {st['total_build_checks']} (taxa de aprovação: {st['build_pass_rate']}%)")
    print(f"  Hotfixes concluídos:    {st['total_fixes']} (tentativas: {st['fix_close_attempts']})")
    if st.get("smoke_checks"):
        print(f"  Smoke checks (Browser): {st['smoke_checks']} (falhas: {st['smoke_failures']})")
    if st["top_errors"]:
        top_e = ", ".join(f"{x['code']}({x['count']})" for x in st["top_errors"])
        print(f"  Top erros no portão:    {top_e}")
    if st["top_warnings"]:
        top_w = ", ".join(f"{x['code']}({x['count']})" for x in st["top_warnings"])
        print(f"  Top avisos no portão:   {top_w}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SDD Orchestrator v7.0 — Eval Gate & FSM")
    p.add_argument("--root", type=Path, default=None)
    p.add_argument("--json", action="store_true", dest="as_json")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init-state")
    sub.add_parser("doctor")

    p_lock = sub.add_parser("lock-story")
    p_lock.add_argument("--story", required=True)

    p_app = sub.add_parser("approve-files")
    p_app.add_argument("--story", required=True)
    p_app.add_argument("--human-confirmed", action="store_true")
    p_app.add_argument("--delta", action="store_true")
    p_app.add_argument("--files", nargs="*", default=[])

    p_cb = sub.add_parser("check-build")
    p_cb.add_argument("--story", required=True)

    p_cr = sub.add_parser("check-review")
    p_cr.add_argument("--story", required=True)

    p_rej = sub.add_parser("reject-story")
    p_rej.add_argument("--story", required=True)
    p_rej.add_argument("--actor", required=True)
    p_rej.add_argument("--reason", required=True)

    p_fin = sub.add_parser("finalize-story")
    p_fin.add_argument("--story", required=True)
    p_fin.add_argument("--actor", required=True)

    p_un = sub.add_parser("unlock-story")
    p_un.add_argument("--story", required=True)
    p_un.add_argument("--reason", required=True)

    p_ab = sub.add_parser("abort")
    p_ab.add_argument("--target", choices=["story", "fix"], required=True)

    p_fs = sub.add_parser("fix-start")
    p_fs.add_argument("--desc", required=True)

    p_fc = sub.add_parser("fix-close")
    p_fc.add_argument("--story", required=True)

    p_as = sub.add_parser("add-story")
    p_as.add_argument("--title", required=True)
    p_as.add_argument("--priority", default="Alta")
    p_as.add_argument("--depends", nargs="*", default=[])
    p_as.add_argument("--id", default=None, dest="story_id")
    p_as.add_argument("--commit", action="store_true")

    p_les = sub.add_parser("add-lesson")
    p_les.add_argument("--scope", required=True)
    p_les.add_argument("--rule", required=True)

    p_sa = sub.add_parser("sync-agents")
    p_sa.add_argument("--commit", action="store_true")
    p_sa.add_argument("--force", action="store_true")

    p_sm = sub.add_parser("smoke")
    p_sm.add_argument("--story", default=None)

    sub.add_parser("stats")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = find_project_root(args.root)
    cmd = args.command
    if cmd == "init-state":
        return cmd_init_state(root, args.as_json)
    if cmd == "doctor":
        return cmd_doctor(root, args.as_json)
    if cmd == "lock-story":
        return cmd_lock_story(root, args.story, args.as_json)
    if cmd == "approve-files":
        return cmd_approve_files(root, args.story, args.files, args.human_confirmed, args.delta, args.as_json)
    if cmd == "check-build":
        return cmd_check_build(root, args.story, args.as_json)
    if cmd == "check-review":
        return cmd_check_review(root, args.story, args.as_json)
    if cmd == "reject-story":
        return cmd_reject_story(root, args.story, args.actor, args.reason, args.as_json)
    if cmd == "finalize-story":
        return cmd_finalize_story(root, args.story, args.actor, args.as_json)
    if cmd == "unlock-story":
        return cmd_unlock_story(root, args.story, args.reason, args.as_json)
    if cmd == "abort":
        return cmd_abort(root, args.target, args.as_json)
    if cmd == "fix-start":
        return cmd_fix_start(root, args.desc, args.as_json)
    if cmd == "fix-close":
        return cmd_fix_close(root, args.story, args.as_json)
    if cmd == "add-story":
        return cmd_add_story(root, args.title, args.priority, args.depends, args.story_id, args.commit, args.as_json)
    if cmd == "add-lesson":
        return cmd_add_lesson(root, args.scope, args.rule, args.as_json)
    if cmd == "sync-agents":
        return cmd_sync_agents(root, args.commit, args.force, args.as_json)
    if cmd == "smoke":
        return cmd_smoke(root, args.story, args.as_json)
    if cmd == "stats":
        return cmd_stats(root, args.as_json)
    return 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Instalador e migrador não-destrutivo de projetos SDD Orchestrator."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

from _sdd_common import (
    ENGINE_DIR,
    FRAMEWORK_VERSION,
    STATE_PATH,
    default_state,
    git_status_porcelain,
    is_ephemeral_managed_path,
    is_framework_managed_path,
    load_state,
    parse_arch_config,
    read_text_norm,
    run_git,
    sha256_text,
    utc_now,
    write_json_atomic,
    write_utf8_nobom,
)

V6_AGENTS_SHA256 = "94a9df966861c3d6855ab60edb4a89e666d7c0d4396cbc1ba2be7795067ba2ec"

V6_LEGACY_SCRIPTS = {
    "eval_gate.py", "alm_sync.py", "impact_analyzer.py",
    "task_tracker.py", "web_hub.py", "discovery.py", "upgrade.py",
}

V6_LEGACY_COMMANDS = [
    "sdd-prd", "sdd-brainstorm", "sdd-design", "sdd-tasks",
    "sdd-approve", "sdd-impact", "sdd-sync", "sdd-web", "sdd-upgrade",
]

CLI_DIRS: dict[str, dict[str, str]] = {
    "opencode": {"cmd_dir": ".opencode/command", "agents_dir": ".opencode/agents", "ext": ".md"},
    "claude": {"cmd_dir": ".claude/commands", "agents_dir": ".claude/agents", "ext": ".md"},
    "gemini": {"cmd_dir": ".gemini/commands", "agents_dir": "", "ext": ".toml"},
    "antigravity": {"cmd_dir": ".agent/workflows", "agents_dir": "", "ext": ".md"},
}


def gitignore_block(version: str) -> str:
    return (
        f"# SDD:BEGIN v{version}\n"
        ".sdd/state/.sdd-state.json\n"
        ".sdd/state/.sdd-code-map.json\n"
        ".sdd/state/.sdd-code-graph.json\n"
        ".sdd/state/.sdd-telemetry.jsonl\n"
        ".sdd/state/.sdd-smoke-targets.json\n"
        ".sdd/state/smoke-failures/\n"
        ".sdd-legacy-backup/\n"
        "design-prototypes/\n"
        "# SDD:END\n"
    )


def selected_clis(cli_arg: str) -> list[str]:
    if cli_arg == "all":
        return list(CLI_DIRS.keys())
    if cli_arg not in CLI_DIRS:
        raise ValueError(f"CLI inválida: '{cli_arg}'. Use all|opencode|claude|gemini|antigravity.")
    return [cli_arg]


def is_framework_source_dir(path: Path) -> bool:
    return (
        (path / "cli-shortcuts" / "commands.manifest.json").is_file()
        and (path / "install.ps1").is_file()
        and (path / "SKILL.md").is_file()
    )


def merge_agents_md(project: Path, source: Path, backup_dir: Path, dry_run: bool) -> str:
    src_agents = read_text_norm(source / "assets" / "project" / "AGENTS.md")
    m = re.search(r"(<!-- SDD:BEGIN[^>]*-->.*?<!-- SDD:END -->\n?)", src_agents, flags=re.DOTALL)
    managed_block = m.group(1) if m else src_agents
    dst = project / "AGENTS.md"

    if not dst.exists():
        if not dry_run:
            write_utf8_nobom(dst, src_agents)
        return "created"

    cur = read_text_norm(dst)
    if "<!-- SDD:BEGIN" in cur and "<!-- SDD:END -->" in cur:
        updated = re.sub(
            r"<!-- SDD:BEGIN[^>]*-->.*?<!-- SDD:END -->\n?",
            managed_block,
            cur,
            count=1,
            flags=re.DOTALL,
        )
        if not dry_run:
            write_utf8_nobom(dst, updated)
        return "updated-block"

    if sha256_text(cur) == V6_AGENTS_SHA256:
        if not dry_run:
            write_utf8_nobom(backup_dir / "AGENTS.v6.bak.md", cur)
            write_utf8_nobom(dst, src_agents)
        return "migrated-v6-exact"

    merged = (
        f"{managed_block}\n"
        "<!-- CUSTOMIZAÇÕES DO PROJETO (revisar eventuais sobras v6 abaixo) -->\n\n"
        f"{cur}"
    )
    if not dry_run:
        write_utf8_nobom(backup_dir / "AGENTS.v6.bak.md", cur)
        write_utf8_nobom(dst, merged)
    return "migrated-v6-custom"


def merge_gitignore(project: Path, version: str, dry_run: bool) -> str:
    dst = project / ".gitignore"
    existing = read_text_norm(dst) if dst.exists() else ""
    block = gitignore_block(version)
    pat = re.compile(r"# SDD:BEGIN[^\n]*\n.*?# SDD:END\n?", flags=re.DOTALL)
    if pat.search(existing):
        updated = pat.sub(block, existing, count=1)
    else:
        sep = "\n" if existing and not existing.endswith("\n") else ""
        updated = f"{existing}{sep}\n{block}" if existing else block
    if updated == existing:
        return "unchanged"
    if not dry_run:
        write_utf8_nobom(dst, updated)
    return "updated"


def migrate_v6_state(v6_state_path: Path, project: Path, backup_dir: Path, dry_run: bool) -> bool:
    raw = read_text_norm(v6_state_path)
    try:
        v6_data = json.loads(raw)
    except Exception:
        v6_data = {}
    new_state = default_state()
    new_state["migrated_from"] = str(v6_data.get("version", "6.6.0"))
    new_state["migrated_at"] = utc_now()
    if isinstance(v6_data.get("last_commit"), str):
        new_state["last_commit"] = v6_data["last_commit"]
    if not dry_run:
        write_utf8_nobom(backup_dir / ".sdd-state.v6.bak.json", raw)
        write_json_atomic(project / STATE_PATH, new_state)
    return True


def archive_legacy_v6_commands(project: Path, clis: list[str], backup_dir: Path, dry_run: bool) -> list[str]:
    archived: list[str] = []
    for cli_name in clis:
        rel_dir = CLI_DIRS[cli_name]["cmd_dir"]
        ext = CLI_DIRS[cli_name]["ext"]
        dpath = project / rel_dir
        if not dpath.is_dir():
            continue
        for cmd in V6_LEGACY_COMMANDS:
            fpath = dpath / f"{cmd}{ext}"
            if fpath.is_file():
                archived.append(f"{rel_dir}/{cmd}{ext}")
                if not dry_run:
                    dest = backup_dir / "cli-shortcuts" / rel_dir / f"{cmd}{ext}"
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(fpath), str(dest))
    return archived


def copy_tree_clean(src: Path, dst: Path, dry_run: bool) -> None:
    if dry_run:
        return
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)


def install_engine(source: Path, project: Path, dry_run: bool) -> None:
    engine = project / ENGINE_DIR
    if not dry_run:
        engine.mkdir(parents=True, exist_ok=True)
    for fname in ("VERSION", "SKILL.md", "USER_GUIDE.md"):
        src_f = source / fname
        if src_f.is_file() and not dry_run:
            write_utf8_nobom(engine / fname, read_text_norm(src_f))
    for dname in ("agents", "stages", "bundled-skills", "profiles", "templates", "optional"):
        src_d = source / dname
        if src_d.is_dir():
            copy_tree_clean(src_d, engine / dname, dry_run)
    scripts_src = source / "assets" / "scripts"
    if scripts_src.is_dir():
        copy_tree_clean(scripts_src, engine / "scripts", dry_run)
    manifest_src = source / "cli-shortcuts" / "commands.manifest.json"
    if manifest_src.is_file() and not dry_run:
        write_utf8_nobom(engine / "commands.manifest.json", read_text_norm(manifest_src))


def install_project_shortcuts_and_agents(
    source: Path,
    project: Path,
    clis: list[str],
    dry_run: bool,
) -> tuple[int, int, list[str]]:
    cmd_count = 0
    ag_count = 0
    cleaned_agents: list[str] = []

    for cli_name in clis:
        cfg = CLI_DIRS[cli_name]
        cmd_dir = cfg["cmd_dir"]
        src_cmd = source / "cli-shortcuts" / cmd_dir
        if src_cmd.is_dir():
            dst_cmd = project / cmd_dir
            if not dry_run:
                dst_cmd.mkdir(parents=True, exist_ok=True)
            for item in sorted(src_cmd.iterdir()):
                if item.is_file():
                    cmd_count += 1
                    if not dry_run:
                        write_utf8_nobom(dst_cmd / item.name, read_text_norm(item))

        ag_dir = cfg["agents_dir"]
        if ag_dir:
            src_ag = source / "cli-shortcuts" / ag_dir
            if src_ag.is_dir():
                expected_names = {p.name for p in src_ag.iterdir() if p.is_file()}
                dst_ag = project / ag_dir
                if dst_ag.is_dir():
                    for existing in sorted(dst_ag.glob("sdd-*.md")):
                        if existing.name not in expected_names:
                            cleaned_agents.append(f"{ag_dir}/{existing.name}")
                            if not dry_run:
                                existing.unlink()
                if not dry_run:
                    dst_ag.mkdir(parents=True, exist_ok=True)
                for item in sorted(src_ag.iterdir()):
                    if item.is_file():
                        ag_count += 1
                        if not dry_run:
                            write_utf8_nobom(dst_ag / item.name, read_text_norm(item))
    return cmd_count, ag_count, cleaned_agents


def detect_dirty_git(project: Path) -> list[str]:
    rc, _, _ = run_git(["rev-parse", "--is-inside-work-tree"], project)
    if rc != 0:
        return []
    try:
        dirty = [(xy, rel) for xy, rel in git_status_porcelain(project) if not is_ephemeral_managed_path(rel)]
        if dirty:
            return [f"Working tree Git possui {len(dirty)} alteração(ões) não commitada(s)."]
    except Exception:
        pass
    return []


def detect_open_v6_sprint(project: Path) -> list[str]:
    reasons: list[str] = []
    handoff = project / "docs" / "sdd" / "ACTIVE_HANDOFF.md"
    if handoff.is_file():
        txt = read_text_norm(handoff)
        if "IN_PROGRESS" in txt or "phase: build" in txt.lower():
            reasons.append("ACTIVE_HANDOFF.md indica etapa v6 em andamento.")
    v6_state = project / "docs" / "sdd" / ".sdd-state.json"
    if v6_state.is_file():
        try:
            data = json.loads(read_text_norm(v6_state))
            st = str(data.get("status", "")).lower()
            if st in {"in_progress", "building", "review"}:
                reasons.append(f"docs/sdd/.sdd-state.json indica status '{st}'.")
        except Exception:
            pass
    reasons.extend(detect_dirty_git(project))
    return reasons


def detect_open_v7_story(project: Path) -> list[str]:
    reasons: list[str] = []
    state_file = project / STATE_PATH
    if state_file.is_file():
        try:
            st = load_state(project)
            if st.get("phase") and st["phase"] != "idle":
                reasons.append(
                    f"Story ativa '{st.get('active_story')}' está em phase='{st['phase']}'. "
                    "Finalize ou aborte a story antes do upgrade (ou use --force)."
                )
            if st.get("active_fix"):
                reasons.append("Há um hotfix (/sdd-fix) aberto em active_fix.")
        except Exception:
            pass
    reasons.extend(detect_dirty_git(project))
    return reasons


def commit_framework_upgrade(project: Path, version: str) -> tuple[bool, str]:
    rc_git, _, _ = run_git(["rev-parse", "--is-inside-work-tree"], project)
    if rc_git != 0:
        return False, "Repositório Git não inicializado; commit automático ignorado."
    dirty = [rel for _, rel in git_status_porcelain(project) if is_framework_managed_path(rel)]
    if not dirty:
        return True, "Nenhuma alteração de framework pendente para commit."
    rc_add, _, err_add = run_git(["add", "--", *sorted(dirty)], project)
    if rc_add != 0:
        run_git(["reset"], project)
        return False, f"git add falhou: {err_add.strip()}"
    rc_cm, _, err_cm = run_git(["commit", "-m", f"chore(sdd): upgrade framework to v{version}"], project)
    if rc_cm != 0:
        run_git(["reset"], project)
        return False, f"git commit falhou: {err_cm.strip()}"
    _, short_hash, _ = run_git(["rev-parse", "--short", "HEAD"], project)
    return True, f"commit {short_hash.strip()} ({len(dirty)} arquivos do framework)"


def read_source_version(source: Path) -> str:
    vf = source / "VERSION"
    if vf.is_file():
        val = vf.read_text(encoding="utf-8-sig").strip()
        if val:
            return val
    return FRAMEWORK_VERSION


def apply_project_operation(
    source: Path,
    project: Path,
    mode: str,
    cli: str = "all",
    dry_run: bool = False,
    force: bool = False,
    commit_upgrade: bool = False,
    project_shortcuts: bool = True,
) -> dict[str, Any]:
    source = source.resolve()
    project = project.resolve()
    version = read_source_version(source)
    clis = selected_clis(cli)

    report: dict[str, Any] = {
        "ok": True,
        "mode": mode,
        "version": version,
        "cli": cli,
        "dry_run": dry_run,
        "project": str(project),
        "actions": [],
        "warnings": [],
        "errors": [],
    }

    if is_framework_source_dir(project):
        report["ok"] = False
        report["errors"].append(
            "ANTI_SELF_INSTALL: o diretório alvo é o próprio repositório-fonte do sdd-orchestrator."
        )
        return report

    if mode == "init" and not project.exists() and not dry_run:
        project.mkdir(parents=True, exist_ok=True)
    if not project.exists() and not dry_run:
        report["ok"] = False
        report["errors"].append(f"Diretório alvo não existe: {project}")
        return report

    is_v6 = (project / "docs" / "sdd").is_dir()
    if mode == "upgrade" and not force:
        blockers = detect_open_v6_sprint(project) if is_v6 else detect_open_v7_story(project)
        if blockers:
            report["ok"] = False
            report["errors"].append(
                "UPGRADE_BLOCKED: finalize/commite o trabalho atual ou reexecute com --force. "
                + " | ".join(blockers)
            )
            return report

    backup_dir = project / ".sdd-legacy-backup" / "v6.6.0"

    install_engine(source, project, dry_run)
    report["actions"].append(f"engine v{version} -> {ENGINE_DIR}/")

    lessons_dst = project / ".sdd" / "state" / "LESSONS_LEARNED.md"
    v6_lessons = project / "docs" / "sdd" / "LESSONS_LEARNED.md"
    if not lessons_dst.exists():
        src_lessons = v6_lessons if v6_lessons.is_file() else (source / "assets" / "sdd" / "LESSONS_LEARNED.md")
        if src_lessons.is_file() and not dry_run:
            write_utf8_nobom(lessons_dst, read_text_norm(src_lessons))
        report["actions"].append("LESSONS_LEARNED.md preservado/criado em .sdd/state/")

    if is_v6:
        v6_state = project / "docs" / "sdd" / ".sdd-state.json"
        if v6_state.is_file():
            migrate_v6_state(v6_state, project, backup_dir, dry_run)
            report["actions"].append("schema .sdd-state.json migrado (v6 -> v7.0)")
        legacy_docs = project / "docs" / "legacy-v6"
        if not dry_run:
            legacy_docs.mkdir(parents=True, exist_ok=True)
            shutil.copytree(project / "docs" / "sdd", backup_dir / "docs-sdd", dirs_exist_ok=True)
            shutil.move(str(project / "docs" / "sdd"), str(legacy_docs / "sdd"))
        report["actions"].append("docs/sdd/ arquivado sem perda em docs/legacy-v6/sdd/ e backup criado")

        v6_scripts_dir = project / "scripts"
        if v6_scripts_dir.is_dir():
            moved_scripts: list[str] = []
            for sname in sorted(V6_LEGACY_SCRIPTS):
                sf = v6_scripts_dir / sname
                if sf.is_file():
                    moved_scripts.append(sname)
                    if not dry_run:
                        dest = backup_dir / "scripts" / sname
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(sf), str(dest))
            if moved_scripts:
                report["actions"].append(f"scripts v6 arquivados: {', '.join(moved_scripts)}")
    elif not (project / STATE_PATH).exists():
        if not dry_run:
            write_json_atomic(project / STATE_PATH, default_state())
        report["actions"].append(f"estado inicial criado em {STATE_PATH}")

    agents_res = merge_agents_md(project, source, backup_dir, dry_run)
    report["actions"].append(f"AGENTS.md: {agents_res}")
    if agents_res == "migrated-v6-custom":
        report["warnings"].append(
            f"AGENTS.md possuía edições próprias: bloco v{version} inserido no topo e customizações preservadas abaixo. Revise sobras v6."
        )

    gi_res = merge_gitignore(project, version, dry_run)
    report["actions"].append(f".gitignore: {gi_res}")

    archived_cmds = archive_legacy_v6_commands(project, clis, backup_dir, dry_run)
    if archived_cmds:
        report["actions"].append(f"comandos v6 arquivados ({len(archived_cmds)})")
    if project_shortcuts:
        n_cmd, n_ag, cleaned = install_project_shortcuts_and_agents(source, project, clis, dry_run)
        report["actions"].append(
            f"atalhos locais instalados para [{','.join(clis)}] ({n_cmd} comandos + {n_ag} agentes nativos)"
        )
        if cleaned:
            report["actions"].append(f"agentes sdd-* obsoletos removidos: {', '.join(cleaned)}")
        if not dry_run:
            try:
                arch_cfg = parse_arch_config(project)
                models = arch_cfg.get("agent_models", {})
                if models.get("builder") or models.get("auditor"):
                    from _sdd_harness import sync_project_agents
                    synced, _, swarns = sync_project_agents(project, models)
                    if synced:
                        report["actions"].append(f"agent_models preservados em: {', '.join(synced)}")
                    report["warnings"].extend(swarns)
            except Exception:
                pass

    if not dry_run:
        (project / "docs" / "stories").mkdir(parents=True, exist_ok=True)

    if mode == "upgrade" and not dry_run:
        if commit_upgrade:
            ok_cm, msg_cm = commit_framework_upgrade(project, version)
            if ok_cm:
                report["actions"].append(f"git commit automático: {msg_cm}")
            else:
                report["warnings"].append(f"Commit automático não realizado: {msg_cm}")
        else:
            rc_git, _, _ = run_git(["rev-parse", "--is-inside-work-tree"], project)
            if rc_git == 0:
                report["warnings"].append(
                    "Lembrete: commite os arquivos do framework antes da próxima story "
                    f"(ou use --commit): git add AGENTS.md .gitignore .sdd/engine .opencode .claude .gemini .agent 2>/dev/null; git commit -m \"chore(sdd): upgrade framework to v{version}\""
                )

    return report


def register_project(project: Path, version: str) -> None:
    hub_dir = Path.home() / ".sdd-hub"
    reg_file = hub_dir / "projects.json"
    data: dict[str, Any] = {"projects": []}
    if reg_file.is_file():
        try:
            data = json.loads(read_text_norm(reg_file))
        except Exception:
            data = {"projects": []}
    resolved = str(project.resolve())
    items = [p for p in data.get("projects", []) if p.get("path") != resolved]
    items.append({"name": project.resolve().name, "path": resolved, "last_opened": utc_now(), "version": version})
    write_json_atomic(reg_file, {"projects": items})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Instalador / Migrador SDD Orchestrator")
    parser.add_argument("--source", type=Path, required=True, help="Pasta raiz do pacote sdd-orchestrator")
    parser.add_argument("--project", type=Path, default=None, help="Diretório do projeto alvo")
    parser.add_argument("--cli", choices=["all", "opencode", "claude", "gemini", "antigravity"], default="all")
    parser.add_argument("--init", action="store_true", help="Inicializa projeto novo/existente")
    parser.add_argument("--all-registered", action="store_true", help="Atualiza projetos em ~/.sdd-hub/projects.json")
    parser.add_argument("--dry-run", action="store_true", help="Mostra plano sem alterar arquivos")
    parser.add_argument("--force", action="store_true", help="Ignora trava de working tree sujo ou story aberta")
    parser.add_argument("--commit", action="store_true", help="Commita automaticamente apenas os arquivos do framework após upgrade")
    parser.add_argument("--no-project-shortcuts", action="store_true", help="Não instala atalhos/agentes locais no projeto")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    mode = "init" if args.init else "upgrade"
    version = read_source_version(args.source)
    targets: list[Path] = []
    if args.all_registered:
        reg_file = Path.home() / ".sdd-hub" / "projects.json"
        if reg_file.is_file():
            reg = json.loads(read_text_norm(reg_file))
            targets = [Path(p["path"]) for p in reg.get("projects", []) if p.get("path")]
    elif args.project:
        targets = [args.project]
    else:
        print("[upgrade] Informe --project <dir> ou --all-registered.", file=sys.stderr)
        return 1

    all_ok = True
    reports: list[dict[str, Any]] = []
    for proj in targets:
        rep = apply_project_operation(
            source=args.source,
            project=proj,
            mode=mode,
            cli=args.cli,
            dry_run=args.dry_run,
            force=args.force,
            commit_upgrade=args.commit,
            project_shortcuts=not args.no_project_shortcuts,
        )
        reports.append(rep)
        if rep["ok"] and not args.dry_run:
            try:
                register_project(proj, version)
            except Exception:
                pass
        if not rep["ok"]:
            all_ok = False

    if args.as_json:
        print(json.dumps(reports if len(reports) > 1 else reports[0], indent=2, ensure_ascii=False))
    else:
        for rep in reports:
            tag = "DRY-RUN" if rep["dry_run"] else ("OK" if rep["ok"] else "FAIL")
            print(f"[upgrade:{rep['mode']}] {tag} — {rep['project']}")
            for a in rep["actions"]:
                print(f"  + {a}")
            for w in rep["warnings"]:
                print(f"  ! WARN: {w}")
            for e in rep["errors"]:
                print(f"  x ERROR: {e}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())

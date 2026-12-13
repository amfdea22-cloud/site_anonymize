#!/usr/bin/env python3
"""
SDD Orchestrator v6.6.0 - Deterministic Task Board & Status Tracker
Le docs/sdd/TASKS.md (com fallback/enriquecimento via .blast-radius.json e .sdd-state.json)
e exibe as tasks em aberto e concluidas em formato de tabela Markdown.

Uso:
  python scripts/task_tracker.py
  python scripts/task_tracker.py --filter open
  python scripts/task_tracker.py --filter done
  python scripts/task_tracker.py --milestone M1
  python scripts/task_tracker.py --set-status TASK-001 DONE
"""
import argparse
import os
import json
import re
import sys
from pathlib import Path

DONE_STATUSES = {"DONE", "COMPLETED", "CONCLUIDA", "CONCLUÍDA", "CLOSED", "FINISHED", "X"}
IN_PROGRESS_STATUSES = {"IN_PROGRESS", "IN PROGRESS", "EM ANDAMENTO", "DOING", "ACTIVE"}
BLOCKED_STATUSES = {"BLOCKED", "BLOQUEADA", "IMPEDIDA"}


def normalize_status(raw: str) -> tuple[str, bool]:
    clean = raw.strip().strip("`").strip("*").upper()
    if clean in DONE_STATUSES:
        return "DONE", True
    if clean in IN_PROGRESS_STATUSES:
        return "IN_PROGRESS", False
    if clean in BLOCKED_STATUSES:
        return "BLOCKED", False
    return "OPEN", False


def write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, path)


def load_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def parse_tasks(tasks_md: Path, blast_radius: dict, state: dict) -> list[dict]:
    tasks: dict[str, dict] = {}
    completed_in_state = {t.upper() for t in state.get("completed_tasks", [])}

    if tasks_md.exists():
        lines = tasks_md.read_text(encoding="utf-8", errors="ignore").splitlines()
        table_row_re = re.compile(r"^\|\s*(TASK-\d+)\s*\|(.+)\|$", re.IGNORECASE)
        checkbox_re = re.compile(r"^[-*]\s*\[( |x|X)\]\s*\**(TASK-\d+)\**[:\s-]+(.+)$", re.IGNORECASE)

        for line in lines:
            stripped = line.strip()
            m_row = table_row_re.match(stripped)
            if m_row:
                task_id = m_row.group(1).upper()
                cells = [c.strip() for c in m_row.group(2).split("|")]
                # Esperado: Milestone | Tarefa | Risk Tier | Tags | Status | Blast Radius
                # Ou formato reduzido: Milestone | Tarefa | Risk Tier | Status | Blast Radius
                milestone = cells[0] if len(cells) >= 1 and cells[0] else "-"
                title = cells[1] if len(cells) >= 2 and cells[1] else "-"
                risk_tier = cells[2].strip("`") if len(cells) >= 3 and cells[2] else "MEDIUM"

                if len(cells) >= 6:
                    tags = cells[3]
                    raw_status = cells[4]
                    br_str = cells[5]
                elif len(cells) == 5:
                    tags = "-"
                    raw_status = cells[3]
                    br_str = cells[4]
                elif len(cells) == 4:
                    tags = "-"
                    raw_status = cells[3]
                    br_str = ", ".join(blast_radius.get(task_id, [])) or "-"
                else:
                    tags = "-"
                    raw_status = "OPEN"
                    br_str = ", ".join(blast_radius.get(task_id, [])) or "-"

                norm_status, is_done = normalize_status(raw_status)
                if task_id in completed_in_state:
                    norm_status, is_done = "DONE", True

                tasks[task_id] = {
                    "id": task_id,
                    "milestone": milestone,
                    "title": title,
                    "risk_tier": risk_tier.upper(),
                    "tags": tags,
                    "status": norm_status,
                    "is_done": is_done,
                    "blast_radius": br_str or (", ".join(blast_radius.get(task_id, [])) or "-"),
                }
                continue

            m_chk = checkbox_re.match(stripped)
            if m_chk:
                checked = m_chk.group(1).lower() == "x"
                task_id = m_chk.group(2).upper()
                title = m_chk.group(3).strip()
                is_done = checked or (task_id in completed_in_state)
                tasks[task_id] = {
                    "id": task_id,
                    "milestone": state.get("current_milestone", "M1"),
                    "title": title,
                    "risk_tier": state.get("current_risk_tier", "MEDIUM"),
                    "tags": "-",
                    "status": "DONE" if is_done else "OPEN",
                    "is_done": is_done,
                    "blast_radius": ", ".join(blast_radius.get(task_id, [])) or "-",
                }

    # Enriquece com tasks presentes apenas no .blast-radius.json
    for task_id, files_list in blast_radius.items():
        tid = task_id.upper()
        if tid not in tasks:
            is_done = tid in completed_in_state
            tasks[tid] = {
                "id": tid,
                "milestone": state.get("current_milestone", "M1"),
                "title": "(Definida no .blast-radius.json)",
                "risk_tier": state.get("current_risk_tier", "MEDIUM"),
                "tags": "-",
                "status": "DONE" if is_done else "OPEN",
                "is_done": is_done,
                "blast_radius": ", ".join(files_list) if files_list else "-",
            }

    return [tasks[k] for k in sorted(tasks.keys())]


def set_task_status(tasks_md: Path, state_path: Path, task_id: str, new_status: str) -> int:
    tid = task_id.upper()
    norm_status, is_done = normalize_status(new_status)

    if tasks_md.exists():
        lines = tasks_md.read_text(encoding="utf-8").splitlines()
        updated_lines = []
        found = False
        for line in lines:
            if line.strip().startswith(f"| {tid} ") or line.strip().startswith(f"|{tid}|"):
                parts = line.split("|")
                # parts[0] e parts[-1] sao vazios por causa das bordas '|'
                if len(parts) >= 9:
                    parts[6] = f" `{norm_status}` "
                    found = True
                elif len(parts) == 8:
                    parts[5] = f" `{norm_status}` "
                    found = True
                elif len(parts) == 7:
                    parts[4] = f" `{norm_status}` "
                    found = True
                line = "|".join(parts)
            elif re.match(rf"^[-*]\s*\[( |x|X)\]\s*\**{re.escape(tid)}\**", line.strip(), re.IGNORECASE):
                mark = "x" if is_done else " "
                line = re.sub(r"^([-*]\s*\[)( |x|X)(\])", rf"\g<1>{mark}\g<3>", line, count=1)
                found = True
            updated_lines.append(line)

        if found:
            write_text_atomic(tasks_md, "\n".join(updated_lines) + "\n")

    # Sincroniza completed_tasks em .sdd-state.json
    if state_path.exists():
        state = load_json(state_path, {})
        completed = set(state.get("completed_tasks", []))
        if is_done:
            completed.add(tid)
        else:
            completed.discard(tid)
        state["completed_tasks"] = sorted(completed)
        write_text_atomic(state_path, json.dumps(state, indent=2, ensure_ascii=False) + "\n")

    print(f"[TASK-TRACKER] Status de `{tid}` atualizado para `{norm_status}`.")
    return 0


def render_table(items: list[dict], empty_msg: str) -> str:
    if not items:
        return f"_{empty_msg}_\n"
    header = (
        "| ID | Milestone | Tarefa | Risk Tier | Status | Blast Radius |\n"
        "| :--- | :--- | :--- | :--- | :--- | :--- |\n"
    )
    rows = []
    for t in items:
        br = t["blast_radius"].replace("|", ", ").strip("`")
        title = t["title"].replace("|", "/")
        rows.append(
            f"| `{t['id']}` | {t['milestone']} | {title} | `{t['risk_tier']}` | `{t['status']}` | `{br}` |"
        )
    return header + "\n".join(rows) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="SDD Deterministic Task Board v6.6.0")
    parser.add_argument("--filter", choices=["all", "open", "done"], default="all", help="Filtrar tasks por status")
    parser.add_argument("--milestone", type=str, default=None, help="Filtrar por milestone (ex: M1)")
    parser.add_argument("--risk", type=str, default=None, help="Filtrar por Risk Tier (LOW, MEDIUM, HIGH, CRITICAL)")
    parser.add_argument("--set-status", nargs=2, metavar=("TASK_ID", "STATUS"), default=None, help="Atualiza status de uma task (ex: TASK-001 DONE)")
    parser.add_argument("--json", action="store_true", help="Saida em formato JSON")
    args = parser.parse_args()

    tasks_md = Path("docs/sdd/TASKS.md")
    br_path = Path("docs/sdd/.blast-radius.json")
    state_path = Path("docs/sdd/.sdd-state.json")

    if args.set_status:
        return set_task_status(tasks_md, state_path, args.set_status[0], args.set_status[1])

    state = load_json(state_path, {"project_name": "PROJECT"})
    blast_radius = load_json(br_path, {})
    all_tasks = parse_tasks(tasks_md, blast_radius, state)

    if args.milestone:
        all_tasks = [t for t in all_tasks if t["milestone"].upper() == args.milestone.upper()]
    if args.risk:
        all_tasks = [t for t in all_tasks if t["risk_tier"].upper() == args.risk.upper()]

    open_tasks = [t for t in all_tasks if not t["is_done"]]
    done_tasks = [t for t in all_tasks if t["is_done"]]

    if args.json:
        print(
            json.dumps(
                {
                    "project": state.get("project_name", "PROJECT"),
                    "total": len(all_tasks),
                    "open_count": len(open_tasks),
                    "done_count": len(done_tasks),
                    "open_tasks": open_tasks,
                    "done_tasks": done_tasks,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        return 0

    total = len(all_tasks)
    pct = (len(done_tasks) / total * 100.0) if total > 0 else 0.0

    print(f"## Painel de Tasks SDD — {state.get('project_name', 'Projeto')} ({len(done_tasks)}/{total} concluídas — {pct:.1f}%)\n")

    if total == 0:
        print("_Nenhuma task encontrada em `docs/sdd/TASKS.md` ou `docs/sdd/.blast-radius.json`. Execute `/sdd-2` para gerar o plano de tasks._")
        return 0

    if args.filter in ("all", "open"):
        print(f"### Tasks em Aberto ({len(open_tasks)})\n")
        print(render_table(open_tasks, "Nenhuma task em aberto no momento."))

    if args.filter in ("all", "done"):
        print(f"### Tasks Concluídas ({len(done_tasks)})\n")
        print(render_table(done_tasks, "Nenhuma task concluída registrada ainda."))

    return 0


if __name__ == "__main__":
    sys.exit(main())

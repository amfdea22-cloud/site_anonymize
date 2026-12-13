#!/usr/bin/env python3
"""
SDD Orchestrator v6.6.0 - Full Control Plane & Enterprise Software Factory Hub
Servidor web local zero-dependencia (Python stdlib ThreadingHTTPServer + SPA Dark Glassmorphic)
que controla o ciclo completo do SDD Orchestrator:
  1. Multi-Project Portfolio Registry (~/.sdd-hub/projects.json) + Multi-Worktree Switching
  2. Headless CLI Agent Driver (opencode, claude, gemini) com FinOps Tier Routing + Abort (SIGTERM)
  3. Stateless Turn-by-Turn grill-me / Brainstorm Interactive Decision Cards (.pending-question.json)
  4. Inline Artifact & Git Diff Inspector + Visual HITL Gate (Approve / Request Revision)
  5. Task-Level Execution (TASK-XXX) com Git Checkpoints & Rollback em 1 Clique
  6. Monotonic Delta Event Log (docs/sdd/logs/events.jsonl + ?since=seq) + Atomic File Watcher
  7. Seguranca: Token de Sessao Efemero (X-SDD-Token) + Allowlist Estrita de Acoes Tipadas

Uso:
  python scripts/web_hub.py [--port 8000] [--host 127.0.0.1] [--open] [--no-auth]
"""
import argparse
import datetime
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HUB_HOME = Path.home() / ".sdd-hub"
PROJECTS_REGISTRY = HUB_HOME / "projects.json"

ALLOWED_ACTIONS = {
    "run_stage",
    "run_task",
    "rollback_task",
    "answer_grill",
    "approve_gate",
    "reject_gate",
    "run_gate",
    "sync_board",
    "create_worktree",
    "alm_sync",
    "abort_worker",
}

STAGE_PERSONA_MAP = {
    "00a": ("architect", "reasoning", "00a-sdd-prd-grill.md", "docs/PRD.md"),
    "00b": ("architect", "reasoning", "00b-sdd-brownfield-discovery.md", "docs/sdd/ACTIVE_HANDOFF.md"),
    "design": ("ui-ux-designer", "coding", "09-sdd-design-system.md", "DESIGN.md"),
    "00": ("architect", "reasoning", "00-sdd-scaffold.md", "AGENTS.md"),
    "01": ("architect", "reasoning", "01-sdd-plan.md", "docs/sdd/IMPLEMENTATION_PLAN.md"),
    "02": ("architect", "reasoning", "02-sdd-tasks.md", "docs/sdd/TASKS.md"),
    "03": ("tdd-engineer", "coding", "03-sdd-tests.md", "tests/"),
    "04": ("implementer", "coding", "04-sdd-implement.md", "src/"),
    "05": ("devils-advocate", "reasoning", "05-sdd-review.md", "docs/sdd/REVIEW_REPORT.md"),
    "06": ("architect", "fast", "06-stage-commit-and-reset.md", "docs/sdd/ACTIVE_HANDOFF.md"),
    "08": ("architect", "reasoning", "08-sdd-brainstorm-grill.md", "docs/sdd/brainstorms/"),
}


def write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, path)


def write_json_atomic(path: Path, data) -> None:
    write_text_atomic(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def load_json_safe(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def resolve_script(name: str, workspace_dir: Path) -> Path:
    local_script = workspace_dir / "scripts" / name
    if local_script.exists():
        return local_script
    bundled_script = Path(__file__).resolve().parent / name
    return bundled_script


def register_project_in_portfolio(project_dir: Path) -> list[dict]:
    resolved = project_dir.resolve()
    HUB_HOME.mkdir(parents=True, exist_ok=True)
    registry = load_json_safe(PROJECTS_REGISTRY, {"projects": []})
    projects: list[dict] = registry.get("projects", [])
    existing = next((p for p in projects if Path(p["path"]).resolve() == resolved), None)
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    if existing:
        existing["last_opened"] = now_iso
        existing["name"] = resolved.name
    else:
        projects.append(
            {
                "name": resolved.name,
                "path": str(resolved),
                "last_opened": now_iso,
            }
        )
    # Filtra caminhos que ainda existem
    projects = [p for p in projects if Path(p["path"]).exists()]
    write_json_atomic(PROJECTS_REGISTRY, {"projects": projects})
    return projects


def discover_clis() -> dict[str, str | None]:
    return {
        "opencode": shutil.which("opencode"),
        "claude": shutil.which("claude"),
        "gemini": shutil.which("gemini"),
    }


class EventBus:
    """Log monotonico persistido em docs/sdd/logs/events.jsonl + buffer em RAM."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 0
        self._events: list[dict] = []
        self._loaded_for: str | None = None

    def _ensure_loaded(self, workspace_dir: Path) -> None:
        key = str(workspace_dir.resolve())
        if self._loaded_for == key:
            return
        self._events = []
        self._seq = 0
        log_file = workspace_dir / "docs/sdd/logs/events.jsonl"
        if log_file.exists():
            for line in log_file.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]:
                if not line.strip():
                    continue
                try:
                    ev = json.loads(line)
                    self._events.append(ev)
                    self._seq = max(self._seq, int(ev.get("seq", 0)))
                except Exception:
                    pass
        self._loaded_for = key

    def emit(self, workspace_dir: Path, worktree: str, kind: str, message: str, level: str = "info") -> dict:
        with self._lock:
            self._ensure_loaded(workspace_dir)
            self._seq += 1
            ev = {
                "seq": self._seq,
                "ts": time.strftime("%H:%M:%S"),
                "worktree": worktree,
                "kind": kind,
                "level": level,
                "message": message,
            }
            self._events.append(ev)
            if len(self._events) > 500:
                self._events = self._events[-500:]
            try:
                log_file = workspace_dir / "docs/sdd/logs/events.jsonl"
                log_file.parent.mkdir(parents=True, exist_ok=True)
                with open(log_file, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
            except Exception:
                pass
            return ev

    def since(self, workspace_dir: Path, last_seq: int, worktree: str | None = None) -> tuple[int, list[dict]]:
        with self._lock:
            self._ensure_loaded(workspace_dir)
            filtered = [
                e
                for e in self._events
                if e["seq"] > last_seq and (not worktree or worktree == "all" or e.get("worktree") == worktree)
            ]
            return self._seq, filtered


class WorkerPool:
    """Gerencia processos paralelos isolados por (project_path, worktree_name)."""

    def __init__(self, event_bus: EventBus) -> None:
        self._lock = threading.Lock()
        self._workers: dict[str, dict] = {}
        self._bus = event_bus

    def _key(self, workspace_dir: Path, worktree: str) -> str:
        return f"{workspace_dir.resolve()}::{worktree}"

    def status(self, workspace_dir: Path, worktree: str) -> dict:
        with self._lock:
            info = self._workers.get(self._key(workspace_dir, worktree))
            if not info:
                return {"running": False, "label": "idle", "pid": None}
            proc = info.get("proc")
            running = proc is not None and proc.poll() is None
            return {
                "running": running,
                "label": info.get("label", "idle") if running else "idle",
                "pid": proc.pid if running else None,
            }

    def launch(self, workspace_dir: Path, worktree: str, cmd_args: list[str], label: str, on_done=None) -> tuple[bool, str]:
        key = self._key(workspace_dir, worktree)
        with self._lock:
            existing = self._workers.get(key)
            if existing and existing.get("proc") is not None and existing["proc"].poll() is None:
                return False, f"Ja existe um worker ativo ({existing['label']}) neste worktree."
            self._workers[key] = {"proc": None, "label": label}

        def runner():
            self._bus.emit(workspace_dir, worktree, "exec_start", f"$ {' '.join(cmd_args)}", "cmd")
            rc = 1
            try:
                proc = subprocess.Popen(
                    cmd_args,
                    cwd=str(workspace_dir),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    bufsize=1,
                )
                with self._lock:
                    self._workers[key]["proc"] = proc
                assert proc.stdout is not None
                for raw in proc.stdout:
                    line = raw.rstrip()
                    if line:
                        self._bus.emit(workspace_dir, worktree, "stdout", line, "info")
                rc = proc.wait()
                lvl = "ok" if rc == 0 else "warn"
                self._bus.emit(workspace_dir, worktree, "exec_end", f"[{lvl.upper()}] {label} finalizado (exit {rc}).", lvl)
            except Exception as exc:
                self._bus.emit(workspace_dir, worktree, "exec_err", f"[ERROR] {label}: {exc}", "error")
            finally:
                if on_done:
                    try:
                        on_done(rc)
                    except Exception as cb_exc:
                        self._bus.emit(workspace_dir, worktree, "exec_err", f"[CALLBACK ERROR] {cb_exc}", "error")

        threading.Thread(target=runner, daemon=True).start()
        return True, f"Worker iniciado: {label}"

    def abort(self, workspace_dir: Path, worktree: str) -> tuple[bool, str]:
        key = self._key(workspace_dir, worktree)
        with self._lock:
            info = self._workers.get(key)
            proc = info.get("proc") if info else None
            if proc is None or proc.poll() is not None:
                return False, "Nenhum processo ativo para interromper neste worktree."
            label = info.get("label", "worker")
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
            except Exception as exc:
                return False, f"Falha ao encerrar processo: {exc}"
        self._bus.emit(workspace_dir, worktree, "abort", f"[ABORTED] Execucao '{label}' interrompida pelo usuario.", "warn")
        return True, f"Processo '{label}' encerrado."


class ControlPlaneState:
    def __init__(self, initial_project: Path, auth_token: str, require_auth: bool = True) -> None:
        self.lock = threading.Lock()
        self.root_project = initial_project.resolve()
        self.active_worktree = "main"
        self.preferred_cli = "auto"
        self.preferred_tier = "auto"
        self.execution_mode = "supervised"  # supervised | risk_autopilot
        self.auth_token = auth_token
        self.require_auth = require_auth
        self.bus = EventBus()
        self.pool = WorkerPool(self.bus)
        register_project_in_portfolio(self.root_project)

    def active_dir(self) -> Path:
        if self.active_worktree and self.active_worktree != "main":
            wt_candidate = self.root_project / ".worktrees" / self.active_worktree
            if wt_candidate.exists():
                return wt_candidate.resolve()
        return self.root_project

    def select_cli_command(self, stage_id: str, prompt: str) -> tuple[str | None, list[str]]:
        clis = discover_clis()
        chosen = self.preferred_cli
        if chosen == "auto":
            for cand in ("opencode", "claude", "gemini"):
                if clis.get(cand):
                    chosen = cand
                    break
        bin_path = clis.get(chosen) if chosen in clis else None
        if not bin_path:
            return None, []
        if chosen == "opencode":
            return chosen, [bin_path, "run", prompt]
        if chosen == "claude":
            return chosen, [bin_path, "-p", prompt]
        if chosen == "gemini":
            return chosen, [bin_path, "-p", prompt]
        return None, []


class FileWatcher(threading.Thread):
    """Observa alteracoes feitas pelo terminal CLI e notifica o Web Hub em tempo real."""

    def __init__(self, cp: ControlPlaneState) -> None:
        super().__init__(daemon=True)
        self.cp = cp
        self._last_fp = ""

    def _fingerprint(self, wdir: Path) -> str:
        targets = [
            wdir / "AGENTS.md",
            wdir / "DESIGN.md",
            wdir / "docs/PRD.md",
            wdir / "docs/sdd/.sdd-state.json",
            wdir / "docs/sdd/TASKS.md",
            wdir / "docs/sdd/.blast-radius.json",
            wdir / "docs/sdd/.pending-question.json",
            wdir / "docs/sdd/ACTIVE_HANDOFF.md",
            wdir / "docs/sdd/METRICS.json",
        ]
        parts = []
        for p in targets:
            try:
                if p.exists():
                    st = p.stat()
                    parts.append(f"{p.name}:{st.st_mtime_ns}:{st.st_size}")
            except Exception:
                pass
        return "|".join(parts)

    def run(self) -> None:
        while True:
            time.sleep(0.55)
            try:
                wdir = self.cp.active_dir()
                wt = self.cp.active_worktree
                fp = self._fingerprint(wdir)
                if self._last_fp and fp != self._last_fp:
                    self.cp.bus.emit(wdir, wt, "state_changed", "Sincronizacao detectada nos artefatos do repositorio.", "sync")
                self._last_fp = fp
            except Exception:
                pass


INDEX_HTML = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>SDD Orchestrator // Control Plane v6.6.0</title>
  <style>
    :root {
      --bg-canvas: #090D16;
      --bg-sidebar: #0C1220;
      --bg-surface: #111827;
      --bg-surface-elevated: #162033;
      --bg-surface-hover: #1E293B;
      --text-primary: #F8FAFC;
      --text-secondary: #CBD5E1;
      --text-muted: #94A3B8;
      --accent-orange: #F97316;
      --accent-orange-glow: rgba(249, 115, 22, 0.25);
      --accent-cyan: #22D3EE;
      --accent-indigo: #818CF8;
      --semantic-success: #10B981;
      --semantic-warning: #FBBF24;
      --semantic-danger: #F87171;
      --border-subtle: #1E293B;
      --focus-ring: #38BDF8;
      --font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif;
      --font-mono: "JetBrains Mono", "Fira Code", Consolas, monospace;
    }

    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background-color: var(--bg-canvas);
      color: var(--text-primary);
      font-family: var(--font-sans);
      font-size: 14px;
      line-height: 1.5;
      min-height: 100vh;
      display: flex;
    }

    button:focus-visible, a:focus-visible, input:focus-visible, select:focus-visible, textarea:focus-visible {
      outline: 2px solid var(--focus-ring);
      outline-offset: 2px;
    }

    /* Sidebar */
    .sidebar {
      width: 245px;
      background: var(--bg-sidebar);
      border-right: 1px solid var(--border-subtle);
      display: flex;
      flex-direction: column;
      padding: 20px 14px;
      flex-shrink: 0;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 4px 8px 18px 8px;
      border-bottom: 1px solid var(--border-subtle);
      margin-bottom: 16px;
    }
    .brand-icon {
      width: 34px;
      height: 34px;
      border-radius: 8px;
      background: linear-gradient(135deg, #F97316, #22D3EE);
      display: grid;
      place-items: center;
      font-weight: 800;
      color: #090D16;
      font-family: var(--font-mono);
      font-size: 13px;
    }
    .brand-title { font-weight: 700; font-size: 14px; color: var(--text-primary); }
    .brand-sub { font-size: 12px; color: var(--accent-cyan); font-family: var(--font-mono); }

    .nav-list { list-style: none; display: flex; flex-direction: column; gap: 4px; }
    .nav-btn {
      width: 100%;
      background: transparent;
      border: 1px solid transparent;
      color: var(--text-secondary);
      padding: 9px 12px;
      border-radius: 8px;
      text-align: left;
      cursor: pointer;
      font-size: 13.5px;
      font-weight: 500;
      display: flex;
      align-items: center;
      justify-content: space-between;
      transition: all 0.15s ease;
    }
    .nav-btn:hover { background: var(--bg-surface-hover); color: var(--text-primary); }
    .nav-btn.active {
      background: var(--bg-surface-elevated);
      border-color: var(--border-subtle);
      color: var(--text-primary);
      font-weight: 600;
    }
    .sidebar-footer {
      margin-top: auto;
      padding-top: 14px;
      border-top: 1px solid var(--border-subtle);
      font-size: 12px;
      color: var(--text-muted);
      display: flex;
      flex-direction: column;
      gap: 6px;
    }

    /* Main Content */
    .main-wrap {
      flex: 1;
      display: flex;
      flex-direction: column;
      min-width: 0;
    }
    .topbar {
      min-height: 60px;
      border-bottom: 1px solid var(--border-subtle);
      background: rgba(12, 18, 32, 0.92);
      padding: 8px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }
    .breadcrumbs {
      display: flex;
      align-items: center;
      gap: 8px;
      color: var(--text-secondary);
      font-size: 13px;
      flex-wrap: wrap;
    }
    .select-pill {
      background: var(--bg-surface-elevated);
      border: 1px solid var(--border-subtle);
      color: var(--text-primary);
      padding: 4px 8px;
      border-radius: 6px;
      font-family: var(--font-mono);
      font-size: 12px;
      cursor: pointer;
    }
    .badge-mono {
      font-family: var(--font-mono);
      background: var(--bg-surface-elevated);
      border: 1px solid var(--border-subtle);
      padding: 2px 8px;
      border-radius: 6px;
      color: var(--accent-cyan);
      font-size: 12px;
    }
    .topbar-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    .status-online {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      background: rgba(16, 185, 129, 0.14);
      border: 1px solid rgba(16, 185, 129, 0.4);
      color: var(--semantic-success);
      font-weight: 700;
      font-size: 11px;
      padding: 4px 10px;
      border-radius: 999px;
      letter-spacing: 0.04em;
    }
    .dot-live {
      width: 7px; height: 7px; border-radius: 50%;
      background: var(--semantic-success);
    }

    .btn {
      background: var(--bg-surface-elevated);
      border: 1px solid var(--border-subtle);
      color: var(--text-primary);
      padding: 6px 12px;
      border-radius: 7px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.15s ease;
    }
    .btn:hover { background: var(--bg-surface-hover); }
    .btn-primary {
      background: var(--accent-orange);
      border-color: var(--accent-orange);
      color: #090D16;
    }
    .btn-primary:hover { filter: brightness(1.08); }
    .btn-success {
      background: var(--semantic-success);
      border-color: var(--semantic-success);
      color: #090D16;
    }
    .btn-danger {
      background: rgba(248, 113, 113, 0.18);
      border-color: rgba(248, 113, 113, 0.5);
      color: #FCA5A5;
    }
    .btn-danger:hover { background: rgba(248, 113, 113, 0.3); }
    .btn-sm { padding: 4px 9px; font-size: 11.5px; }

    /* Workspace Grid */
    .workspace {
      padding: 20px 24px;
      display: grid;
      grid-template-columns: minmax(0, 1fr) 340px;
      gap: 20px;
      align-items: start;
    }
    @media (max-width: 1140px) {
      .workspace { grid-template-columns: 1fr; }
    }
    .col-main { display: flex; flex-direction: column; gap: 18px; min-width: 0; }
    .col-side { display: flex; flex-direction: column; gap: 18px; }

    .section-label {
      font-size: 13px;
      font-weight: 600;
      color: var(--text-secondary);
      margin-bottom: 10px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }

    .card {
      background: var(--bg-surface);
      border: 1px solid var(--border-subtle);
      border-radius: 12px;
      padding: 16px;
    }
    .card-grill {
      border-color: var(--accent-cyan);
      background: linear-gradient(180deg, rgba(34, 211, 238, 0.08), var(--bg-surface));
    }
    .card-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 12px;
      gap: 8px;
      flex-wrap: wrap;
    }
    .card-title { font-size: 14px; font-weight: 600; color: var(--text-primary); }

    /* Grill-me Decision Options */
    .grill-options {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 10px;
      margin: 12px 0;
    }
    .grill-opt-btn {
      background: var(--bg-surface-elevated);
      border: 1px solid var(--border-subtle);
      border-radius: 9px;
      padding: 11px;
      text-align: left;
      color: var(--text-primary);
      cursor: pointer;
    }
    .grill-opt-btn:hover { border-color: var(--accent-cyan); background: var(--bg-surface-hover); }
    .grill-opt-btn.rec { border-color: var(--semantic-success); }

    /* Top Stats Bar */
    .stats-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 14px;
    }
    @media (max-width: 860px) {
      .stats-grid { grid-template-columns: 1fr; }
    }
    .donut-wrap { display: flex; align-items: center; gap: 14px; }
    .metric-big { font-size: 22px; font-weight: 700; font-variant-numeric: tabular-nums; }
    .metric-sub { font-size: 12px; color: var(--text-muted); }

    .health-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 5px 0;
      font-size: 12.5px;
      color: var(--text-secondary);
    }
    .pill-ok { color: var(--semantic-success); font-weight: 700; font-family: var(--font-mono); }
    .pill-fail { color: var(--semantic-danger); font-weight: 700; font-family: var(--font-mono); }

    /* Live Pipeline Monitor */
    .pipeline-track {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(105px, 1fr));
      gap: 10px;
    }
    .stage-node {
      background: var(--bg-surface-elevated);
      border: 1px solid var(--border-subtle);
      border-radius: 9px;
      padding: 10px 11px;
      text-align: left;
      cursor: pointer;
      color: var(--text-secondary);
      transition: all 0.15s ease;
    }
    .stage-node:hover { border-color: var(--accent-cyan); }
    .stage-node.done { border-color: rgba(16, 185, 129, 0.45); }
    .stage-node.active {
      border-color: var(--accent-orange);
      box-shadow: 0 0 18px var(--accent-orange-glow);
      background: rgba(249, 115, 22, 0.10);
      color: var(--text-primary);
    }
    .stage-num {
      font-family: var(--font-mono);
      font-size: 12px;
      font-weight: 700;
      display: flex;
      justify-content: space-between;
      margin-bottom: 3px;
    }
    .stage-name { font-size: 12px; font-weight: 500; }

    /* Artifact & Diff Inspector */
    .inspector-box {
      background: #070A11;
      border: 1px solid var(--border-subtle);
      border-radius: 8px;
      padding: 12px;
      font-family: var(--font-mono);
      font-size: 12px;
      color: var(--text-secondary);
      max-height: 260px;
      overflow: auto;
      white-space: pre-wrap;
      line-height: 1.5;
    }

    /* CLI Logs Console */
    .console-box {
      background: #070A11;
      border: 1px solid var(--border-subtle);
      border-radius: 8px;
      padding: 12px;
      font-family: var(--font-mono);
      font-size: 12px;
      color: #A5F3FC;
      height: 165px;
      overflow-y: auto;
      white-space: pre-wrap;
      line-height: 1.55;
    }
    .console-input-row {
      display: flex;
      gap: 8px;
      margin-top: 10px;
    }
    .input-dark {
      flex: 1;
      background: #070A11;
      border: 1px solid var(--border-subtle);
      border-radius: 7px;
      padding: 6px 10px;
      color: var(--text-primary);
      font-family: var(--font-mono);
      font-size: 12px;
    }

    /* Task Tracker Table */
    .tabs { display: flex; gap: 8px; margin-bottom: 12px; flex-wrap: wrap; }
    .tab-btn {
      background: transparent;
      border: 1px solid var(--border-subtle);
      color: var(--text-secondary);
      padding: 5px 12px;
      border-radius: 7px;
      font-size: 12.5px;
      font-weight: 600;
      cursor: pointer;
    }
    .tab-btn.active {
      background: var(--bg-surface-hover);
      color: var(--text-primary);
      border-color: var(--accent-cyan);
    }
    .table-wrap { overflow-x: auto; }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
    }
    th {
      text-align: left;
      padding: 9px 10px;
      color: var(--text-muted);
      font-weight: 600;
      border-bottom: 1px solid var(--border-subtle);
      font-size: 12px;
    }
    td {
      padding: 10px;
      border-bottom: 1px solid rgba(30, 41, 59, 0.65);
      vertical-align: middle;
    }
    tr:hover td { background: rgba(30, 41, 59, 0.35); }
    .mono { font-family: var(--font-mono); font-size: 12px; }

    .badge {
      display: inline-block;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
      font-weight: 700;
      font-family: var(--font-mono);
    }
    .risk-CRITICAL { background: rgba(248, 113, 113, 0.18); color: #FCA5A5; border: 1px solid rgba(248, 113, 113, 0.45); }
    .risk-HIGH { background: rgba(251, 146, 60, 0.18); color: #FDBA74; border: 1px solid rgba(251, 146, 60, 0.45); }
    .risk-MEDIUM { background: rgba(56, 189, 248, 0.18); color: #7DD3FC; border: 1px solid rgba(56, 189, 248, 0.45); }
    .risk-LOW { background: rgba(16, 185, 129, 0.18); color: #6EE7B7; border: 1px solid rgba(16, 185, 129, 0.45); }

    .status-OPEN { background: rgba(148, 163, 184, 0.16); color: #CBD5E1; }
    .status-IN_PROGRESS { background: rgba(251, 191, 36, 0.18); color: #FDE68A; border: 1px solid rgba(251, 191, 36, 0.45); }
    .status-DONE { background: rgba(16, 185, 129, 0.18); color: #6EE7B7; border: 1px solid rgba(16, 185, 129, 0.45); }
    .status-BLOCKED { background: rgba(248, 113, 113, 0.18); color: #FCA5A5; }

    /* Right Side Cards */
    .wt-item {
      padding: 10px;
      border-radius: 8px;
      border: 1px solid var(--border-subtle);
      background: var(--bg-surface-elevated);
      margin-bottom: 8px;
      cursor: pointer;
    }
    .wt-item:hover { border-color: var(--accent-cyan); }
    .wt-item.active { border-color: var(--semantic-success); }
    .wt-top { display: flex; justify-content: space-between; align-items: center; font-weight: 600; font-size: 13px; }
    .wt-sub { font-size: 11.5px; color: var(--text-muted); font-family: var(--font-mono); margin-top: 2px; }

    .hidden { display: none !important; }
  </style>
</head>
<body>
  <nav class="sidebar" aria-label="Navegação Principal">
    <div class="brand">
      <div class="brand-icon">SDD</div>
      <div>
        <div class="brand-title">sdd-orchestrator</div>
        <div class="brand-sub">Control Plane v6.6.0</div>
      </div>
    </div>
    <ul class="nav-list">
      <li><button type="button" class="nav-btn active" data-view="dashboard" onclick="setView('dashboard', this)"><span>Dashboard</span></button></li>
      <li><button type="button" class="nav-btn" data-view="pipelines" onclick="setView('pipelines', this)"><span>Pipelines &amp; Gate</span></button></li>
      <li><button type="button" class="nav-btn" data-view="tasks" onclick="setView('tasks', this)"><span>Tasks Board</span></button></li>
      <li><button type="button" class="nav-btn" data-view="inspector" onclick="setView('inspector', this)"><span>Artifacts &amp; Diff</span></button></li>
      <li><button type="button" class="nav-btn" data-view="worktrees" onclick="setView('worktrees', this)"><span>Worktrees</span></button></li>
      <li><button type="button" class="nav-btn" data-view="integrations" onclick="setView('integrations', this)"><span>ALM Integrations</span></button></li>
    </ul>
    <div class="sidebar-footer">
      <div>Modo: <strong id="side-mode" style="color:var(--text-primary)">-</strong></div>
      <div>Risk Tier: <strong id="side-risk" style="color:var(--accent-cyan)">-</strong></div>
      <div>Autonomia:
        <select id="side-exec-mode" class="select-pill" style="margin-top:4px;width:100%;" onchange="updateControlConfig()" aria-label="Modo de Autonomia">
          <option value="supervised">Supervised (All Gates)</option>
          <option value="risk_autopilot">Risk-Tier Auto-Pilot</option>
        </select>
      </div>
    </div>
  </nav>

  <div class="main-wrap">
    <header class="topbar">
      <div class="breadcrumbs">
        <span>Projects /</span>
        <select id="hdr-project-select" class="select-pill" onchange="switchProject(this.value)" aria-label="Projeto Ativo"></select>
        <span>&rsaquo; Worktree:</span>
        <select id="hdr-wt-select" class="select-pill" onchange="switchWorktree(this.value)" aria-label="Worktree Ativo"></select>
        <span>&rsaquo; Branch: <span class="badge-mono" id="hdr-branch">main</span></span>
      </div>
      <div class="topbar-actions">
        <select id="hdr-cli-select" class="select-pill" onchange="updateControlConfig()" aria-label="Driver CLI">
          <option value="auto">CLI: Auto-Detect</option>
          <option value="opencode">CLI: OpenCode</option>
          <option value="claude">CLI: Claude Code</option>
          <option value="gemini">CLI: Gemini CLI</option>
        </select>
        <button type="button" class="btn btn-sm" onclick="apiPost('/api/pipeline/run', {action: 'run_gate'})">Run Eval Gate</button>
        <button type="button" class="btn btn-primary btn-sm" onclick="apiPost('/api/pipeline/run', {action: 'run_stage'})">Executar Etapa Ativa</button>
        <span class="status-online"><span class="dot-live"></span> ONLINE</span>
      </div>
    </header>

    <main class="workspace">
      <div class="col-main">
        <!-- Interactive Grill-Me Decision Card (Visible when pending question exists) -->
        <section id="sec-grill" class="card card-grill hidden" aria-label="Interrogatorio Socratico Grill-Me">
          <div class="card-header">
            <h2 class="card-title" id="grill-title">Decisão Pendente (grill-me)</h2>
            <span class="badge status-IN_PROGRESS" id="grill-turn">Turno 1</span>
          </div>
          <p id="grill-context" class="metric-sub" style="margin-bottom:8px;"></p>
          <p id="grill-question" style="font-weight:600;font-size:14.5px;"></p>
          <div class="grill-options" id="grill-options"></div>
          <form class="console-input-row" onsubmit="submitCustomGrill(event)">
            <label for="grill-custom" class="hidden">Resposta personalizada</label>
            <input id="grill-custom" class="input-dark" type="text" placeholder="Ou escreva uma resposta/diretriz customizada..." />
            <button type="submit" class="btn btn-primary btn-sm">Enviar Resposta</button>
          </form>
        </section>

        <!-- Top Stats Bar -->
        <section id="sec-stats" aria-label="Indicadores Principais">
          <div class="section-label"><span>Top Stats Bar</span></div>
          <div class="stats-grid">
            <article class="card">
              <div class="card-header"><h2 class="card-title">Task Progress</h2></div>
              <div class="donut-wrap">
                <svg width="68" height="68" viewBox="0 0 36 36" aria-hidden="true">
                  <path d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831"
                        fill="none" stroke="#1E293B" stroke-width="3.6" />
                  <path id="donut-arc" stroke-dasharray="0, 100"
                        d="M18 2.0845 a 15.9155 15.9155 0 0 1 0 31.831 a 15.9155 15.9155 0 0 1 0 -31.831"
                        fill="none" stroke="#22D3EE" stroke-width="3.6" stroke-linecap="round" />
                  <text x="18" y="20.5" fill="#F8FAFC" font-size="7.5" font-weight="700" text-anchor="middle" id="donut-text">0%</text>
                </svg>
                <div>
                  <div class="metric-big" id="stat-pct">0.0%</div>
                  <div class="metric-sub" id="stat-counts">0 of 0 tasks done</div>
                </div>
              </div>
            </article>

            <article class="card">
              <div class="card-header"><h2 class="card-title">FinOps Optimizer</h2></div>
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
                <svg width="105" height="46" viewBox="0 0 100 40" aria-hidden="true">
                  <polyline fill="none" stroke="#818CF8" stroke-width="2.5"
                            points="0,32 18,18 36,24 54,10 72,22 88,16 100,26" />
                </svg>
                <div style="text-align:right;">
                  <div style="font-weight:700;color:var(--semantic-success);font-size:13px;">Context -70%</div>
                  <div class="metric-sub" id="stat-finops">Tokens: 0 | $0.00</div>
                  <span class="badge-mono" style="margin-top:4px;display:inline-block;">ACTIVE_HANDOFF.md</span>
                </div>
              </div>
            </article>

            <article class="card">
              <div class="card-header"><h2 class="card-title">Project Health</h2></div>
              <div class="health-row"><span>Governance &amp; Handoff</span><span id="hg-gov" class="pill-ok">CHECK</span></div>
              <div class="health-row"><span>DESIGN.md &amp; WCAG AA</span><span id="hg-design" class="pill-ok">CHECK</span></div>
              <div class="health-row"><span>CONSTITUTION &amp; Gate</span><span id="hg-const" class="pill-ok">CHECK</span></div>
            </article>
          </div>
        </section>

        <!-- Live Pipeline Monitor -->
        <section id="sec-pipeline" class="card" aria-label="Monitor de Pipeline">
          <div class="card-header">
            <h2 class="card-title">Live Pipeline Monitor &amp; HITL Gate</h2>
            <div style="display:flex;gap:8px;">
              <button type="button" class="btn btn-sm" onclick="loadDiffInspector()">Ver Git Diff</button>
              <button type="button" class="btn btn-success btn-sm" onclick="apiPost('/api/pipeline/run', {action: 'approve_gate'})">Aprovar Gate (/sdd-approve)</button>
            </div>
          </div>
          <div class="pipeline-track" id="pipeline-track"></div>
        </section>

        <!-- Inline Artifact & Diff Inspector -->
        <section id="sec-inspector" class="card" aria-label="Inspetor de Artefatos e Diff">
          <div class="card-header">
            <h2 class="card-title" id="inspector-title">Artifact &amp; Diff Inspector (ACTIVE_HANDOFF.md)</h2>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <select id="artifact-select" class="select-pill" onchange="loadArtifact(this.value)" aria-label="Selecionar Artefato"></select>
              <button type="button" class="btn btn-danger btn-sm" onclick="requestGateRevision()">Solicitar Ajuste</button>
            </div>
          </div>
          <div class="inspector-box" id="inspector-box">Selecione um artefato ou etapa para inspecionar antes de aprovar o HITL Gate.</div>
        </section>

        <!-- CLI Logs Console -->
        <section id="sec-console" class="card" aria-label="Console de Logs CLI">
          <div class="card-header">
            <h2 class="card-title">Delta Event Console (<span id="worker-badge" class="mono" style="color:var(--text-muted)">idle</span>)</h2>
            <div style="display:flex;gap:8px;">
              <button type="button" class="btn btn-danger btn-sm" id="btn-abort" onclick="apiPost('/api/worker/abort', {})">Abortar Worker</button>
              <button type="button" class="btn btn-sm" onclick="clearConsole()">Clear View</button>
            </div>
          </div>
          <div class="console-box" id="console-box" role="log" aria-live="polite">Conectado ao Delta Event Log...</div>
        </section>

        <!-- Task Tracker Board -->
        <section id="sec-tasks" class="card" aria-label="Quadro de Tasks">
          <div class="card-header">
            <h2 class="card-title">Task Tracker Board (Execução &amp; Rollback Individual)</h2>
            <span class="metric-sub" id="tasks-summary">0 tasks</span>
          </div>
          <div class="tabs" role="tablist">
            <button type="button" class="tab-btn active" id="tab-open" onclick="setTaskTab('open')">Em Aberto (<span id="cnt-open">0</span>)</button>
            <button type="button" class="tab-btn" id="tab-done" onclick="setTaskTab('done')">Concluídas (<span id="cnt-done">0</span>)</button>
            <button type="button" class="tab-btn" id="tab-all" onclick="setTaskTab('all')">Todas (<span id="cnt-all">0</span>)</button>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Milestone</th>
                  <th>Tarefa</th>
                  <th>Risk Tier</th>
                  <th>Status</th>
                  <th>Blast Radius</th>
                  <th>Controle</th>
                </tr>
              </thead>
              <tbody id="tasks-tbody">
                <tr><td colspan="7" style="color:var(--text-muted);text-align:center;">Carregando tasks...</td></tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>

      <!-- Right Column: Parallel Workspaces & Sync -->
      <aside class="col-side" aria-label="Workspaces Paralelos e Integracoes">
        <div class="section-label"><span>Parallel Workspaces &amp; Sync</span></div>

        <!-- Active Git Worktrees -->
        <section id="sec-worktrees" class="card">
          <div class="card-header">
            <h2 class="card-title">Active Git Worktrees</h2>
          </div>
          <div id="worktrees-list"></div>
          <form class="console-input-row" onsubmit="createWorktree(event)" style="margin-top:10px;">
            <label for="wt-id" class="hidden">ID do Worktree</label>
            <input id="wt-id" class="input-dark" type="text" placeholder="Novo ID (ex: CR-002)" />
            <button type="submit" class="btn btn-sm">+ Worktree</button>
          </form>
        </section>

        <!-- Issue Integration -->
        <section id="sec-integrations" class="card">
          <div class="card-header">
            <h2 class="card-title">Issue Integration</h2>
            <span class="status-online" id="alm-badge">READY</span>
          </div>
          <p class="metric-sub" style="margin-bottom:10px;">
            Provedor: <strong id="alm-provider" style="color:var(--text-primary)">Linear / Redmine / Jira / GitHub</strong><br/>
            Issue Ativa: <span class="badge-mono" id="alm-issue">Nenhuma</span>
          </p>
          <div style="display:flex;flex-direction:column;gap:8px;">
            <div style="display:flex;gap:6px;">
              <select id="alm-prov-select" class="input-dark" aria-label="Provedor ALM">
                <option value="linear">Linear</option>
                <option value="redmine">Redmine</option>
                <option value="jira">Jira</option>
                <option value="github">GitHub</option>
              </select>
              <input id="alm-issue-input" class="input-dark" type="text" placeholder="Ex: ENG-142" aria-label="ID da Issue" />
            </div>
            <div style="display:flex;gap:8px;">
              <button type="button" class="btn btn-sm" style="flex:1;" onclick="syncAlm('pull')">Pull Issue</button>
              <button type="button" class="btn btn-primary btn-sm" style="flex:1;" onclick="syncAlm('dossier')">Gerar Dossiê</button>
            </div>
          </div>
        </section>
      </aside>
    </main>
  </div>

  <script>
    const SDD_TOKEN = ["__SDD_SESSION", "TOKEN__"].join("_");
    let currentTaskTab = 'open';
    let cachedTasks = [];
    let lastEventSeq = 0;
    let activeWorktreeName = 'main';

    function authHeaders() {
      const h = { 'Content-Type': 'application/json' };
      if (SDD_TOKEN) h['X-SDD-Token'] = SDD_TOKEN;
      return h;
    }

    async function apiGet(url) {
      const res = await fetch(url, { headers: authHeaders() });
      return res.json();
    }

    async function apiPost(url, bodyObj) {
      const res = await fetch(url, {
        method: 'POST',
        headers: authHeaders(),
        body: JSON.stringify(bodyObj || {})
      });
      const data = await res.json();
      await pollEvents();
      await refreshAll();
      return data;
    }

    function setView(view, btn) {
      document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');

      const allSections = ['sec-stats', 'sec-pipeline', 'sec-inspector', 'sec-console', 'sec-tasks', 'sec-worktrees', 'sec-integrations'];
      allSections.forEach(id => document.getElementById(id).classList.remove('hidden'));

      if (view === 'tasks') {
        ['sec-stats', 'sec-pipeline', 'sec-inspector'].forEach(id => document.getElementById(id).classList.add('hidden'));
        setTaskTab('all');
      } else if (view === 'pipelines') {
        ['sec-stats', 'sec-tasks'].forEach(id => document.getElementById(id).classList.add('hidden'));
      } else if (view === 'inspector') {
        ['sec-stats', 'sec-tasks'].forEach(id => document.getElementById(id).classList.add('hidden'));
      } else if (view === 'worktrees') {
        ['sec-stats', 'sec-pipeline', 'sec-inspector', 'sec-tasks'].forEach(id => document.getElementById(id).classList.add('hidden'));
      } else if (view === 'integrations') {
        ['sec-stats', 'sec-pipeline', 'sec-inspector', 'sec-tasks'].forEach(id => document.getElementById(id).classList.add('hidden'));
      }
    }

    function setTaskTab(tab) {
      currentTaskTab = tab;
      ['open', 'done', 'all'].forEach(t => {
        document.getElementById('tab-' + t).classList.toggle('active', t === tab);
      });
      renderTasksTable();
    }

    function renderTasksTable() {
      const tbody = document.getElementById('tasks-tbody');
      const openList = cachedTasks.filter(t => t.status !== 'DONE');
      const doneList = cachedTasks.filter(t => t.status === 'DONE');

      document.getElementById('cnt-open').textContent = openList.length;
      document.getElementById('cnt-done').textContent = doneList.length;
      document.getElementById('cnt-all').textContent = cachedTasks.length;

      const total = cachedTasks.length;
      const pct = total > 0 ? Math.round((doneList.length / total) * 1000) / 10 : 0;
      document.getElementById('stat-pct').textContent = pct.toFixed(1) + '%';
      document.getElementById('donut-text').textContent = Math.round(pct) + '%';
      document.getElementById('donut-arc').setAttribute('stroke-dasharray', `${pct}, 100`);
      document.getElementById('stat-counts').textContent = `${doneList.length} of ${total} tasks done`;
      document.getElementById('tasks-summary').textContent = `${doneList.length}/${total} concluídas`;

      let filtered = cachedTasks;
      if (currentTaskTab === 'open') filtered = openList;
      if (currentTaskTab === 'done') filtered = doneList;

      if (filtered.length === 0) {
        tbody.innerHTML = '<tr><td colspan="7" style="color:var(--text-muted);text-align:center;">Nenhuma task nesta visão.</td></tr>';
        return;
      }

      tbody.innerHTML = filtered.map(t => {
        const nextStatus = t.status === 'DONE' ? 'OPEN' : 'DONE';
        const toggleLabel = t.status === 'DONE' ? 'Reabrir' : 'Concluir';
        return `
          <tr>
            <td class="mono" style="color:var(--accent-cyan);font-weight:700;">${t.id}</td>
            <td>${t.milestone}</td>
            <td>${t.title}</td>
            <td><span class="badge risk-${t.risk_tier}">${t.risk_tier}</span></td>
            <td><span class="badge status-${t.status}">${t.status}</span></td>
            <td class="mono" style="color:var(--text-muted);">${t.blast_radius}</td>
            <td style="display:flex;gap:5px;flex-wrap:wrap;">
              ${t.status !== 'DONE' ? `<button type="button" class="btn btn-primary btn-sm" onclick="apiPost('/api/pipeline/run', {action:'run_task', task_id:'${t.id}'})">Run</button>` : ''}
              <button type="button" class="btn btn-sm" onclick="apiPost('/api/tasks/update', {id:'${t.id}', status:'${nextStatus}'})">${toggleLabel}</button>
              <button type="button" class="btn btn-danger btn-sm" onclick="apiPost('/api/pipeline/run', {action:'rollback_task', task_id:'${t.id}'})">Rollback</button>
            </td>
          </tr>
        `;
      }).join('');
    }

    async function loadArtifact(relPath) {
      if (!relPath) return;
      document.getElementById('inspector-title').textContent = `Artifact Inspector (${relPath})`;
      const res = await apiGet('/api/artifact?path=' + encodeURIComponent(relPath));
      document.getElementById('inspector-box').textContent = res.content || res.error || '(Arquivo vazio)';
    }

    async function loadDiffInspector() {
      document.getElementById('inspector-title').textContent = 'Git Diff & Blast Radius Inspector';
      const res = await apiGet('/api/diff');
      document.getElementById('inspector-box').textContent = res.diff || '(Nenhuma alteracao pendente no working tree)';
    }

    async function requestGateRevision() {
      const fb = window.prompt('Descreva o ajuste necessario para reprovar e reexecutar esta etapa:');
      if (fb && fb.trim()) {
        await apiPost('/api/pipeline/run', { action: 'reject_gate', feedback: fb.trim() });
      }
    }

    async function switchProject(projectPath) {
      lastEventSeq = 0;
      document.getElementById('console-box').textContent = '';
      await apiPost('/api/context/select', { project_path: projectPath, worktree: 'main' });
    }

    async function switchWorktree(wtName) {
      lastEventSeq = 0;
      document.getElementById('console-box').textContent = '';
      await apiPost('/api/context/select', { worktree: wtName });
    }

    async function updateControlConfig() {
      const cli = document.getElementById('hdr-cli-select').value;
      const mode = document.getElementById('side-exec-mode').value;
      await apiPost('/api/config', { preferred_cli: cli, execution_mode: mode });
    }

    async function createWorktree(e) {
      e.preventDefault();
      const inp = document.getElementById('wt-id');
      const id = inp.value.trim();
      if (!id) return;
      inp.value = '';
      await apiPost('/api/pipeline/run', { action: 'create_worktree', worktree_id: id });
    }

    async function syncAlm(action) {
      const provider = document.getElementById('alm-prov-select').value;
      const issue = document.getElementById('alm-issue-input').value.trim();
      await apiPost('/api/pipeline/run', { action: 'alm_sync', alm_action: action, provider, issue });
    }

    async function answerGrill(optionId, optionLabel) {
      await apiPost('/api/pipeline/run', { action: 'answer_grill', option_id: optionId, answer: optionLabel });
    }

    async function submitCustomGrill(e) {
      e.preventDefault();
      const inp = document.getElementById('grill-custom');
      const val = inp.value.trim();
      if (!val) return;
      inp.value = '';
      await apiPost('/api/pipeline/run', { action: 'answer_grill', option_id: 'CUSTOM', answer: val });
    }

    function clearConsole() {
      document.getElementById('console-box').textContent = '';
    }

    async function pollEvents() {
      try {
        const data = await apiGet(`/api/events?since=${lastEventSeq}&worktree=${encodeURIComponent(activeWorktreeName)}`);
        if (data.events && data.events.length > 0) {
          const box = document.getElementById('console-box');
          if (lastEventSeq === 0) box.textContent = '';
          let needsRefresh = false;
          for (const ev of data.events) {
            box.textContent += `[${ev.ts}] [${ev.worktree}] ${ev.message}\n`;
            if (ev.kind === 'state_changed' || ev.kind === 'exec_end') needsRefresh = true;
          }
          lastEventSeq = data.latest_seq;
          box.scrollTop = box.scrollHeight;
          if (needsRefresh) await refreshAll();
        }
      } catch (e) {}
    }

    async function refreshAll() {
      try {
        const [status, tasks, worktrees, pipelines, projectsData, artifactsData, grillData] = await Promise.all([
          apiGet('/api/status'),
          apiGet('/api/tasks'),
          apiGet('/api/worktrees'),
          apiGet('/api/pipelines'),
          apiGet('/api/projects'),
          apiGet('/api/artifacts'),
          apiGet('/api/grill')
        ]);

        cachedTasks = tasks;
        activeWorktreeName = status.active_worktree || 'main';

        // Projects dropdown
        const projSel = document.getElementById('hdr-project-select');
        projSel.innerHTML = (projectsData.projects || []).map(p =>
          `<option value="${p.path}" ${p.path === status.root_project ? 'selected' : ''}>${p.name}</option>`
        ).join('');

        // Worktrees dropdown & sidebar list
        const wtSel = document.getElementById('hdr-wt-select');
        wtSel.innerHTML = worktrees.map(w =>
          `<option value="${w.name}" ${w.name === activeWorktreeName ? 'selected' : ''}>${w.name}</option>`
        ).join('');

        document.getElementById('hdr-branch').textContent = status.branch;
        document.getElementById('side-mode').textContent = status.mode.toUpperCase();
        document.getElementById('side-risk').textContent = status.risk_tier;
        document.getElementById('hdr-cli-select').value = status.preferred_cli || 'auto';
        document.getElementById('side-exec-mode').value = status.execution_mode || 'supervised';

        const wb = document.getElementById('worker-badge');
        wb.textContent = status.worker.running ? `RUNNING: ${status.worker.label} (PID ${status.worker.pid})` : 'idle';
        wb.style.color = status.worker.running ? 'var(--accent-orange)' : 'var(--text-muted)';

        document.getElementById('stat-finops').textContent = `Tokens: ${status.finops_tokens} | $${status.finops_cost.toFixed(2)}`;

        document.getElementById('hg-gov').textContent = status.health.governance ? 'PASS ✓' : 'MISSING ✕';
        document.getElementById('hg-gov').className = status.health.governance ? 'pill-ok' : 'pill-fail';
        document.getElementById('hg-design').textContent = status.health.design ? 'PASS ✓' : 'MISSING ✕';
        document.getElementById('hg-design').className = status.health.design ? 'pill-ok' : 'pill-fail';
        document.getElementById('hg-const').textContent = status.health.constitution ? 'PASS ✓' : 'MISSING ✕';
        document.getElementById('hg-const').className = status.health.constitution ? 'pill-ok' : 'pill-fail';

        document.getElementById('alm-provider').textContent = (status.alm_provider || 'none').toUpperCase();
        document.getElementById('alm-issue').textContent = status.alm_issue || 'Nenhuma';

        // Grill-me Decision Card
        const grillSec = document.getElementById('sec-grill');
        if (grillData && grillData.pending && grillData.pending.status === 'awaiting_answer') {
          const pq = grillData.pending;
          grillSec.classList.remove('hidden');
          document.getElementById('grill-turn').textContent = `Turno ${pq.turn || 1} (${(pq.session_type || 'PRD').toUpperCase()})`;
          document.getElementById('grill-context').textContent = pq.context || '';
          document.getElementById('grill-question').textContent = pq.question || '';
          document.getElementById('grill-options').innerHTML = (pq.options || []).map(opt => `
            <button type="button" class="grill-opt-btn ${opt.recommended ? 'rec' : ''}"
                    onclick="answerGrill('${opt.id}', '${(opt.label || '').replace(/'/g, "\\'")}')">
              <div style="font-weight:700;font-size:13px;margin-bottom:3px;">
                [${opt.id}] ${opt.label} ${opt.recommended ? '<span style="color:var(--semantic-success);font-size:11px;">(Recomendado)</span>' : ''}
              </div>
              <div style="font-size:12px;color:var(--text-secondary);">${opt.description || ''}</div>
            </button>
          `).join('');
        } else {
          grillSec.classList.add('hidden');
        }

        // Artifacts dropdown
        const artSel = document.getElementById('artifact-select');
        const prevArt = artSel.value;
        artSel.innerHTML = (artifactsData.artifacts || []).map(a =>
          `<option value="${a}" ${a === prevArt ? 'selected' : ''}>${a}</option>`
        ).join('');
        if (!prevArt && artifactsData.artifacts && artifactsData.artifacts.length > 0) {
          await loadArtifact(artifactsData.artifacts[0]);
        }

        // Pipeline track
        const pTrack = document.getElementById('pipeline-track');
        pTrack.innerHTML = pipelines.map(s => `
          <button type="button" class="stage-node ${s.active ? 'active' : (s.done ? 'done' : '')}"
                  onclick="loadArtifact('${s.artifact}')">
            <div class="stage-num">
              <span>${s.id}</span>
              <span>${s.done ? '✓' : (s.active ? '●' : '')}</span>
            </div>
            <div class="stage-name">${s.name}</div>
          </button>
        `).join('');

        // Worktrees sidebar list
        const wtList = document.getElementById('worktrees-list');
        wtList.innerHTML = worktrees.map(w => `
          <div class="wt-item ${w.name === activeWorktreeName ? 'active' : ''}" onclick="switchWorktree('${w.name}')">
            <div class="wt-top">
              <span>${w.name}</span>
              <span class="badge ${w.name === activeWorktreeName ? 'status-DONE' : 'status-OPEN'}">${w.name === activeWorktreeName ? 'ACTIVE' : 'SWITCH'}</span>
            </div>
            <div class="wt-sub">${w.branch}</div>
          </div>
        `).join('');

        renderTasksTable();
      } catch (err) {}
    }

    refreshAll();
    pollEvents();
    setInterval(pollEvents, 700);
    setInterval(refreshAll, 4500);
  </script>
</body>
</html>
"""


class ControlPlaneHandler(BaseHTTPRequestHandler):
    cp: ControlPlaneState = None  # type: ignore

    def log_message(self, format, *args):
        return

    def _check_auth(self, query_params: dict[str, list[str]]) -> bool:
        if not self.cp.require_auth:
            return True
        hdr_tok = self.headers.get("X-SDD-Token", "")
        qs_tok = (query_params.get("token") or [""])[0]
        return secrets.compare_digest(hdr_tok, self.cp.auth_token) or secrets.compare_digest(qs_tok, self.cp.auth_token)

    def send_json(self, data, status: int = 200) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def send_html(self, content: str, status: int = 200) -> None:
        raw = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if route in ("/", "/index.html"):
            if self.cp.require_auth and not self._check_auth(qs):
                self.send_html(
                    "<h1>403 Forbidden — Token de Sessao Ausente</h1><p>Abra a URL completa com <code>?token=...</code> exibida no terminal do <code>web_hub.py</code>.</p>",
                    403,
                )
                return
            rendered = INDEX_HTML.replace('["__SDD_SESSION", "TOKEN__"].join("_")', json.dumps(self.cp.auth_token if self.cp.require_auth else ""))
            self.send_html(rendered)
            return

        if not self._check_auth(qs):
            self.send_json({"error": "Unauthorized: invalid or missing X-SDD-Token"}, 403)
            return

        if route == "/api/status":
            self.handle_status()
        elif route == "/api/tasks":
            self.handle_tasks()
        elif route == "/api/worktrees":
            self.handle_worktrees()
        elif route == "/api/pipelines":
            self.handle_pipelines()
        elif route == "/api/projects":
            self.handle_projects()
        elif route == "/api/clis":
            self.send_json({"clis": discover_clis(), "preferred": self.cp.preferred_cli})
        elif route == "/api/artifacts":
            self.handle_artifacts_list()
        elif route == "/api/artifact":
            rel = (qs.get("path") or [""])[0]
            self.handle_artifact_read(rel)
        elif route == "/api/diff":
            self.handle_diff()
        elif route == "/api/grill":
            self.handle_grill_get()
        elif route == "/api/events":
            since_seq = int((qs.get("since") or ["0"])[0])
            wt = (qs.get("worktree") or [self.cp.active_worktree])[0]
            latest, evs = self.cp.bus.since(self.cp.active_dir(), since_seq, wt)
            self.send_json({"latest_seq": latest, "events": evs})
        else:
            self.send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        route = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if not self._check_auth(qs):
            self.send_json({"error": "Unauthorized: invalid or missing X-SDD-Token"}, 403)
            return

        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        payload = json.loads(body) if body.strip() else {}

        if route == "/api/tasks/update":
            self.handle_task_update(payload)
        elif route == "/api/pipeline/run":
            self.handle_pipeline_action(payload)
        elif route == "/api/worker/abort":
            ok, msg = self.cp.pool.abort(self.cp.active_dir(), self.cp.active_worktree)
            self.send_json({"success": ok, "message": msg}, 200 if ok else 409)
        elif route == "/api/context/select":
            self.handle_context_select(payload)
        elif route == "/api/config":
            self.handle_config_update(payload)
        elif route == "/api/projects/register":
            self.handle_project_register(payload)
        else:
            self.send_json({"error": "Not found"}, 404)

    def handle_projects(self) -> None:
        reg = load_json_safe(PROJECTS_REGISTRY, {"projects": []})
        self.send_json({"projects": reg.get("projects", []), "active": str(self.cp.root_project)})

    def handle_project_register(self, payload: dict) -> None:
        raw_p = str(payload.get("path", "")).strip()
        if not raw_p or not Path(raw_p).exists():
            self.send_json({"error": "Caminho de projeto invalido"}, 400)
            return
        projs = register_project_in_portfolio(Path(raw_p))
        self.send_json({"success": True, "projects": projs})

    def handle_context_select(self, payload: dict) -> None:
        with self.cp.lock:
            if payload.get("project_path"):
                cand = Path(str(payload["project_path"])).resolve()
                if cand.exists():
                    self.cp.root_project = cand
                    self.cp.active_worktree = "main"
                    register_project_in_portfolio(cand)
            if payload.get("worktree"):
                self.cp.active_worktree = str(payload["worktree"]).strip()
        wdir = self.cp.active_dir()
        self.cp.bus.emit(wdir, self.cp.active_worktree, "context_switch", f"Contexto ativo: {self.cp.root_project.name} [{self.cp.active_worktree}]", "sync")
        self.send_json({"success": True, "root_project": str(self.cp.root_project), "active_worktree": self.cp.active_worktree})

    def handle_config_update(self, payload: dict) -> None:
        with self.cp.lock:
            if payload.get("preferred_cli") in {"auto", "opencode", "claude", "gemini"}:
                self.cp.preferred_cli = payload["preferred_cli"]
            if payload.get("execution_mode") in {"supervised", "risk_autopilot"}:
                self.cp.execution_mode = payload["execution_mode"]
        self.send_json({"success": True, "preferred_cli": self.cp.preferred_cli, "execution_mode": self.cp.execution_mode})

    def handle_status(self) -> None:
        wdir = self.cp.active_dir()
        wt = self.cp.active_worktree
        state = load_json_safe(wdir / "docs/sdd/.sdd-state.json", {})
        metrics = load_json_safe(wdir / "docs/sdd/METRICS.json", {})
        finops = metrics.get("finops", {})
        total_tokens = finops.get("estimated_tokens_in", 0) + finops.get("estimated_tokens_out", 0)

        branch = "main"
        try:
            branch = subprocess.check_output(
                ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(wdir), stderr=subprocess.DEVNULL, text=True
            ).strip()
        except Exception:
            pass

        alm = state.get("alm", {})
        self.send_json(
            {
                "project_name": state.get("project_name", self.cp.root_project.name),
                "root_project": str(self.cp.root_project),
                "active_dir": str(wdir),
                "active_worktree": wt,
                "mode": state.get("mode", "greenfield"),
                "current_stage": state.get("current_stage", 0),
                "current_milestone": state.get("current_milestone", "M1"),
                "risk_tier": state.get("current_risk_tier", "MEDIUM"),
                "preferred_cli": self.cp.preferred_cli,
                "execution_mode": self.cp.execution_mode,
                "worker": self.cp.pool.status(wdir, wt),
                "branch": branch,
                "finops_tokens": total_tokens,
                "finops_cost": float(finops.get("estimated_cost_usd", 0.0)),
                "alm_provider": alm.get("provider", "none"),
                "alm_issue": alm.get("issue_ref", ""),
                "health": {
                    "governance": (wdir / "AGENTS.md").exists() and (wdir / "docs/sdd/ACTIVE_HANDOFF.md").exists(),
                    "design": (wdir / "DESIGN.md").exists(),
                    "constitution": (wdir / "docs/sdd/CONSTITUTION.md").exists(),
                },
            }
        )

    def handle_tasks(self) -> None:
        wdir = self.cp.active_dir()
        tracker = resolve_script("task_tracker.py", wdir)
        if tracker.exists():
            try:
                res = subprocess.run([sys.executable, str(tracker), "--json"], cwd=str(wdir), capture_output=True, text=True, check=True)
                data = json.loads(res.stdout)
                combined = data.get("open_tasks", []) + data.get("done_tasks", [])
                self.send_json(combined)
                return
            except Exception as exc:
                self.cp.bus.emit(wdir, self.cp.active_worktree, "warn", f"Falha ao ler tasks: {exc}", "warn")
        self.send_json([])

    def handle_worktrees(self) -> None:
        items = []
        root_res = self.cp.root_project
        try:
            out = subprocess.check_output(["git", "worktree", "list"], cwd=str(root_res), stderr=subprocess.DEVNULL, text=True)
            for line in out.splitlines():
                parts = line.split()
                if not parts:
                    continue
                wt_path = Path(parts[0]).resolve()
                branch = next((p.strip("[]") for p in parts if p.startswith("[") and p.endswith("]")), "detached")
                name = "main" if wt_path == root_res else wt_path.name
                items.append({"name": name, "branch": branch, "path": str(wt_path)})
        except Exception:
            items = [{"name": "main", "branch": "main", "path": str(root_res)}]
        self.send_json(items)

    def handle_pipelines(self) -> None:
        wdir = self.cp.active_dir()
        stages = [
            {"id": "00a", "name": "PRD Grill", "artifact": "docs/PRD.md"},
            {"id": "00", "name": "Scaffold", "artifact": "AGENTS.md"},
            {"id": "01", "name": "Plan & STRIDE", "artifact": "docs/sdd/IMPLEMENTATION_PLAN.md"},
            {"id": "02", "name": "Tasks & AST", "artifact": "docs/sdd/TASKS.md"},
            {"id": "03", "name": "TDD Red", "artifact": "docs/sdd/ACTIVE_HANDOFF.md"},
            {"id": "04", "name": "Implement", "artifact": "docs/sdd/TASKS.md"},
            {"id": "05", "name": "Devil's Adv.", "artifact": "docs/sdd/REVIEW_REPORT.md"},
            {"id": "06", "name": "Handoff", "artifact": "docs/sdd/DELIVERY_DOSSIER.md"},
        ]
        state = load_json_safe(wdir / "docs/sdd/.sdd-state.json", {"current_stage": 0})
        curr = str(state.get("current_stage", 0))
        if curr == "completed":
            curr_idx = len(stages)
        elif curr in ("prd", "design", "00a", "00b"):
            curr_idx = 0
        else:
            order = ["prd", "0", "1", "2", "3", "4", "5", "6"]
            norm_curr = "0" if curr == "00" else curr
            curr_idx = order.index(norm_curr) if norm_curr in order else 1

        for idx, st in enumerate(stages):
            st["done"] = idx < curr_idx
            st["active"] = idx == curr_idx
        self.send_json(stages)

    def handle_artifacts_list(self) -> None:
        wdir = self.cp.active_dir()
        candidates = [
            "docs/sdd/ACTIVE_HANDOFF.md",
            "docs/PRD.md",
            "DESIGN.md",
            "AGENTS.md",
            "docs/sdd/CONSTITUTION.md",
            "docs/sdd/IMPLEMENTATION_PLAN.md",
            "docs/sdd/THREAT_MODEL.md",
            "docs/sdd/TASKS.md",
            "docs/sdd/REVIEW_REPORT.md",
            "docs/sdd/DELIVERY_DOSSIER.md",
            "docs/sdd/LESSONS_LEARNED.md",
        ]
        existing = [c for c in candidates if (wdir / c).exists()]
        for sub in ("docs/sdd/adrs", "docs/sdd/brainstorms"):
            sdir = wdir / sub
            if sdir.exists():
                for md in sorted(sdir.glob("*.md")):
                    if "TEMPLATE" not in md.name:
                        existing.append(f"{sub}/{md.name}")
        self.send_json({"artifacts": existing})

    def handle_artifact_read(self, rel_path: str) -> None:
        wdir = self.cp.active_dir()
        if not rel_path:
            self.send_json({"error": "Parametro path obrigatorio"}, 400)
            return
        target = (wdir / rel_path).resolve()
        if not str(target).startswith(str(wdir.resolve())) or not target.is_file():
            self.send_json({"error": "Artefato nao encontrado ou fora do escopo do projeto"}, 404)
            return
        self.send_json({"path": rel_path, "content": target.read_text(encoding="utf-8", errors="ignore")})

    def handle_diff(self) -> None:
        wdir = self.cp.active_dir()
        try:
            st = subprocess.check_output(["git", "status", "--short"], cwd=str(wdir), stderr=subprocess.DEVNULL, text=True)
            df = subprocess.check_output(["git", "diff"], cwd=str(wdir), stderr=subprocess.DEVNULL, text=True)
            combined = f"=== GIT STATUS ===\n{st or '(clean)'}\n\n=== GIT DIFF ===\n{df or '(no unstaged diff)'}"
            self.send_json({"diff": combined})
        except Exception as exc:
            self.send_json({"diff": f"(Git indisponivel neste diretorio: {exc})"})

    def handle_grill_get(self) -> None:
        wdir = self.cp.active_dir()
        pending = load_json_safe(wdir / "docs/sdd/.pending-question.json", None)
        session = load_json_safe(wdir / "docs/sdd/.grill-session.json", {"history": []})
        self.send_json({"pending": pending, "session": session})

    def handle_task_update(self, payload: dict) -> None:
        wdir = self.cp.active_dir()
        task_id = re.sub(r"[^A-Z0-9-]", "", str(payload.get("id", "")).strip().upper())
        status = str(payload.get("status", "")).strip().upper()
        if not re.match(r"^TASK-\d+$", task_id) or status not in {"OPEN", "IN_PROGRESS", "BLOCKED", "DONE"}:
            self.send_json({"error": "Parametros id (TASK-NNN) ou status invalidos"}, 400)
            return
        tracker = resolve_script("task_tracker.py", wdir)
        subprocess.run([sys.executable, str(tracker), "--set-status", task_id, status], cwd=str(wdir), check=True)
        self.cp.bus.emit(wdir, self.cp.active_worktree, "task_update", f"[TASK-BOARD] {task_id} -> {status}", "ok")
        self.send_json({"success": True})

    def handle_pipeline_action(self, payload: dict) -> None:
        action = str(payload.get("action", "")).strip()
        if action not in ALLOWED_ACTIONS:
            self.send_json({"error": f"Acao nao permitida: {action}"}, 400)
            return

        wdir = self.cp.active_dir()
        wt = self.cp.active_worktree

        if action == "abort_worker":
            ok, msg = self.cp.pool.abort(wdir, wt)
            self.send_json({"success": ok, "message": msg}, 200 if ok else 409)
            return

        if action == "run_gate":
            eval_gate = resolve_script("eval_gate.py", wdir)
            state = load_json_safe(wdir / "docs/sdd/.sdd-state.json", {"current_stage": 0})
            st_num = str(state.get("current_stage", 0))
            if st_num not in {"0", "1", "2", "3", "4", "5"}:
                st_num = "0"
            ok, msg = self.cp.pool.launch(wdir, wt, [sys.executable, str(eval_gate), "--stage", st_num], f"Eval Gate Stage {st_num}")
            self.send_json({"success": ok, "message": msg}, 200 if ok else 409)
            return

        if action == "sync_board":
            tracker = resolve_script("task_tracker.py", wdir)
            ok, msg = self.cp.pool.launch(wdir, wt, [sys.executable, str(tracker)], "Task Tracker Board")
            self.send_json({"success": ok, "message": msg}, 200 if ok else 409)
            return

        if action == "create_worktree":
            wt_id = re.sub(r"[^a-zA-Z0-9_-]", "", str(payload.get("worktree_id", "")).strip())
            if not wt_id:
                self.send_json({"error": "ID de worktree invalido"}, 400)
                return
            ok, msg = self.cp.pool.launch(
                self.cp.root_project,
                "main",
                ["git", "worktree", "add", "-b", f"feat/{wt_id}", f".worktrees/{wt_id}"],
                f"Create Worktree {wt_id}",
            )
            self.send_json({"success": ok, "message": msg}, 200 if ok else 409)
            return

        if action == "alm_sync":
            alm_action = str(payload.get("alm_action", "dossier")).strip()
            provider = str(payload.get("provider", "linear")).strip()
            issue = str(payload.get("issue", "")).strip()
            alm_sync = resolve_script("alm_sync.py", wdir)
            if alm_action == "pull" and issue:
                ok, msg = self.cp.pool.launch(
                    wdir, wt, [sys.executable, str(alm_sync), "pull", "--provider", provider, "--issue", issue], f"ALM Pull {provider}:{issue}"
                )
            else:
                ok, msg = self.cp.pool.launch(wdir, wt, [sys.executable, str(alm_sync), "dossier"], "ALM Delivery Dossier")
            self.send_json({"success": ok, "message": msg}, 200 if ok else 409)
            return

        if action == "answer_grill":
            opt_id = str(payload.get("option_id", "A")).strip()
            ans_text = str(payload.get("answer", "")).strip()
            pq_path = wdir / "docs/sdd/.pending-question.json"
            sess_path = wdir / "docs/sdd/.grill-session.json"
            pq = load_json_safe(pq_path, {})
            sess = load_json_safe(sess_path, {"history": []})
            sess.setdefault("history", []).append(
                {
                    "turn": pq.get("turn", len(sess.get("history", [])) + 1),
                    "question": pq.get("question", ""),
                    "selected_option": opt_id,
                    "answer": ans_text,
                    "answered_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                }
            )
            write_json_atomic(sess_path, sess)
            if pq:
                pq["status"] = "answered"
                pq["answer"] = ans_text
                write_json_atomic(pq_path, pq)
            self.cp.bus.emit(wdir, wt, "grill_answer", f"[GRILL-ME] Resposta registrada: [{opt_id}] {ans_text}", "ok")
            # Dispara proximo turno automaticamente
            self._launch_active_stage(wdir, wt)
            self.send_json({"success": True, "message": "Resposta registrada e proximo turno acionado."})
            return

        if action == "run_stage":
            ok, msg = self._launch_active_stage(wdir, wt)
            self.send_json({"success": ok, "message": msg}, 200 if ok else 409)
            return

        if action == "run_task":
            task_id = re.sub(r"[^A-Z0-9-]", "", str(payload.get("task_id", "")).strip().upper())
            if not task_id:
                self.send_json({"error": "task_id obrigatorio"}, 400)
                return
            self._save_task_checkpoint(wdir, task_id)
            tracker = resolve_script("task_tracker.py", wdir)
            eval_gate = resolve_script("eval_gate.py", wdir)
            subprocess.run([sys.executable, str(tracker), "--set-status", task_id, "IN_PROGRESS"], cwd=str(wdir), check=True)

            prompt = (
                f"Use a skill sdd-orchestrator em modo headless para executar exclusivamente a {task_id} da Etapa 4. "
                f"Leia docs/sdd/CONSTITUTION.md, docs/sdd/ACTIVE_HANDOFF.md, DESIGN.md e docs/sdd/.blast-radius.json."
            )
            cli_name, cli_cmd = self.cp.select_cli_command("04", prompt)
            if cli_cmd:
                def after_task(rc: int):
                    if rc == 0:
                        g_res = subprocess.run([sys.executable, str(eval_gate), "--stage", "4", "--task", task_id], cwd=str(wdir))
                        if g_res.returncode == 0:
                            subprocess.run([sys.executable, str(tracker), "--set-status", task_id, "DONE"], cwd=str(wdir))
                            self.cp.bus.emit(wdir, wt, "task_done", f"[OK] {task_id} validada pelo eval_gate e marcada como DONE.", "ok")

                ok, msg = self.cp.pool.launch(wdir, wt, cli_cmd, f"{cli_name} -> {task_id}", on_done=after_task)
            else:
                self.cp.bus.emit(wdir, wt, "info", f"[HEADLESS-FALLBACK] Nenhuma CLI externa (opencode/claude/gemini) no PATH; validando {task_id} via eval_gate.py.", "warn")
                ok, msg = self.cp.pool.launch(wdir, wt, [sys.executable, str(eval_gate), "--stage", "4", "--task", task_id], f"Gate {task_id}")
            self.send_json({"success": ok, "message": msg}, 200 if ok else 409)
            return

        if action == "rollback_task":
            task_id = re.sub(r"[^A-Z0-9-]", "", str(payload.get("task_id", "")).strip().upper())
            if not task_id:
                self.send_json({"error": "task_id obrigatorio"}, 400)
                return
            ok, msg = self._rollback_task(wdir, wt, task_id)
            self.send_json({"success": ok, "message": msg}, 200 if ok else 400)
            return

        if action == "approve_gate":
            ok, msg = self._approve_active_gate(wdir, wt)
            self.send_json({"success": ok, "message": msg}, 200 if ok else 400)
            return

        if action == "reject_gate":
            feedback = str(payload.get("feedback", "")).strip()
            state_path = wdir / "docs/sdd/.sdd-state.json"
            state = load_json_safe(state_path, {"current_stage": 0})
            state["status"] = "revision_requested"
            write_json_atomic(state_path, state)
            fb_path = wdir / "docs/sdd/REVIEW_FEEDBACK.md"
            write_text_atomic(
                fb_path,
                f"# REVIEW_FEEDBACK.md — Ajuste Solicitado no HITL Gate\n\n- **Etapa:** {state.get('current_stage')}\n- **Feedback:** {feedback}\n",
            )
            self.cp.bus.emit(wdir, wt, "gate_rejected", f"[HITL GATE] Revisao solicitada: {feedback}", "warn")
            self.send_json({"success": True, "message": "Feedback registrado em REVIEW_FEEDBACK.md"})
            return

    def _launch_active_stage(self, wdir: Path, wt: str) -> tuple[bool, str]:
        state = load_json_safe(wdir / "docs/sdd/.sdd-state.json", {"current_stage": 0})
        raw_st = str(state.get("current_stage", 0))
        stage_key = "00a" if raw_st == "prd" else ("design" if raw_st == "design" else (f"0{raw_st}" if len(raw_st) == 1 else raw_st))
        persona, default_tier, stage_file, _ = STAGE_PERSONA_MAP.get(
            stage_key, ("architect", "reasoning", "00-sdd-scaffold.md", "AGENTS.md")
        )
        tier = default_tier if self.cp.preferred_tier == "auto" else self.cp.preferred_tier
        prompt = (
            f"Acione a skill sdd-orchestrator na etapa {stage_key} ({stage_file}) usando a persona agents/{persona}.md "
            f"(FinOps tier: {tier}). Leia docs/sdd/CONSTITUTION.md, docs/sdd/ACTIVE_HANDOFF.md e docs/sdd/.grill-session.json se existir."
        )
        cli_name, cli_cmd = self.cp.select_cli_command(stage_key, prompt)
        if cli_cmd:
            return self.cp.pool.launch(wdir, wt, cli_cmd, f"{cli_name} [Stage {stage_key} | {persona}]")
        eval_gate = resolve_script("eval_gate.py", wdir)
        st_num = raw_st if raw_st in {"0", "1", "2", "3", "4", "5"} else "0"
        self.cp.bus.emit(
            wdir,
            wt,
            "info",
            f"[CLI-ADAPTER] Nenhum binario (opencode/claude/gemini) encontrado no PATH. Executando verificacao deterministica da Etapa {st_num}.",
            "warn",
        )
        return self.cp.pool.launch(wdir, wt, [sys.executable, str(eval_gate), "--stage", st_num], f"Deterministic Check Stage {st_num}")

    def _save_task_checkpoint(self, wdir: Path, task_id: str) -> None:
        cp_path = wdir / "docs/sdd/.checkpoints.json"
        cps = load_json_safe(cp_path, {})
        head_sha = ""
        try:
            head_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(wdir), stderr=subprocess.DEVNULL, text=True).strip()
        except Exception:
            pass
        cps[task_id] = {
            "head": head_sha,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        write_json_atomic(cp_path, cps)

    def _rollback_task(self, wdir: Path, wt: str, task_id: str) -> tuple[bool, str]:
        br = load_json_safe(wdir / "docs/sdd/.blast-radius.json", {})
        target_files = br.get(task_id, [])
        restored = []
        for rel in target_files:
            f_path = (wdir / rel).resolve()
            if not str(f_path).startswith(str(wdir.resolve())):
                continue
            tracked = subprocess.run(["git", "ls-files", "--error-unmatch", rel], cwd=str(wdir), capture_output=True, text=True).returncode == 0
            if tracked:
                subprocess.run(["git", "reset", "HEAD", "--", rel], cwd=str(wdir), capture_output=True, text=True)
                res = subprocess.run(["git", "checkout", "--", rel], cwd=str(wdir), capture_output=True, text=True)
                if res.returncode == 0:
                    restored.append(rel)
            elif f_path.is_file():
                f_path.unlink()
                restored.append(f"{rel} (untracked removido)")
        tracker = resolve_script("task_tracker.py", wdir)
        if tracker.exists():
            subprocess.run([sys.executable, str(tracker), "--set-status", task_id, "OPEN"], cwd=str(wdir), check=True)
        msg = f"[ROLLBACK] {task_id} revertida para OPEN (arquivos restaurados: {', '.join(restored) if restored else 'nenhum alterado'})."
        self.cp.bus.emit(wdir, wt, "rollback", msg, "warn")
        return True, msg

    def _approve_active_gate(self, wdir: Path, wt: str) -> tuple[bool, str]:
        state_path = wdir / "docs/sdd/.sdd-state.json"
        metrics_path = wdir / "docs/sdd/METRICS.json"
        handoff_path = wdir / "docs/sdd/ACTIVE_HANDOFF.md"

        state = load_json_safe(state_path, {"project_name": wdir.name, "current_stage": 0})
        curr = str(state.get("current_stage", 0))
        eval_gate = resolve_script("eval_gate.py", wdir)

        if curr in {"prd", "design"}:
            target_doc = wdir / ("docs/PRD.md" if curr == "prd" else "DESIGN.md")
            if target_doc.is_file():
                doc_txt = target_doc.read_text(encoding="utf-8", errors="ignore")
                ph = re.findall(r"\b(?:TODO|TBD|FIXME)\b", doc_txt)
                if ph:
                    msg = f"[GATE BLOCKED] Placeholder(s) {sorted(set(ph))} encontrados em {target_doc.name}."
                    self.cp.bus.emit(wdir, wt, "gate_fail", msg, "error")
                    return False, msg

        if curr in {"0", "1", "2", "3", "4", "5"} and eval_gate.exists():
            res = subprocess.run([sys.executable, str(eval_gate), "--stage", curr], cwd=str(wdir), capture_output=True, text=True)
            if res.returncode != 0:
                err_out = (res.stdout + "\n" + res.stderr).strip()
                self.cp.bus.emit(wdir, wt, "gate_fail", f"[GATE BLOCKED] Etapa {curr} reprovada:\n{err_out}", "error")
                return False, f"Eval Gate reprovou a Etapa {curr}."

        transitions = {"prd": 0, "design": 0, "00b": 0, "0": 1, "1": 2, "2": 3, "3": 4, "4": 5, "5": "completed"}
        next_stage = transitions.get(curr, 1)
        state["current_stage"] = next_stage
        state["status"] = "completed" if next_stage == "completed" else "approved_ready_next"
        state.setdefault("history", []).append(
            {
                "approved_stage": curr,
                "approved_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "via": "web_hub_v6",
            }
        )
        write_json_atomic(state_path, state)

        # Regenera ACTIVE_HANDOFF.md compacto
        handoff_txt = (
            f"# ACTIVE_HANDOFF.md — Pacote Seletivo de Contexto da Etapa Ativa\n\n"
            f"- **Projeto:** {state.get('project_name', wdir.name)}\n"
            f"- **Etapa Ativa:** {next_stage} | **Milestone:** {state.get('current_milestone', 'M1')}\n"
            f"- **Risk Tier:** {state.get('current_risk_tier', 'MEDIUM')}\n"
            f"- **Última Aprovação:** Etapa `{curr}` via Control Plane v6.6.0\n\n"
            f"## 1. Objetivo Imediato\n"
            f"Executar a Etapa `{next_stage}` respeitando `docs/sdd/CONSTITUTION.md`, `DESIGN.md` e `docs/sdd/.blast-radius.json`.\n"
        )
        write_text_atomic(handoff_path, handoff_txt)

        # Atualiza METRICS.json
        metrics = load_json_safe(metrics_path, {"total_stages_completed": 0, "first_pass_approvals": 0})
        metrics["total_stages_completed"] = int(metrics.get("total_stages_completed", 0)) + 1
        metrics["first_pass_approvals"] = int(metrics.get("first_pass_approvals", 0)) + 1
        write_json_atomic(metrics_path, metrics)

        msg = f"[HITL GATE APPROVED] Etapa '{curr}' aprovada! Avancado para '{next_stage}' e ACTIVE_HANDOFF.md regenerado."
        self.cp.bus.emit(wdir, wt, "gate_approved", msg, "ok")
        return True, msg


def main() -> int:
    parser = argparse.ArgumentParser(description="SDD Orchestrator v6.6.0 Control Plane Server")
    parser.add_argument("--host", default="127.0.0.1", help="Endereco de bind (padrao: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Porta HTTP (padrao: 8000)")
    parser.add_argument("--project", default=".", help="Diretorio raiz do projeto inicial")
    parser.add_argument("--register", default=None, help="Registra um projeto no portfolio (~/.sdd-hub/projects.json) e sai")
    parser.add_argument("--open", action="store_true", help="Abre automaticamente o navegador com token")
    parser.add_argument("--no-auth", action="store_true", help="Desativa exigencia de token de sessao (apenas dev local)")
    args = parser.parse_args()

    if args.register:
        p_reg = Path(args.register).resolve()
        register_project_in_portfolio(p_reg)
        print(f"[SDD-HUB] Projeto registrado no portfolio: {p_reg}")
        return 0

    token = secrets.token_urlsafe(24)
    cp_state = ControlPlaneState(Path(args.project), auth_token=token, require_auth=not args.no_auth)
    watcher = FileWatcher(cp_state)
    watcher.start()

    class BoundHandler(ControlPlaneHandler):
        cp = cp_state

    bound_port = args.port
    server = None
    for offset in range(11):
        try:
            server = ThreadingHTTPServer((args.host, args.port + offset), BoundHandler)
            bound_port = args.port + offset
            break
        except OSError:
            if offset == 10:
                raise
    assert server is not None
    base_url = f"http://{args.host}:{bound_port}"
    full_url = base_url if args.no_auth else f"{base_url}/?token={token}"

    print("==========================================================")
    print("  SDD Orchestrator v6.6.0 - Full Control Plane Hub")
    print(f"  Dashboard URL : {full_url}")
    print(f"  CLIs Detect.  : {json.dumps({k: bool(v) for k, v in discover_clis().items()})}")
    print("  Pressione Ctrl+C para encerrar.")
    print("==========================================================")
    cp_state.bus.emit(cp_state.active_dir(), cp_state.active_worktree, "startup", f"Control Plane v6.6.0 iniciado em {base_url}", "ok")

    if args.open:
        threading.Timer(0.6, lambda: webbrowser.open(full_url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando SDD Control Plane v6.6.0...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

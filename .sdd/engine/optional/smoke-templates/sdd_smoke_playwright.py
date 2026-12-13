#!/usr/bin/env python3
"""Template opcional de Browser-in-the-Loop leve (Playwright) para SDD Orchestrator v7.3.1.

Como ativar no seu projeto web:
1. Copie este arquivo para `scripts/sdd_smoke.py` no seu projeto.
2. Instale no `.venv` do projeto: `pip install playwright && playwright install chromium`.
3. Configure em `docs/arquitetura.md` (bloco `json sdd-runtime`):
   "smoke_cmd": ["python", "scripts/sdd_smoke.py"],
   "smoke_base_url": "http://127.0.0.1:8000",
   "smoke_default_routes": ["/"],
   "smoke_timeout_sec": 60,
   "smoke_on": "build"

Recursos:
- Reaproveita o servidor se já estiver de pé (ignorando proxy corporativo para localhost).
- Em hosts locais (localhost/127.0.0.1/::1), sobe servidor local sem deadlock de PIPE (DEVNULL + log temporário).
- Isola 1 página limpa por rota (evitando vazamento de listeners) preservando cookies de login no BrowserContext.
- Limpa screenshots obsoletos da story quando o smoke passa.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def is_local_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in LOCAL_HOSTS


def is_server_up(url: str, timeout: float = 1.5) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        opener = NO_PROXY_OPENER if is_local_url(url) else urllib.request.build_opener()
        with opener.open(req, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True
    except Exception:
        return False


def start_local_server_if_needed(base_url: str) -> tuple[subprocess.Popen[bytes] | None, Path | None, object | None]:
    if is_server_up(base_url) or not is_local_url(base_url):
        return None, None, None

    custom_cmd = os.environ.get("SDD_SMOKE_SERVER_CMD", "").strip()
    if custom_cmd:
        cmd = shlex.split(custom_cmd, posix=(os.name != "nt"))
    elif Path("manage.py").is_file():
        parsed = urlparse(base_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 8000
        cmd = [sys.executable, "manage.py", "runserver", f"{host}:{port}", "--noreload"]
    else:
        return None, None, None

    fd, log_path_str = tempfile.mkstemp(prefix="sdd_smoke_srv_", suffix=".log")
    log_path = Path(log_path_str)
    log_handle = os.fdopen(fd, "wb")
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=log_handle,
    )
    deadline = time.time() + 15.0
    while time.time() < deadline:
        if proc.poll() is not None:
            log_handle.flush()
            log_handle.close()
            err = log_path.read_text(encoding="utf-8", errors="replace")[:600]
            try:
                log_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise RuntimeError(f"Servidor local encerrou inesperadamente: {err}")
        if is_server_up(base_url):
            return proc, log_path, log_handle
        time.sleep(0.3)

    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
    log_handle.close()
    try:
        log_path.unlink(missing_ok=True)
    except OSError:
        pass
    raise RuntimeError(f"Timeout aguardando servidor local em {base_url}")


def safe_slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_") or "root"


def normalize_route(path: str) -> str:
    p = path.strip()
    return p if p.startswith("/") else "/" + p


def collect_routes_to_visit(data: dict) -> tuple[list[str], bool]:
    """Retorna (rotas_unicas, usou_fallback_raiz_chutado)."""
    ordered: list[str] = []
    for r in data.get("routes", []):
        if not r.get("parametrized") and r.get("path"):
            p = normalize_route(r["path"])
            if p not in ordered:
                ordered.append(p)
    for comp in data.get("components", []):
        hint = comp.get("route_hint", "")
        if hint and not comp.get("route_hint_parametrized"):
            p = normalize_route(hint)
            if p not in ordered:
                ordered.append(p)
    if not ordered:
        for dr in data.get("default_routes", []):
            p = normalize_route(dr)
            if p not in ordered:
                ordered.append(p)
    if ordered:
        return ordered, False
    return ["/"], True


def maybe_login(context, base_url: str, nav_timeout_ms: int) -> None:
    login_path = os.environ.get("SDD_SMOKE_LOGIN_URL", "").strip()
    user = os.environ.get("SDD_SMOKE_USER", "").strip()
    pwd = os.environ.get("SDD_SMOKE_PASS", "").strip()
    if not (login_path and user and pwd):
        return
    url = login_path if login_path.startswith("http") else f"{base_url}{normalize_route(login_path)}"
    login_page = context.new_page()
    try:
        resp = login_page.goto(url, wait_until="load", timeout=nav_timeout_ms)
        if resp and resp.status >= 400:
            raise RuntimeError(f"Login smoke retornou HTTP {resp.status} em {url}")
        user_sel = os.environ.get("SDD_SMOKE_USER_SELECTOR", "input[name='username'], input[name='email'], input[type='email']")
        pass_sel = os.environ.get("SDD_SMOKE_PASS_SELECTOR", "input[name='password'], input[type='password']")
        btn_sel = os.environ.get("SDD_SMOKE_SUBMIT_SELECTOR", "button[type='submit'], input[type='submit']")
        login_page.locator(user_sel).first.fill(user)
        login_page.locator(pass_sel).first.fill(pwd)
        login_page.locator(btn_sel).first.click()
        try:
            login_page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            login_page.wait_for_load_state("load", timeout=nav_timeout_ms)
    finally:
        login_page.close()


def cleanup_story_screenshots(failures_dir: Path, story: str) -> None:
    if not failures_dir.is_dir():
        return
    for old_png in failures_dir.glob(f"{safe_slug(story)}-*.png"):
        try:
            old_png.unlink()
        except OSError:
            pass


def main() -> int:
    targets_path = Path(os.environ.get("SDD_SMOKE_TARGETS", ".sdd/state/.sdd-smoke-targets.json"))
    if not targets_path.is_file():
        print(f"[sdd_smoke] Arquivo de alvos ausente: {targets_path}", file=sys.stderr)
        return 1

    data = json.loads(targets_path.read_text(encoding="utf-8"))
    story = data.get("story", "US-XXX")
    base_url = (os.environ.get("SDD_SMOKE_BASE_URL") or data.get("base_url") or "http://127.0.0.1:8000").rstrip("/")
    failures_dir = Path(os.environ.get("SDD_SMOKE_FAILURES_DIR", ".sdd/state/smoke-failures"))
    nav_timeout_ms = int(os.environ.get("SDD_SMOKE_NAV_TIMEOUT_MS", "15000"))

    components = data.get("components", [])
    menus = data.get("menus", [])
    routes_to_visit, guessed_root = collect_routes_to_visit(data)
    has_any_static = any(not r.get("parametrized") for r in data.get("routes", []))

    if not has_any_static and not components and not menus and not data.get("default_routes"):
        print(f"[sdd_smoke] {story}: nenhuma rota estática, componente ou menu para validar. OK.")
        return 0

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[sdd_smoke] Playwright não instalado. Rode: pip install playwright && playwright install chromium", file=sys.stderr)
        return 1

    server_proc = None
    log_path = None
    log_handle = None
    failures: list[str] = []
    warnings: list[str] = []

    try:
        server_proc, log_path, log_handle = start_local_server_if_needed(base_url)
        if not is_server_up(base_url):
            print(f"[sdd_smoke] Servidor inacessível em {base_url}. Defina SDD_SMOKE_SERVER_CMD ou suba o servidor.", file=sys.stderr)
            return 1

        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            try:
                context = browser.new_context(viewport={"width": 1280, "height": 800})
                maybe_login(context, base_url, nav_timeout_ms)
                seen_selectors: set[str] = set()

                for path in routes_to_visit:
                    url = f"{base_url}{path}"
                    console_errors: list[str] = []
                    page_errors: list[str] = []
                    page = context.new_page()
                    try:
                        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                        page.on("pageerror", lambda exc: page_errors.append(str(exc)))

                        resp = page.goto(url, wait_until="load", timeout=nav_timeout_ms)
                        try:
                            page.wait_for_load_state("networkidle", timeout=3000)
                        except Exception:
                            pass

                        status = resp.status if resp else 0
                        route_failed = False

                        if status >= 400 or status == 0:
                            failures.append(f"{path}: HTTP {status}")
                            route_failed = True
                        if console_errors:
                            failures.append(f"{path}: console.error -> {console_errors[0][:200]}")
                            route_failed = True
                        if page_errors:
                            failures.append(f"{path}: pageerror -> {page_errors[0][:200]}")
                            route_failed = True

                        for comp in components:
                            sel = comp.get("selector", "")
                            if sel and page.locator(sel).count() > 0 and page.locator(sel).first.is_visible():
                                seen_selectors.add(sel)

                        if route_failed:
                            failures_dir.mkdir(parents=True, exist_ok=True)
                            shot = failures_dir / f"{safe_slug(story)}-{safe_slug(path)}.png"
                            page.screenshot(path=str(shot), full_page=True)
                    finally:
                        page.close()

                for comp in components:
                    sel = comp.get("selector", "")
                    if sel and sel not in seen_selectors:
                        if guessed_root:
                            warnings.append(
                                f"WARN_SMOKE_COMPONENT_UNVERIFIED: '{comp.get('identifier')}' ({sel}) não estava em '/'. "
                                "Configure smoke_default_routes em docs/arquitetura.md ou informe a rota no identificador ex.: 'Filtro (/chamados/)'."
                            )
                        else:
                            failures.append(f"Componente '{comp.get('identifier')}' ({sel}) não visível nas rotas visitadas ({', '.join(routes_to_visit)}).")
            finally:
                browser.close()
    finally:
        if server_proc is not None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except Exception:
                server_proc.kill()
        if log_handle is not None:
            try:
                log_handle.close()
            except Exception:
                pass
        if log_path is not None:
            try:
                log_path.unlink(missing_ok=True)
            except OSError:
                pass

    for w in warnings:
        print(w)

    if failures:
        print(f"[sdd_smoke] FAIL ({story}):", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1

    cleanup_story_screenshots(failures_dir, story)
    print(f"[sdd_smoke] PASS ({story}): {len(routes_to_visit)} rota(s) e {len(components)} componente(s) validados no navegador.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

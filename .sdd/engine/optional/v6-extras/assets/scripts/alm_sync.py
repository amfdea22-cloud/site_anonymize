#!/usr/bin/env python3
"""
SDD Orchestrator v6.6.0 - ALM / ITSM Evidence Connector & Dossier Generator
Suporta: Linear, Redmine, Jira e GitHub Issues (stdlib apenas).
"""
import argparse
import base64
import datetime
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path


def http_json(url: str, method: str = "GET", headers: dict[str, str] | None = None, payload: dict | None = None) -> dict:
    req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def pull_linear(issue_id: str) -> tuple[str, str]:
    api_key = os.environ.get("LINEAR_API_KEY", "")
    if not api_key:
        raise RuntimeError("LINEAR_API_KEY nao configurada no ambiente.")
    query = (
        "query IssueById($id: String!) { "
        "issue(id: $id) { identifier title description priorityLabel state { name } labels { nodes { name } } } "
        "}"
    )
    res = http_json(
        "https://api.linear.app/graphql",
        method="POST",
        headers={"Authorization": api_key},
        payload={"query": query, "variables": {"id": issue_id}},
    )
    issue = (res.get("data") or {}).get("issue")
    if not issue:
        raise RuntimeError(f"Issue Linear `{issue_id}` nao encontrada: {res.get('errors')}")
    labels = ", ".join(n["name"] for n in (issue.get("labels") or {}).get("nodes", [])) or "Nenhuma"
    title = f"[{issue['identifier']}] {issue['title']}"
    body = (
        f"- **Provedor:** Linear\n"
        f"- **Identificador:** {issue['identifier']}\n"
        f"- **Status:** {(issue.get('state') or {}).get('name', 'N/A')}\n"
        f"- **Prioridade:** {issue.get('priorityLabel', 'N/A')}\n"
        f"- **Labels:** {labels}\n\n"
        f"## Descricao & Criterios Originais\n\n{issue.get('description') or '(Sem descricao)'}\n"
    )
    return title, body


def push_linear(issue_id: str, comment_body: str) -> None:
    api_key = os.environ.get("LINEAR_API_KEY", "")
    if not api_key:
        raise RuntimeError("LINEAR_API_KEY nao configurada no ambiente.")
    lookup = http_json(
        "https://api.linear.app/graphql",
        method="POST",
        headers={"Authorization": api_key},
        payload={"query": "query($id: String!){ issue(id: $id){ id identifier } }", "variables": {"id": issue_id}},
    )
    internal_id = ((lookup.get("data") or {}).get("issue") or {}).get("id")
    if not internal_id:
        raise RuntimeError(f"Nao foi possivel resolver o UUID da issue Linear `{issue_id}`.")
    mutation = (
        "mutation CommentCreate($issueId: String!, $body: String!) { "
        "commentCreate(input: { issueId: $issueId, body: $body }) { success } "
        "}"
    )
    res = http_json(
        "https://api.linear.app/graphql",
        method="POST",
        headers={"Authorization": api_key},
        payload={"query": mutation, "variables": {"issueId": internal_id, "body": comment_body}},
    )
    if not ((res.get("data") or {}).get("commentCreate") or {}).get("success"):
        raise RuntimeError(f"Falha ao comentar no Linear: {res}")


def pull_redmine(issue_id: str) -> tuple[str, str]:
    base_url = os.environ.get("REDMINE_URL", "").rstrip("/")
    api_key = os.environ.get("REDMINE_API_KEY", "")
    if not base_url or not api_key:
        raise RuntimeError("REDMINE_URL e REDMINE_API_KEY sao obrigatorias.")
    res = http_json(f"{base_url}/issues/{issue_id}.json", headers={"X-Redmine-API-Key": api_key})
    issue = res["issue"]
    title = f"[Redmine #{issue['id']}] {issue['subject']}"
    body = (
        f"- **Provedor:** Redmine\n"
        f"- **ID:** #{issue['id']}\n"
        f"- **Projeto:** {issue.get('project', {}).get('name', 'N/A')}\n"
        f"- **Status:** {issue.get('status', {}).get('name', 'N/A')}\n"
        f"- **Prioridade:** {issue.get('priority', {}).get('name', 'N/A')}\n\n"
        f"## Descricao Original\n\n{issue.get('description') or '(Sem descricao)'}\n"
    )
    return title, body


def push_redmine(issue_id: str, comment_body: str) -> None:
    base_url = os.environ.get("REDMINE_URL", "").rstrip("/")
    api_key = os.environ.get("REDMINE_API_KEY", "")
    if not base_url or not api_key:
        raise RuntimeError("REDMINE_URL e REDMINE_API_KEY sao obrigatorias.")
    http_json(
        f"{base_url}/issues/{issue_id}.json",
        method="PUT",
        headers={"X-Redmine-API-Key": api_key},
        payload={"issue": {"notes": comment_body}},
    )


def pull_jira(issue_id: str) -> tuple[str, str]:
    base_url = os.environ.get("JIRA_URL", "").rstrip("/")
    email = os.environ.get("JIRA_EMAIL", "")
    token = os.environ.get("JIRA_API_TOKEN", "")
    if not base_url or not email or not token:
        raise RuntimeError("JIRA_URL, JIRA_EMAIL e JIRA_API_TOKEN sao obrigatorias.")
    auth = base64.b64encode(f"{email}:{token}".encode()).decode()
    res = http_json(f"{base_url}/rest/api/3/issue/{issue_id}", headers={"Authorization": f"Basic {auth}"})
    fields = res.get("fields", {})
    title = f"[Jira {res.get('key')}] {fields.get('summary', '')}"
    body = (
        f"- **Provedor:** Jira\n"
        f"- **Key:** {res.get('key')}\n"
        f"- **Status:** {(fields.get('status') or {}).get('name', 'N/A')}\n\n"
        f"## Payload Bruto de Descricao (ADF)\n\n```json\n{json.dumps(fields.get('description'), indent=2, ensure_ascii=False)}\n```\n"
    )
    return title, body


def push_jira(issue_id: str, comment_body: str) -> None:
    base_url = os.environ.get("JIRA_URL", "").rstrip("/")
    email = os.environ.get("JIRA_EMAIL", "")
    token = os.environ.get("JIRA_API_TOKEN", "")
    if not base_url or not email or not token:
        raise RuntimeError("JIRA_URL, JIRA_EMAIL e JIRA_API_TOKEN sao obrigatorias.")
    auth = base64.b64encode(f"{email}:{token}".encode()).decode()
    adf_payload = {
        "body": {
            "type": "doc",
            "version": 1,
            "content": [{"type": "paragraph", "content": [{"type": "text", "text": comment_body[:30000]}]}],
        }
    }
    http_json(
        f"{base_url}/rest/api/3/issue/{issue_id}/comment",
        method="POST",
        headers={"Authorization": f"Basic {auth}"},
        payload=adf_payload,
    )


def pull_github(issue_id: str) -> tuple[str, str]:
    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPO", "")
    if not token or not repo:
        raise RuntimeError("GITHUB_TOKEN e GITHUB_REPO (owner/repo) sao obrigatorias.")
    res = http_json(
        f"https://api.github.com/repos/{repo}/issues/{issue_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    title = f"[GitHub #{res['number']}] {res['title']}"
    body = f"- **Provedor:** GitHub ({repo})\n- **Status:** {res['state']}\n\n## Descricao\n\n{res.get('body') or ''}\n"
    return title, body


def push_github(issue_id: str, comment_body: str) -> None:
    token = os.environ.get("GITHUB_TOKEN", "")
    repo = os.environ.get("GITHUB_REPO", "")
    if not token or not repo:
        raise RuntimeError("GITHUB_TOKEN e GITHUB_REPO (owner/repo) sao obrigatorias.")
    http_json(
        f"https://api.github.com/repos/{repo}/issues/{issue_id}/comments",
        method="POST",
        headers={"Authorization": f"Bearer {token}"},
        payload={"body": comment_body},
    )


def build_delivery_dossier(out_path: Path) -> None:
    state_file = Path("docs/sdd/.sdd-state.json")
    metrics_file = Path("docs/sdd/METRICS.json")
    state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.exists() else {}
    metrics = json.loads(metrics_file.read_text(encoding="utf-8")) if metrics_file.exists() else {}

    adrs = sorted(p.name for p in Path("docs/sdd/adrs").glob("ADR-*.md") if "TEMPLATE" not in p.name) if Path("docs/sdd/adrs").exists() else []
    try:
        git_log = subprocess.run(["git", "log", "-n", "10", "--oneline"], capture_output=True, text=True).stdout.strip()
    except Exception:
        git_log = ""
    finops = metrics.get("finops", {})

    content = (
        f"# DELIVERY_DOSSIER.md — Pacote de Evidencias & Nota Tecnica\n\n"
        f"- **Projeto:** {state.get('project_name', 'N/A')}\n"
        f"- **Modo:** {state.get('mode', 'N/A')}\n"
        f"- **ALM / Issue:** {state.get('alm', {}).get('provider', 'none')} `{state.get('alm', {}).get('issue_ref', 'N/A')}`\n"
        f"- **Risk Tier:** {state.get('current_risk_tier', 'MEDIUM')}\n"
        f"- **Data de Emissao:** {datetime.datetime.now(datetime.timezone.utc).isoformat()}\n\n"
        f"## 1. Governanca & Conformidade Aplicada\n"
        f"- **Constituicao & Design System:** `docs/sdd/CONSTITUTION.md` + `DESIGN.md`\n"
        f"- **ADRs Vigentes:** {', '.join(adrs) if adrs else 'Nenhum ADR registrado'}\n"
        f"- **SBOM Supply Chain:** `docs/sdd/sbom.cdx.json`\n\n"
        f"## 2. Telemetria de Qualidade & FinOps\n"
        f"- **Etapas Concluidas:** {metrics.get('total_stages_completed', 0)}\n"
        f"- **Aprovacoes de Primeira:** {metrics.get('first_pass_approvals', 0)}\n"
        f"- **Auto-Fix Retries:** {metrics.get('total_auto_fix_retries', 0)}\n"
        f"- **Tokens Estimados (In / Out):** {finops.get('estimated_tokens_in', 0)} / {finops.get('estimated_tokens_out', 0)}\n"
        f"- **Custo Estimado (USD):** ${finops.get('estimated_cost_usd', 0.0):.4f}\n\n"
        f"## 3. Ultimos Commits Rastreaveis\n```text\n{git_log or '(Sem historico git)'}\n```\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(content, encoding="utf-8")
    print(f"[ALM-SYNC] Delivery Dossier gerado em: {out_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="SDD ALM/ITSM Connector & Dossier Generator v6.6.0")
    sub = parser.add_subparsers(dest="command", required=True)

    p_pull = sub.add_parser("pull", help="Importa requisitos de uma issue (Linear, Redmine, Jira, GitHub)")
    p_pull.add_argument("--provider", required=True, choices=["linear", "redmine", "jira", "github"])
    p_pull.add_argument("--issue", required=True)
    p_pull.add_argument("--out", default="docs/sdd/ISSUE_CONTEXT.md")

    p_push = sub.add_parser("push", help="Publica o Delivery Dossier na issue do ALM/ITSM")
    p_push.add_argument("--provider", required=True, choices=["linear", "redmine", "jira", "github"])
    p_push.add_argument("--issue", required=True)
    p_push.add_argument("--dossier", default="docs/sdd/DELIVERY_DOSSIER.md")

    p_dos = sub.add_parser("dossier", help="Gera docs/sdd/DELIVERY_DOSSIER.md localmente")
    p_dos.add_argument("--out", default="docs/sdd/DELIVERY_DOSSIER.md")

    args = parser.parse_args()

    try:
        if args.command == "dossier":
            build_delivery_dossier(Path(args.out))
            return 0

        if args.command == "pull":
            pullers = {"linear": pull_linear, "redmine": pull_redmine, "jira": pull_jira, "github": pull_github}
            title, body = pullers[args.provider](args.issue)
            out_file = Path(args.out)
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(f"# {title}\n\n{body}", encoding="utf-8")
            print(f"[ALM-SYNC: PULL] Contexto importado de {args.provider} ({args.issue}) -> {out_file}")
            return 0

        if args.command == "push":
            dossier_file = Path(args.dossier)
            if not dossier_file.exists():
                build_delivery_dossier(dossier_file)
            text = dossier_file.read_text(encoding="utf-8")
            pushers = {"linear": push_linear, "redmine": push_redmine, "jira": push_jira, "github": push_github}
            pushers[args.provider](args.issue, text)
            print(f"[ALM-SYNC: PUSH] Evidencias publicadas com sucesso em {args.provider} ({args.issue}).")
            return 0
    except Exception as exc:
        print(f"[ALM-SYNC: ERROR] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

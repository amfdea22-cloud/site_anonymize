# Stack Profile: FastAPI + SQLAlchemy + Vue 3 / Tailwind

## 1. Bloco `json sdd-runtime` Padrão
```json sdd-runtime
{
  "language": "pt-BR",
  "project_type": "web",
  "interface_visual": true,
  "routing_mode": "explicit",
  "route_files": ["**/routers/*.py", "**/routes.py", "**/router/index.ts"],
  "test_files": ["**/test_*.py", "**/*.spec.ts", "**/*.test.ts"],
  "migration_globs": ["**/alembic/versions/*.py"],
  "test_cmd_story": ["pytest", "-q"],
  "lint_cmd": [],
  "max_file_lines": 400,
  "agent_models": {"builder": "", "auditor": ""},
  "test_cmd_full": ["pytest", "-q"]
}
```

## 2. Convenções de Arquitetura e Superfície
- **Backend:** `src/api/routers` -> `src/services` -> `src/domain` -> `src/repositories`; Pydantic v2 para validação server-side.
- **Frontend:** `frontend/src/components` alinhado aos tokens de `/DESIGN.md` e atributos `data-sdd="..."` para `COMPONENTE`.
- **Browser-in-the-Loop (Opcional):** Para validar renderização real no navegador, copie `.sdd/engine/optional/smoke-templates/sdd_smoke_playwright.py` para `scripts/sdd_smoke.py` e configure `smoke_cmd` + `smoke_base_url` em `docs/arquitetura.md`.

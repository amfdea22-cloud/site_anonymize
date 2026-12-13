# Stack Profile: Python + Django + DRF + PostgreSQL

## 1. Bloco `json sdd-runtime` Padrão
```json sdd-runtime
{
  "language": "pt-BR",
  "project_type": "web",
  "interface_visual": true,
  "routing_mode": "explicit",
  "route_files": ["**/urls.py"],
  "test_files": ["**/test_*.py", "**/tests.py", "**/tests/*.py"],
  "migration_globs": ["**/migrations/*.py"],
  "test_cmd_story": ["pytest", "-q"],
  "lint_cmd": [],
  "max_file_lines": 400,
  "agent_models": {"builder": "", "auditor": ""},
  "test_cmd_full": ["pytest", "-q"]
}
```

## 2. Convenções de Arquitetura e Superfície
- **Estrutura:** `apps/<dominio>/` separando `serializers.py`, `services.py`, `selectors.py`, `models.py`.
- **UI:** Quando `interface_visual: true`, seguir estritamente `/DESIGN.md`.
- **Segurança & Banco:** CSRF ativo, DRF throttling, `select_related`/`prefetch_related`, migrações imutáveis após commit.
- **Browser-in-the-Loop (Opcional):** Para validar renderização real no navegador, copie `.sdd/engine/optional/smoke-templates/sdd_smoke_playwright.py` para `scripts/sdd_smoke.py` e configure `smoke_cmd` + `smoke_base_url` em `docs/arquitetura.md`.

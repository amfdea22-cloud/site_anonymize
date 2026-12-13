# Stack Profile: Python + Django MVT + Tailwind CSS + Lucide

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
*(Se usar o runner nativo do Django em vez de `pytest`, troque `test_cmd_story` e `test_cmd_full` por `["python", "manage.py", "test"]`.)*

## 2. Convenções de Arquitetura e Superfície
- **Padrão MVT Puro:** Views renderizam templates Django (`render`/`redirect`), formulários usam `django.forms` / `ModelForm` com `{% csrf_token %}` obrigatório.
- **Rotas Nomeadas com Namespace:** Declare `app_name = "<app>"` em `<app>/urls.py` e use `{% url '<app>:<nome>' %}` nos templates. Na `Âncora Verificável`, registre `<app>:<nome>`.
- **Componentes em Telas Existentes:** Para `Tipo: COMPONENTE`, adicione `data-sdd="<identificador>"` no template e use-o como `Âncora Verificável`.
- **Segurança MVT:** Proteja views com `@login_required` / `LoginRequiredMixin` e validação explícita de perfil/permissão no servidor (`403`).
- **Migrações:** Nunca edite arquivos já commitados em `**/migrations/*.py`.
- **Browser-in-the-Loop (Opcional):** Para validar renderização real no navegador, copie `.sdd/engine/optional/smoke-templates/sdd_smoke_playwright.py` para `scripts/sdd_smoke.py` e configure `smoke_cmd` + `smoke_base_url` em `docs/arquitetura.md`.

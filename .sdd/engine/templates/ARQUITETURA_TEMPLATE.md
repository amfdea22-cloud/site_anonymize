# Arquitetura — [Nome do Projeto]

## 1. Stack e Configuração de Runtime
- **Linguagem / Framework:** [Ex: Python 3.14, Django MVT]
- **Banco de Dados:** [Ex: PostgreSQL]
- **Execução Local:** `[comando para subir localmente]`

```json sdd-runtime
{
  "language": "pt-BR",
  "project_type": "web",
  "interface_visual": true,
  "routing_mode": "explicit",
  "route_files": ["**/urls.py"],
  "test_files": ["**/test_*.py", "**/tests.py"],
  "migration_globs": ["**/migrations/*.py"],
  "test_cmd_story": ["pytest", "-q"],
  "test_cmd_full": ["pytest", "-q"],
  "lint_cmd": [],
  "max_file_lines": 400,
  "agent_models": {
    "builder": "",
    "auditor": ""
  },
  "smoke_cmd": [],
  "smoke_base_url": "",
  "smoke_default_routes": [],
  "smoke_timeout_sec": 60,
  "smoke_on": "build"
}
```

## 2. Estrutura de Pastas
- `[pasta/]` — [Responsabilidade]

## 3. Padrões de UI e Navegação (Contrato Canônico)
- **Interface Visual:** `Sim` *(canônico em `/DESIGN.md`)* | `Não` *(CLI/API — `/DESIGN.md` dispensado)*
- **Autoridade Única:** Quando `interface_visual: true`, o arquivo `/DESIGN.md` na **raiz do projeto** é o único documento canônico responsável pelos Padrões de UI e Navegação (paleta, tema, tipografia, biblioteca de componentes/ícones, menu principal e padrão de alertas).
- **Regra de Consistência:** É proibido redefinir tokens visuais, componentes, ícones ou menus fora do `/DESIGN.md`.

## 4. Regras Transversais (Dados e Segurança)
- **Persistência e Migrações:** Migrações já rastreadas no Git são imutáveis; mudanças de schema geram apenas novas migrações.
- **Autenticação / Autorização:** [Mecanismo de proteção no servidor]
- **Proteção de Dados / Erros:** [Validação server-side, sanitização e logs sem dados sensíveis]

## 5. Baseline Existente (Preenchido apenas em `/sdd-discovery`)
- *(Projeto greenfield — sem baseline legado)*

## 6. Decisões Técnicas Registradas
- **[AAAA-MM-DD] [Decisão]:** [Motivo em 1 linha]

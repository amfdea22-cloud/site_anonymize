# Stack Profile: Node.js + TypeScript + Fastify/Nest + PostgreSQL

## 1. Bloco `json sdd-runtime` Padrão
```json sdd-runtime
{
  "language": "pt-BR",
  "project_type": "api",
  "interface_visual": false,
  "routing_mode": "explicit",
  "route_files": ["**/routes/*.ts", "**/controllers/*.ts"],
  "test_files": ["**/*.test.ts", "**/*.spec.ts"],
  "migration_globs": ["**/migrations/*.sql", "**/migrations/*.ts"],
  "test_cmd_story": ["npx", "vitest", "run"],
  "lint_cmd": [],
  "max_file_lines": 400,
  "agent_models": {"builder": "", "auditor": ""},
  "test_cmd_full": ["npx", "vitest", "run"]
}
```

## 2. Convenções de Arquitetura e Superfície
- **Arquitetura:** `controllers` -> `use-cases` -> `entities` -> `repositories` com validação de entrada via `Zod`.
- **Qualidade:** TypeScript `strict: true`, validação server-side em toda rota e testes reais de integração.

# SDD Orchestrator — Agile Vertical Core (v7.3.1)

Orquestrador agnóstico de CLI (OpenCode, Claude, Gemini, Antigravity) para specs enxutas, fatiamento vertical e portões determinísticos.

> **Princípio-Guia:** *Humanos no julgamento, agentes na execução.* Humanos decidem valor, regras e escopo; agentes e portões executam e verificam.

## 1. Idioma e Documentos Vivos
- **Idioma:** Siga `sdd-runtime.language` em `docs/arquitetura.md` (padrão obrigatório: **`pt-BR`**).
1. `docs/visao.md` — Objetivo, perfis, fora de escopo e Glossário (`<= 80` linhas).
2. `docs/requisitos.md` — Backlog único de fatias verticais (`[ ]`, `[~]`, `[x]`).
3. `docs/arquitetura.md` — Stack, `json sdd-runtime`, ref. `/DESIGN.md` (`<= 120` linhas).
4. `/DESIGN.md` — Contrato canônico de UI/Navegação na raiz (se `interface_visual: true`; excl. Seção 4 `<= 90` linhas).
5. `docs/stories/US-XXX.md` — Spec autocontida ativa (`<= 80` linhas excl. `## Adendos`).

## 2. As 5 Leis Invioláveis
1. **Corte Vertical:** Toda story entrega dados + regra + superfície/entrada + teste. Exceção única: `US-000`.
2. **Teto Estrutural:** Máx. `2` novas `ROTA` e `5` critérios BDD (`AC-01..AC-05`, + `AC-AUTH`). Sem subdocs.
3. **Just-in-Time:** Nunca especifique `US-(N+1)` com story aberta ou dependência sem `[x]`.
4. **Contexto Isolado no Build:** Carregue só `arquitetura.md`, `/DESIGN.md` (se UI), `US-XXX.md`, `.sdd-code-map.json`, lições escopadas e arquivos tocados.
5. **Estado Determinístico:** Nunca edite `.sdd-state.json` nem `US-XXX.md` no `build`/`review` (`story_sha256`). Transições só via `eval_gate.py`.

## 3. Roteador de Comandos
Em `/sdd`, leia `.sdd/state/.sdd-state.json` e avance na FSM (`sdd-auditor` apenas em `review`).

| Comando | Estágio | Agente | Ação |
| :--- | :--- | :--- | :--- |
| `/sdd-init` | `stages/00-init.md` | `sdd-builder` | Idioma + docs base + `/DESIGN.md` (`grill-me`) + `doctor`. |
| `/sdd-discovery` | `stages/00b-discovery.md` | `sdd-builder` | Idioma + legado (`discovery.py`) + backlog novo. |
| `/sdd-story` | `stages/01-story.md` | `sdd-builder` | Cadastra (`add-story`) / refina fatia + `lock-story`. |
| `/sdd-build` | `stages/02-build.md` | `sdd-builder` | `impact_analyzer.py`, Manifesto + lições, TDD + `check-build`. |
| `/sdd-review` | `stages/03-review.md` | `sdd-auditor` | Auditoria somente-leitura + `finalize`/`reject-story`. |
| `/sdd-fix` | `stages/04-fix.md` | `sdd-builder` | `fix-start` → debug + regressão + lição → `fix-close`. |

## 4. Agentes, Harness e Extras
- **Agentes:** `sdd-builder` e `sdd-auditor` (cross-model via `agent_models` + `sync-agents`).
- **Harness:** Linter no diff, AST anti-tautologia, `WARN_SELF_MOCK`, `WARN_FILE_BLOAT`, `smoke_cmd` opt-in, `add-lesson` e `stats`.
- **Skills Core:** `grill-me`, `test-driven-development`, `verification-before-completion`, `systematic-debugging`.
- **Extras:** `.sdd/engine/optional/` só sob pedido explícito.

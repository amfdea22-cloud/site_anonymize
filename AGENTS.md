<!-- SDD:BEGIN v7.3.1 -->
# Instruções do Projeto — SDD Orchestrator v7.3.1 (Agile Vertical)

Este repositório utiliza o **SDD Orchestrator v7.3.1**. Antes de executar qualquer tarefa de especificação, implementação, revisão ou correção, leia `.sdd/engine/SKILL.md`.

> **Princípio-Guia:** **Humanos no julgamento, agentes na execução.** Humanos decidem valor, regras de negócio, escopo e exceções; agentes e portões determinísticos assumem execução, verificação e trabalho mecânico.

## Idioma Obrigatório
- Todas as interações, perguntas, revisões e documentações devem usar o idioma configurado em `docs/arquitetura.md` (`sdd-runtime.language`).
- **Padrão obrigatório:** **Português Brasileiro (`pt-BR`)** sempre que não houver outro idioma explicitamente configurado.

## Documentos Canônicos
- `docs/visao.md` — Visão, fora de escopo e Glossário de Domínio (fonte única de nomes).
- `docs/requisitos.md` — Backlog único de fatias verticais (`[ ]`, `[~]`, `[x]`).
- `docs/arquitetura.md` — Stack, bloco `json sdd-runtime` (`language` + testes/rotas) e decisões técnicas.
- `/DESIGN.md` — Autoridade única de Padrões de UI e Navegação (quando `interface_visual: true`).
- `docs/stories/US-XXX.md` — Especificação ativa da fatia (imutável entre `lock-story` e `finalize-story`).

## Comandos e Agentes Nativos
- Agentes nativos: `sdd-builder` (construção/especificação) e `sdd-auditor` (revisão somente-leitura).
- Comandos: `/sdd`, `/sdd-init`, `/sdd-discovery`, `/sdd-story`, `/sdd-build`, `/sdd-review`, `/sdd-fix`.

## Regras Críticas
1. Nunca edite `.sdd/state/.sdd-state.json` diretamente — todas as transições passam por `python .sdd/engine/scripts/eval_gate.py`.
2. Nunca implemente tarefas horizontais sem entrega ponta a ponta (exceto `US-000`).
3. Nunca altere arquivos de migração já rastreados no Git.
<!-- SDD:END -->

## Notas Específicas deste Projeto
*(Adicione aqui convenções particulares do projeto; o upgrade do SDD preserva tudo fora dos marcadores `SDD:BEGIN/END`.)*

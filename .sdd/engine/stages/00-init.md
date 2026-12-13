# Estágio 00: Inicialização de Projeto Greenfield (`/sdd-init`)

- **Papel:** `.sdd/engine/agents/builder.md` (`sdd-builder`)
- **Skill:** `.sdd/engine/bundled-skills/grill-me/SKILL.md`
- **Idioma Obrigatório:** Inicie em **Português Brasileiro (`pt-BR`)** na Pergunta 0 e passe a usar o idioma escolhido pelo usuário em todas as respostas e documentos.

## Fluxo Obrigatório
1. **Verificação de Repositório:**
   - Execute `git rev-parse --is-inside-work-tree`. Se não for um repositório Git, inicialize com `git init` e garanta o bloco gerenciado do `.gitignore` (`.sdd/state/.sdd-state.json`, `.sdd/state/.sdd-code-map.json`, `.sdd/state/.sdd-code-graph.json`, `.sdd/state/.sdd-telemetry.jsonl`, `.sdd/state/.sdd-smoke-targets.json`, `.sdd/state/smoke-failures/`, `.sdd-legacy-backup/`, `design-prototypes/`).
2. **Pergunta 0 — Escolha de Idioma (fora do teto de domínio):**
   - Pergunte qual idioma o usuário prefere para interações, perguntas, revisões e documentação *(padrão recomendado: `pt-BR` — Português Brasileiro; informe se prefere outro como `en-US` ou `es-ES`)*.
3. **Descoberta Enxuta de Domínio (`grill-me`):**
   - Faça **1 pergunta por turno**, teto de **6 a 8 perguntas**, cobrindo apenas:
     1. Problema, objetivo e perfis de usuário.
     2. O que está explicitamente fora de escopo agora.
     3. 3 a 6 termos canônicos do Glossário de Domínio (e seus status).
     4. Primeiras 5 a 8 fatias verticais priorizadas (sem detalhar campos).
     5. Stack, banco de dados e comando de testes (use um perfil em `.sdd/engine/profiles/` se aplicável).
     6. Se o projeto possui interface visual (`interface_visual: true|false`). Se sim, verifique se há protótipos em `design-prototypes/` (`.html`, `.png`, `.jpg`, `.jpeg`, `.webp`): havendo arquivos, inspecione-os primeiro para extrair fielmente paleta, superfícies, tipografia, componentes e estados (Seções 1–3, 5 e 6 de `/DESIGN.md`) — descartando textos/menus/seções fictícias — e confirme apenas o ajuste visual e o menu real do projeto (Seção 4). *(Se houver mais de 3 arquivos, pergunte ao usuário quais 1–3 telas representam a identidade principal; se houver apenas imagens e o modelo ativo não suportar leitura visual, avise o usuário em vez de chutar estilos.)*
   - **Trava:** Proibido perguntar regras detalhadas ou campos de stories futuras.
4. **Geração na Ordem de Análise (usando `.sdd/engine/templates/`, no idioma escolhido):**
   1. `docs/visao.md` (`<= 80` linhas)
   2. `docs/requisitos.md` (iniciando com `US-000` *Walking Skeleton* seguida das fatias verticais)
   3. `docs/arquitetura.md` (`<= 120` linhas, com `"language"` gravado no bloco `json sdd-runtime`)
   4. `/DESIGN.md` na raiz do projeto (somente se `interface_visual: true`; excl. Seção 4 `<= 90` linhas)
5. **Inicialização Determinística e Diagnóstico:**
   - Execute `python .sdd/engine/scripts/eval_gate.py init-state`
   - Execute `python .sdd/engine/scripts/eval_gate.py doctor`
6. **Encerramento:**
   - Exiba o resumo dos arquivos criados (no idioma configurado) e oriente o próximo comando: `/sdd-story US-000`.

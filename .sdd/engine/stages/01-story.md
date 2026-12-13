# Estágio 01: Refinamento Just-in-Time de Story (`/sdd-story`)

- **Papel:** `.sdd/engine/agents/builder.md` (`sdd-builder`)
- **Skill:** `.sdd/engine/bundled-skills/grill-me/SKILL.md`
- **Idioma Obrigatório:** Leia `sdd-runtime.language` em `docs/arquitetura.md` (padrão obrigatório: **Português Brasileiro `pt-BR`**). Conduza todas as perguntas e redija `US-XXX.md` nesse idioma.

## Pré-condições e Seleção / Cadastro Rápido de Fatia
- Leia `.sdd/state/.sdd-state.json`.
  - Se o usuário pediu **apenas para cadastrar/enfileirar** uma nova fatia no backlog (sem iniciar refinamento agora), execute `python .sdd/engine/scripts/eval_gate.py add-story --title "<descrição>" [--priority <Alta|...>] [--depends <US-YYY>]`, informe o ID gerado e encerre sem alterar a story ativa.
  - Caso contrário, se `phase != "idle"`, bloqueie e informe qual story está aberta (oriente `/sdd-build`, `/sdd-review` ou `eval_gate.py unlock-story`).
- Leia `docs/requisitos.md` e resolva o argumento recebido em `/sdd-story`:
  1. **Formato de ID (`US-XXX`):**
     - Se existir em `docs/requisitos.md`: selecione a linha e valide a coluna `Depende de` (se qualquer dependência não estiver `[x]`, bloqueie e avise qual story precisa fechar antes).
     - Se **não existir** em `docs/requisitos.md`: **não cadastre um título chamado `US-XXX`**; bloqueie, informe que o ID não existe e peça se o usuário quis outro ID ou quer passar uma descrição em 1 linha para cadastrar nova fatia.
  2. **Descrição nova (texto livre que não é `US-XXX`):** registre imediatamente no backlog usando `python .sdd/engine/scripts/eval_gate.py add-story --title "<descrição>"` *(nunca edite `docs/requisitos.md` manualmente)* e já inicie a **1ª pergunta do `grill-me`** para o ID gerado no mesmo turno.
  3. **Sem argumento:** selecione a primeira linha `[ ]` cujas dependências estejam `[x]`. Se houver `[ ]` pendentes mas todas bloqueadas por dependências não concluídas, avise quais precisam fechar antes. Se todas estiverem `[x]` (ou o backlog estiver vazio), peça a descrição da próxima fatia em 1 linha, registre via `eval_gate.py add-story` e siga direto para o `grill-me`.

## Fluxo Obrigatório
1. **Refinamento Curto (`grill-me`):**
   - Faça **1 pergunta por turno**, teto de **3 a 5 perguntas**, focando apenas em:
     - Campos obrigatórios, validações e casos de borda.
     - Ponto exato de entrada na navegação (ou `LAYOUT` para `MENU`, `ROOT` para `US-000`).
     - Regras de permissão/perfil (para definir `AC-AUTH`, se aplicável).
     - O que fica explicitamente fora de escopo nesta fatia.
   - **Trava Anti-Chute:** Se na 5ª pergunta restar ambiguidade crítica, proibido assumir regras — proponha dividir a fatia registrando a segunda parte via `eval_gate.py add-story` ou peça 1 decisão final explícita.
2. **Atualização do Glossário (se necessário):**
   - Se surgirem entidades ou status novos, anexe-os na tabela da Seção 4 de `docs/visao.md` antes de espelhá-los na story.
3. **Redação de `docs/stories/US-XXX.md`:**
   - Use `.sdd/engine/templates/STORY_TEMPLATE.md` mantendo a numeração das seções (`## 1.` a `## 5.` + `## Adendos` / `## Addenda`).
   - Cumpra rigorosamente: `<= 80` linhas (excluindo `## Adendos`/`## Addenda`), `<= 2` novas rotas `ROTA` (exceto `US-000`), `<= 5` critérios `AC-01..AC-05` (+ `AC-AUTH` opcional), Seção 5 **sem checkboxes `[ ]`**.
   - Preencha todas as 6 colunas da tabela da Seção 3 usando âncoras verificáveis compatíveis com a stack.
4. **Aprovação Humana e Trava Criptográfica:**
   - Apresente `docs/stories/US-XXX.md` para leitura rápida do usuário (meta: `<= 3 min`).
   - Somente após aprovação explícita do usuário, execute:
     `python .sdd/engine/scripts/eval_gate.py lock-story --story US-XXX`
   - *(O script valida upgrade pendente, tetos/estrutura, calcula `story_sha256`, marca `[~]` em `docs/requisitos.md` e move `phase` para `story_locked`.)*

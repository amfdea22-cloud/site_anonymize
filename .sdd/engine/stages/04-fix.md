# Estágio 04: Correção de Bug e Ajuste Rápido (`/sdd-fix`)

- **Papel:** `.sdd/engine/agents/builder.md` (`sdd-builder`)
- **Skills:** `.sdd/engine/bundled-skills/systematic-debugging/SKILL.md` e `.sdd/engine/bundled-skills/verification-before-completion/SKILL.md`
- **Idioma Obrigatório:** Leia `sdd-runtime.language` em `docs/arquitetura.md` (padrão obrigatório: **Português Brasileiro `pt-BR`**). Conduza diagnóstico, perguntas e relatórios nesse idioma.

## Fluxo Obrigatório
1. **Abertura Segura de Hotfix:**
   - Execute: `python .sdd/engine/scripts/eval_gate.py fix-start --desc "<resumo curto do bug>"`
   - *(Se houver `active_story` em `build` com working tree sujo, o script bloqueia e orienta fazer `git stash`, commit WIP ou branch separada antes de continuar.)*
2. **Diagnóstico e Impacto:**
   - Aplique `systematic-debugging` para localizar a causa raiz com evidência (erro real, log ou teste reproduzindo a falha).
   - Execute `python .sdd/engine/scripts/impact_analyzer.py --files <arquivos_suspeitos>` para mapear efeitos colaterais.
3. **Teste de Regressão + Correção:**
   - Escreva primeiro um teste que reproduza o bug (falhando antes da correção).
   - Corrija a causa raiz respeitando `/DESIGN.md` e o Checklist de 5 Regras de Segurança. Nunca altere migrações já rastreadas no Git.
4. **Sincronia de Especificação (se mudou comportamento observável):**
   - Se o ajuste alterar rota, validação, campo ou elemento de uma story anterior (`US-XXX`):
     - Atualize *in-place* a linha correspondente em `docs/stories/US-XXX.md`.
     - Adicione exatamente 1 linha datada em `## Adendos` / `## Addenda` (`- [AAAA-MM-DD] <mudança objetiva>`).
   - Se o bug for transversal (sem story específica), use `--story NONE`.
5. **Memória Episódica (se for armadilha recorrente):**
   - Se a causa raiz for um erro evitável em futuras fatias, registre 1 lição escopada (`<= 160` chars):
     `python .sdd/engine/scripts/eval_gate.py add-lesson --scope "<glob>" --rule "<regra prática>"`
6. **Fechamento Determinístico:**
   - Execute: `python .sdd/engine/scripts/eval_gate.py fix-close --story <US-XXX|NONE>`
   - *(Exige ao menos 1 arquivo de teste no diff, roda `test_cmd_full` e `smoke_cmd` se ativado em superfície web, valida integridade de `US-XXX.md` se informada, commita apenas os arquivos do fix e limpa `active_fix` preservando eventual `active_story`. Para depuração visual isolada, use `eval_gate.py smoke --story US-XXX`.)*

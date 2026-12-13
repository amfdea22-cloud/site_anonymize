# Estágio 03: Auditoria Independente e Fechamento (`/sdd-review`)

- **Papel:** `.sdd/engine/agents/auditor.md` (`sdd-auditor`, somente-leitura no código)
- **Skill:** `.sdd/engine/bundled-skills/verification-before-completion/SKILL.md`
- **Idioma Obrigatório:** Leia `sdd-runtime.language` em `docs/arquitetura.md` (padrão obrigatório: **Português Brasileiro `pt-BR`**). Toda pergunta, análise, relatório e veredito deve ser escrita nesse idioma.

## Isolamento de Contexto
- Execute via agente nativo `sdd-auditor` (OpenCode/Claude) ou em sessão limpa, lendo exclusivamente os artefatos em disco.

## Fluxo Obrigatório
1. **Verificação Automática de Integridade:**
   - Execute: `python .sdd/engine/scripts/eval_gate.py check-review --story US-XXX`
   - Confirme `phase == "review"`, ausência de `SPEC_TAMPERED`/`AUDITOR_WROTE_CODE`, revise eventuais `WARN_CHECK_ASSERTION`, `WARN_SELF_MOCK`, `WARN_FILE_BLOAT` e as `Lições aplicáveis` exibidas.
2. **Inspeção Direta das 4 Frentes (sem editar nenhum arquivo):**
   - Leia `docs/stories/US-XXX.md`, `/DESIGN.md` (se `interface_visual: true`), `git diff` e os arquivos de teste tocados.
   - **Frente 1 — Superfície:** cada linha do Contrato de Superfície existe no código real e é alcançável pelo usuário.
   - **Frente 2 — Visual:** aderência estrita a `/DESIGN.md` (tokens, layout, ícones, estados vazios e alertas; consulte protótipo da Seção 6 apenas em caso de dúvida visual) e reprovação de qualquer menu, texto, aba ou seção fictícia vazada de `design-prototypes/` fora da story.
   - **Frente 3 — Testes Reais:** cada `AC-XX` e `AC-AUTH` possui asserção real sobre comportamento observável (nenhum mock vazio ou `assert True`).
   - **Frente 4 — Segurança:** conformidade integral com o Checklist Unificado de 5 Regras.
3. **Veredito Transacional:**
   - **Se houver qualquer bloqueador:** liste `arquivo:linha` + motivo objetivo (no idioma configurado) e execute:
     `python .sdd/engine/scripts/eval_gate.py reject-story --story US-XXX --actor auditor --reason "<resumo>"`
     *(Na 3ª reprovação consecutiva, o Circuit Breaker trava em `blocked_human`. Se o erro for um padrão recorrente evitável, registre a lição via `eval_gate.py add-lesson --scope "<glob>" --rule "<regra>"`.)*
   - **Se todas as 4 frentes passarem:** apresente evidência resumida (no idioma configurado) e execute:
     `python .sdd/engine/scripts/eval_gate.py finalize-story --story US-XXX --actor auditor`
     *(Executa suíte completa, marca `[x]` em `docs/requisitos.md`, commita explicitamente, regenera `.sdd-code-map.json` e retorna `phase` para `idle`.)*

# Estágio 02: Implementação Vertical com Contexto Isolado (`/sdd-build`)

- **Papel:** `.sdd/engine/agents/builder.md` (`sdd-builder`)
- **Skills:** `.sdd/engine/bundled-skills/test-driven-development/SKILL.md` e `.sdd/engine/bundled-skills/verification-before-completion/SKILL.md`
- **Idioma Obrigatório:** Leia `sdd-runtime.language` em `docs/arquitetura.md` (padrão obrigatório: **Português Brasileiro `pt-BR`**). Conduza manifestos, perguntas e relatórios nesse idioma.

## Contexto Isolado (Lei 4)
Carregue estritamente:
1. `docs/arquitetura.md`
2. `/DESIGN.md` (se `interface_visual: true`) — *se houver protótipos na Seção 6 (`design-prototypes/`), consulte um arquivo específico apenas sob demanda (ex.: `US-000` ou componente visual inédito), nunca carregue a pasta inteira, nunca edite arquivos dela nem os inclua no Manifesto, e nunca importe textos/menus/seções fictícias*
3. `docs/stories/US-XXX.md` ativa (conforme `.sdd/state/.sdd-state.json`)
4. `.sdd/state/.sdd-code-map.json` (se existir)
5. Os arquivos de código listados no Manifesto.
*Proibido ler stories antigas ou `.sdd/engine/optional/`.*

## Fluxo Obrigatório
1. **Análise de Impacto (condicional):**
   - Se a Seção 3 da story contiver qualquer linha com `Ação` equivalente a `ALTERAR` ou `REMOVER`, execute primeiro:
     `python .sdd/engine/scripts/impact_analyzer.py --story US-XXX`
2. **Manifesto de Arquivos (Obrigatório se `phase == "story_locked"`):**
   - Liste de forma enxuta todos os arquivos que pretende criar ou alterar (modelos, views/serviços, rotas, templates, testes — além dos derivados automaticamente pelo contrato).
   - **Pare e aguarde confirmação explícita do usuário.**
   - Após confirmação, execute:
     `python .sdd/engine/scripts/eval_gate.py approve-files --story US-XXX --human-confirmed --files <lista>`
   - Leia e respeite todas as `Lições aplicáveis (Memória Episódica)` impressas pelo comando antes de escrever código.
3. **Execução Vertical (TDD + `/DESIGN.md` + Segurança):**
   - Escreva primeiro os testes referenciando `AC-01..AC-NN` (e `AC-AUTH`, se presente) com asserções reais.
   - Implemente dados (apenas novas migrações), regra de negócio, rotas, templates e pontos de entrada seguindo `/DESIGN.md` e o Checklist de 5 Regras de Segurança.
   - Se a story tiver linha `Tipo: MENU`, atualize a Seção 4 (`Itens do Menu`) de `/DESIGN.md`.
   - **Nunca edite `docs/stories/US-XXX.md`.** Se descobrir erro na especificação, pare e peça ao usuário para rodar `eval_gate.py unlock-story --story US-XXX --reason "..."`.
4. **Portão Determinístico de Build:**
   - Execute: `python .sdd/engine/scripts/eval_gate.py check-build --story US-XXX`
   - Se retornar `SCOPE_DRIFT` por descoberta legítima de arquivo extra, peça **Aprovação Delta em 1 linha** ao usuário e, após o ok, execute:
     `python .sdd/engine/scripts/eval_gate.py approve-files --story US-XXX --human-confirmed --delta --files <extras>`
     e rode `check-build` novamente.
   - Se `smoke_cmd` estiver ativado e falhar (`SMOKE_FAILED`/`SMOKE_TIMEOUT`), inspecione o erro ou screenshot em `.sdd/state/smoke-failures/`, corrija a tela e revalide com `python .sdd/engine/scripts/eval_gate.py smoke --story US-XXX` antes de rodar `check-build`.
   - Somente com `exit code 0` (`phase: "review"`), encerre o estágio e oriente executar `/sdd-review` (roteado para `sdd-auditor` em contexto limpo).

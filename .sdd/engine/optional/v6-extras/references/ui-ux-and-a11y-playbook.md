# Playbook Profissional de UI/UX, `DESIGN.md` & Acessibilidade (Anti-AI-Slop)

1. **Hierarquia Visual Intencional (3 Níveis):**
   - **Focal Point (1 por tela):** Ação ou métrica primária em destaque (`--accent-primary` ou display typography).
   - **Estrutura Secundária:** Agrupamento lógico por proximidade e borda sutil (`1px solid var(--border-subtle)`), nunca excesso de caixas aninhadas.
   - **Metadados Terciários:** Tipografia menor (`--text-muted`, contraste >= 4.5:1) e alinhamento tabular (`tabular-nums`).
2. **Proibições Explícitas (Anti-AI-Slop):**
   - Nunca usar gradientes roxo/índigo genéricos sem justificativa no `DESIGN.md`.
   - Nunca usar `<div onclick>` ou `<span onclick>`; usar `<button type="button">` ou `<a href="...">`.
   - Nunca omitir estados de carregamento (`aria-busy="true"`), vazio (`empty state` acionável) ou erro (`role="alert"`).
3. **Checklist WCAG 2.1 AA (`design-md-acessivel`):**
   - Contraste texto/fundo >= **4.5:1** (`python scripts/eval_gate.py --check-contrast`).
   - Foco de teclado visível (`:focus-visible`) em todos os controles interativos.
   - Resumo linear em texto corrido descrevendo a hierarquia da página de cima para baixo ao finalizar cada tela.

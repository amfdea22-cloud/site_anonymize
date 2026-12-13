---
name: web-design-guidelines
description: Auditoria de boas praticas de UX Web, ergonomia de formularios, acessibilidade interativa e responsividade.
---

# Checklist de Diretrizes Web & UX (`web-design-guidelines`)

1. **Semântica & Interação:** Toda ação deve ser `<button type="button">` (ou `submit`) e toda navegação deve ser `<a href="...">`. Nunca use `<div>` ou `<span>` clicáveis.
2. **Ergonomia de Formulários:** Todo campo deve possuir `<label for="...">` visível, `autocomplete` apropriado, mensagens de erro associadas via `aria-describedby` e feedback imediato de validação sem apagar os dados digitados.
3. **Foco & Modais:** Mantenha anel de foco `:focus-visible` nítido; em diálogos (`<dialog>`), prenda o foco dentro do modal enquanto aberto e devolva o foco ao botão acionador ao fechar com `Esc`.
4. **Estados Vazios & Carregamento:** Nunca deixe telas em branco; forneça `empty states` orientativos com ação clara e indicadores `aria-busy="true"` durante requisições assíncronas.

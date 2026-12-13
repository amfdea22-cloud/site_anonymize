---
name: frontend-design
description: Criacao de interfaces de alta qualidade estetica e engenharia visual intencional, evitando layouts genericos padrao de IA (Anti-AI-Slop).
---

# Diretrizes de Design Frontend (`frontend-design`)

1. **Aderência Estrita aos Design Tokens:** Leia `DESIGN.md` na raiz do projeto e utilize exclusivamente seus tokens de cor, tipografia e escala espacial. Nunca invente valores hexadecimais soltos no código.
2. **Combate ao "AI Slop":**
   - Evite gradientes roxo/índigo genéricos, sombras difusas exageradas (`shadow-2xl` sem propósito) e excesso de cards aninhados sem hierarquia.
   - Estabeleça um único **Focal Point** claro por tela e diferencie superfícies por degraus sutis de luminância e bordas de `1px`.
3. **Estados Interativos Completos:** Todo controle ou visão de dados deve implementar explicitamente os 6 estados: `default`, `hover`, `focus-visible`, `active`, `disabled` e `loading`/`empty`/`error`.
4. **Tipografia Funcional:** Use fontes display/body conforme `DESIGN.md` e aplique fonte monospace com `tabular-nums` para IDs, datas, métricas e valores monetários.

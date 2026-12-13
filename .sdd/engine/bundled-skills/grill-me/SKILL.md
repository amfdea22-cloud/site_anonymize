# Skill: grill-me (Interrogatório Calibrado)

Entreviste o usuário de forma cirúrgica para eliminar ambiguidades antes de escrever especificações, respeitando rigorosamente o idioma configurado e o orçamento de perguntas do estágio.

## Regras
1. **Idioma Obrigatório (Pergunta 0):** Conduza 100% das perguntas e opções no idioma configurado em `docs/arquitetura.md` (`sdd-runtime.language`; padrão obrigatório: **Português Brasileiro `pt-BR`**). No `/sdd-init` e `/sdd-discovery`, faça a **Pergunta 0** em `pt-BR` confirmando o idioma preferido antes de contar o orçamento de perguntas de domínio.
2. **Uma pergunta por turno:** Nunca despeje questionários longos de uma só vez.
3. **Opções concretas:** Sempre que possível, proponha a recomendação padrão entre parênteses para acelerar a resposta.
4. **Orçamento Estrito (perguntas de domínio):**
   - Em `/sdd-init`: máximo **6 a 8 perguntas** (visão, fora de escopo, glossário, backlog, stack e visual base).
   - Em `/sdd-discovery`: máximo **5 perguntas** (foco nas evoluções novas).
   - Em `/sdd-story`: máximo **3 a 5 perguntas** (campos, bordas, ponto de entrada e permissão).
5. **Trava Anti-Chute:** Se atingir o teto de perguntas e restar ambiguidade crítica de regra ou escopo, é **proibido assumir silenciosamente**. Proponha dividir a fatia em duas ou peça explicitamente 1 rodada final de decisão.
6. **Anti-Prolixidade:** Encerre o interrogatório assim que tiver informação suficiente para preencher o template dentro do teto de linhas — não faça perguntas decorativas.

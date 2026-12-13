---
name: differential-review
description: Revisao adversarial de seguranca e logica focada no git diff para detectar IDOR, bypass de autorizacao, race conditions e contract drift.
---

# Protocolo de Revisão Diferencial Adversarial (`differential-review`)

1. **Inspeção Linha a Linha do Diff:** Execute `git diff` (ou `git diff main...HEAD` em worktrees) e analise cada alteração sob a ótica de um atacante.
2. **Controle de Acesso & Multi-Tenancy:** Para cada novo endpoint ou query, verifique se há validação explícita de propriedade/escopo (`owner_id` / `tenant_id`) para impedir IDOR.
3. **Integridade & Concorrência:** Verifique se operações financeiras, contadores ou transições de estado usam transações atômicas e bloqueios adequados.
4. **Alinhamento Contratual:** Confronte entradas, saídas e status codes modificados com `docs/sdd/contracts/` e `docs/sdd/THREAT_MODEL.md`.
5. **Classificação Rigorosa:** Classifique cada achado como `CRITICO`, `ALTO`, `MEDIO` ou `BAIXO` com arquivo, linha e prova de conceito.

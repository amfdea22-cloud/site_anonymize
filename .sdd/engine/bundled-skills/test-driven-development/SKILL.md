# Skill: test-driven-development (TDD Vertical)

Garanta que cada critério BDD da story ou bug de regressão nasça respaldado por teste automatizado real.

## Ciclo Obrigatório
1. **Red:** Crie ou estenda o teste referenciando explicitamente o ID (`AC-01`, `AC-02`, `AC-AUTH` ou `FIX`) e verifique que falha pelo motivo esperado antes da implementação.
2. **Green:** Implemente o código mínimo limpo (dados, regra, rota, template e ponto de entrada) para fazer o teste passar.
3. **Refactor:** Elimine duplicação sem violar `approved_files` nem alterar comportamento testado.

## Proibições
- Proibido escrever teste sem asserção real (`assert True`, mock que apenas retorna o próprio valor ou teste sem chamar rota/regra real).
- Para stories com `AC-AUTH`, inclua teste exercitando explicitamente o acesso negado no servidor (ex.: status `403` ou redirecionamento de login).

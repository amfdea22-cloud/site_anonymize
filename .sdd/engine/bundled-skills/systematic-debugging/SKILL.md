# Skill: systematic-debugging (Diagnóstico por Causa Raiz)

Usado no `/sdd-fix` ou quando um teste falha de modo inesperado durante `/sdd-build`.

## Protocolo em 4 Passos
1. **Reproduzir:** Obtenha erro, stack trace ou teste automatizado reproduzindo a falha de forma consistente.
2. **Isolar Causa Raiz:** Rastreie o fluxo de dados da entrada até o ponto de quebra; nunca aplique "remendo" no sintoma nem silencie exceções (`except: pass`).
3. **Testar Hipótese com Regressão:** Escreva um teste de regressão que falhe exatamente na causa raiz identificada.
4. **Corrigir e Revalidar:** Aplique a correção mínima, confirme o teste verde e rode a suíte completa via `eval_gate.py`. Se 2 hipóteses consecutivas falharem, pare e reavalie a arquitetura com o usuário antes de continuar tentando às cegas.

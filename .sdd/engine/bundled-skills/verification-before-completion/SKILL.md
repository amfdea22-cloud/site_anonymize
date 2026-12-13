# Skill: verification-before-completion (Evidência Antes de Declarar Pronto)

Nenhuma tarefa, build, review ou fix pode ser declarado concluído por memória ou inferência.

## Regra Única
Antes de afirmar sucesso ou encerrar qualquer estágio:
1. Execute o comando verificador real no terminal (`eval_gate.py check-build`, `check-review`, `finalize-story`, `fix-close` ou `doctor`).
2. Leia a saída completa e confirme `exit code 0` após a **última edição realizada**.
3. Cite na resposta final apenas fatos verificados diretamente nessa última execução (arquivos, saída de testes e status do portão).

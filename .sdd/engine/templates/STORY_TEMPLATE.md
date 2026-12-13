# US-XXX: [Título curto no imperativo]

**Como** [perfil] | **Quero** [ação] | **Para** [resultado]

## 1. Vocabulário da Fatia (Espelho do Glossário)
- `[TermoCanônico]`: [valores/status usados nesta fatia]

## 2. Corte Vertical
- **Dados:** [Tabela/campo novo ou alterado]
- **Regras de Negócio:** [Validações e comportamentos objetivos]
- **Fora de Escopo Agora:** [O que explicitamente NÃO construir nesta fatia]

## 3. Contrato de Superfície (Validado pelo eval_gate)
> Ação: `CRIAR|ALTERAR|REMOVER` | Tipo: `ROTA|MENU|COMPONENTE|API|CLI|JOB`
> Regras: `MENU` usa `Arquivo de Entrada = LAYOUT`; `US-000` aceita `ROOT`; toda UI segue `/DESIGN.md`.

| Ação | Tipo | Identificador | Arquivo Alvo | Arquivo de Entrada | Âncora Verificável |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `CRIAR` | `ROTA` | `/recurso/novo` | `templates/recurso/form.html` | `templates/recurso/lista.html` | `recurso:novo` |
| `CRIAR` | `MENU` | `Recursos` | `templates/base.html` | `LAYOUT` | `recurso:lista` |

## 4. Critérios de Aceite (BDD — Máx. 5 ACs + AC-AUTH opcional)
- **`AC-01` (Fluxo principal):** Dado [contexto], quando [ação], então [resultado observável].
- **`AC-02` (Erro/Validação):** Dado [contexto], quando [entrada inválida], então [erro inline e nada persistido].
- **`AC-AUTH` (Opcional — Permissão):** Dado [perfil sem permissão], quando [tenta acessar/executar], então [acesso negado no servidor].

## 5. Critérios de Fechamento (Imutável — Validado pelo eval_gate e Auditor)
- Persistência, migrações novas e regras implementadas conforme Seção 2.
- Todos os itens do Contrato de Superfície implementados, navegáveis e aderentes ao `/DESIGN.md`.
- Testes automatizados referenciando `AC-01..AC-NN` (e `AC-AUTH`, se presente) com asserções reais passando.
- `eval_gate.py check-build` e `eval_gate.py finalize-story --actor auditor` aprovados com `exit code 0`.

## Adendos
- *(Vazio — atualizado exclusivamente pelo `/sdd-fix` quando houver mudança posterior de comportamento)*

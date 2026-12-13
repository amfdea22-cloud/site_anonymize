# Guia Completo do Desenvolvedor — SDD Orchestrator v7.3.1

> **Princípio-Guia:** **Humanos no julgamento, agentes na execução.**
> Humanos decidem valor, regras de negócio, prioridades, escopo e exceções; agentes e portões determinísticos assumem especificação estruturada, código, testes, análise de impacto e auditoria.

O **SDD Orchestrator v7.3.1 (Agile Vertical Core)** é um framework leve, offline e 100% Python stdlib que combina **especificação enxuta em fatias verticais**, **2 agentes segregados** (`sdd-builder` e `sdd-auditor`) e uma **máquina de estados determinística** (`eval_gate.py`) compatível com **OpenCode**, **Claude Code**, **Gemini CLI** e **Antigravity IDE**.

---

## 1. Arquitetura Mental em 2 Minutos

### Os 5 Documentos Vivos (e seus tetos rígidos)
| Documento | Papel | Teto | Regra de Ouro |
| :--- | :--- | :---: | :--- |
| `docs/visao.md` | Problema, perfis, fora de escopo e Glossário de Domínio | `<= 80` linhas | Fonte única de nomes de entidades e status |
| `docs/requisitos.md` | Backlog único de fatias verticais (`[ ]`, `[~]`, `[x]`) | Ilimitado (1 linha/fatia) | Nunca edite na mão — use `/sdd-story <descrição>` ou `add-story` |
| `docs/arquitetura.md` | Stack, decisões técnicas e bloco `json sdd-runtime` | `<= 120` linhas | Governa idioma, testes, linter, modelos e smoke test |
| `/DESIGN.md` *(raiz)* | Contrato visual canônico + Menu (Seção 4) + Protótipos (Seção 6) | `<= 90` linhas *(excl. Seção 4)* | Obrigatório apenas quando `interface_visual: true` |
| `docs/stories/US-XXX.md` | Contrato ativo da fatia (vocabulário, superfície, BDD, DoD) | `<= 80` linhas *(excl. `## Adendos`)* | Imutável via SHA-256 entre `lock-story` e `finalize-story` |

### Ciclo da Máquina de Estados (FSM)
```text
idle ──(lock-story)──> story_locked ──(approve-files)──> build ──(check-build)──> review
  ▲                                                        ▲                         │
  │                                                        └──(reject-story, 1..2)───┤
  │                                                                                  │
  ├───────────────────────────(finalize-story)───────────────────────────────────────┤
  │                                                                                  ▼
  └────────────(unlock-story / abort)────────────── blocked_human <──(3ª reprovação)─┘
```
* **Hotfix transversal (`/sdd-fix`):** roda em `active_fix` paralelo, sem destruir a `active_story` (desde que o working tree esteja limpo).

---

## 2. Instalação, Inicialização e Atualização

### Pré-requisitos
* **Python 3.10+** no `PATH` (o motor usa apenas biblioteca padrão; dependências do seu projeto ficam isoladas no `.venv`).
* **Git** instalado com `user.name` e `user.email` configurados.
* Ao menos uma CLI suportada (`opencode`, `claude`, `gemini` ou `antigravity`).

### 2.1 Instalar e Inicializar um Projeto Novo (Greenfield)
Extraia o pacote `sdd-orchestrator-v7.3.1.zip` em uma pasta fixa (ex.: `C:\tools\sdd-v7.3.1`) e execute:

**Windows (PowerShell):**
```powershell
cd C:\tools\sdd-v7.3.1\sdd-orchestrator

# 1. Validar o próprio pacote (45 auto-testes)
python -m unittest discover -s tests -v

# 2. Instalar para OpenCode e inicializar um projeto novo
powershell -ExecutionPolicy Bypass -File .\install.ps1 -TargetCli opencode -InitProject C:\projetos\meu-app
```

**Linux / macOS:**
```bash
cd ~/tools/sdd-v7.3.1/sdd-orchestrator
python3 -m unittest discover -s tests -v
./install.sh --cli opencode --init-project ~/projetos/meu-app
```

### 2.2 Instalar ou Atualizar em Projeto Existente (Brownfield / Upgrade)
Sempre simule primeiro com `-DryRun` e finalize com `-CommitUpgrade` para manter os arquivos do framework em um commit isolado (evitando `FRAMEWORK_UPGRADE_UNCOMMITTED` no próximo `/sdd-story`):

**Windows (PowerShell):**
```powershell
# Simular sem alterar arquivos
powershell -ExecutionPolicy Bypass -File .\install.ps1 -TargetCli opencode -UpgradeProject C:\projetos\meu-legado -DryRun

# Aplicar e gerar commit isolado do framework
powershell -ExecutionPolicy Bypass -File .\install.ps1 -TargetCli opencode -UpgradeProject C:\projetos\meu-legado -CommitUpgrade
```

**Linux / macOS:**
```bash
./install.sh --cli opencode --upgrade ~/projetos/meu-legado --dry-run
./install.sh --cli opencode --upgrade ~/projetos/meu-legado --commit-upgrade
```

### Flags Úteis do Instalador
| PowerShell | Bash | Quando usar |
| :--- | :--- | :--- |
| `-TargetCli opencode` | `--cli opencode` | Instala só a CLI que você usa (`all` instala OpenCode, Claude, Gemini e Antigravity) |
| `-DryRun` | `--dry-run` | Simula criação/migração sem tocar em disco |
| `-CommitUpgrade` | `--commit-upgrade` | Commita apenas arquivos gerenciados do framework após o upgrade |
| `-Force` | `--force` | Ignora trava `UPGRADE_BLOCKED` (ex.: projeto legado v6 com `docs/sdd/.sdd-state.json` em `in_progress`) |
| `-SkipGlobal` | `--skip-global` | Instala apenas dentro do projeto alvo, sem alterar `~/.config/opencode/` |
| `-UpgradeAll` | `--upgrade-all` | Atualiza todos os projetos já registrados no instalador |

> **Precedência Local × Global:** Os arquivos dentro do projeto (`.opencode/agents/`, `.opencode/command/`, `.claude/`) prevalecem sobre os globais. O `upgrade.py` preserva suas customizações fora dos marcadores `<!-- SDD:BEGIN/END -->` no `AGENTS.md` e `# SDD:BEGIN/END` no `.gitignore`.

---

## 3. Guia de Cada Comando Slash (Uso Diário na CLI)

### 1. `/sdd-init` — Bootstrap de Projeto Novo (Greenfield)
* **Agente:** `sdd-builder` | **Quando usar:** uma única vez na abertura de um projeto novo.
* **O que faz:**
  1. Garante `git init` e o `.gitignore` gerenciado (incluindo `.sdd/state/*` e `design-prototypes/`).
  2. **Pergunta 0:** confirma o idioma de trabalho (`pt-BR` por padrão).
  3. **Descoberta enxuta (`grill-me`, 6–8 perguntas, 1 por turno):** problema, perfis, fora de escopo, 3–6 termos de Glossário, 5–8 fatias verticais iniciais, stack/testes e direção visual (lendo `design-prototypes/` automaticamente se houver arquivos lá).
  4. Gera `docs/visao.md`, `docs/requisitos.md` (iniciando em `US-000`), `docs/arquitetura.md` e `/DESIGN.md` (se `interface_visual: true`).
  5. Roda `eval_gate.py init-state` e `eval_gate.py doctor`.
* **Dica de eficiência:** Antes de rodar `/sdd-init`, crie a pasta `design-prototypes/` na raiz e coloque 1 a 3 protótipos (`.html` ou `.png`/`.jpg` do Figma). O agente já extrai tokens, paleta e componentes sem você precisar descrever CSS.

### 2. `/sdd-discovery` — Mapeamento de Projeto Existente (Brownfield)
* **Agente:** `sdd-builder` | **Quando usar:** ao adotar o SDD em um repositório que já tem código.
* **O que faz:**
  1. Confirma o idioma (`pt-BR`) e gera o rascunho de `docs/arquitetura.md` com `json sdd-runtime`.
  2. Executa `discovery.py` para gerar `.sdd/state/.sdd-code-map.json` e `.sdd/state/.sdd-code-graph.json` a partir do código real.
  3. Conduz até 5 perguntas curtas para alinhar domínio, Glossário, padrão visual (ou `design-prototypes/`) e **apenas as novas fatias** que serão construídas daqui para frente.
  4. Roda `init-state` e `doctor`.
* **Exemplo recomendado (migrando da v6 ou legado documentado):**
  ```text
  /sdd-discovery Mapear o código existente do projeto. Consulte apenas o essencial do histórico legado se houver dúvida de domínio, sem copiar documentos antigos.
  ```
* **Atenção:** Após o `/sdd-discovery`, confira `test_cmd_story`, `test_cmd_full`, `route_files` e `test_files` em `docs/arquitetura.md` e faça um commit da baseline (`docs/visao.md`, `docs/arquitetura.md`, `docs/requisitos.md` e `/DESIGN.md`) antes de abrir a `US-001`.

### 3. `/sdd-story` — Cadastro Rápido e Refinamento Just-in-Time
* **Agente:** `sdd-builder` | **Quando usar:** sempre que `phase == "idle"` para iniciar a próxima fatia.
* **Modos no mesmo comando:**
  * `/sdd-story US-003` — seleciona a `US-003` já listada em `docs/requisitos.md`, valida dependências e inicia o `grill-me`.
  * `/sdd-story Exportar relatório mensal em PDF` — detecta texto livre, registra automaticamente o próximo ID (`US-004`) via `eval_gate.py add-story` e já faz a **1ª pergunta do `grill-me`** no mesmo turno.
  * `/sdd-story` *(vazio)* — pega a primeira `[ ]` desbloqueada; se todas estiverem `[x]`, pede a descrição em 1 linha.
  * *Enfileirar sem iniciar agora:* `/sdd-story Apenas cadastre no backlog: Adicionar filtro por período na listagem` (funciona mesmo com outra story ativa em `build`).
* **O que valida no fechamento (`lock-story`):** teto de `<= 80` linhas, `<= 2` novas rotas `ROTA` (exceto `US-000`), `<= 5` ACs (+ `AC-AUTH` opcional), Seção 5 sem checkboxes `[ ]`, grava `story_sha256` e marca `[~]` no backlog.

### 4. `/sdd-build` — Implementação Vertical com Contexto Isolado
* **Agente:** `sdd-builder` | **Quando usar:** com `phase` em `story_locked`, `build` (retomada após `reject-story`) ou `blocked_human`.
* **Fluxo obrigatório:**
  1. Se a Seção 3 tiver `ALTERAR` ou `REMOVER`, roda `impact_analyzer.py --story US-XXX` (grafo de contexto 2 saltos).
  2. Exibe o **Manifesto de Arquivos** e **para aguardando sua confirmação explícita** (julgamento humano).
  3. Executa `eval_gate.py approve-files --story US-XXX --human-confirmed --files ...` e lê as `Lições aplicáveis` injetadas.
  4. Implementa com TDD real (`AC-01..AC-NN` e `AC-AUTH`), respeitando `/DESIGN.md` e o Checklist de 5 Regras de Segurança.
  5. Roda `eval_gate.py check-build --story US-XXX` (contrato de superfície, escopo, higiene, tautologias AST, linter no diff, testes e smoke test Playwright se ativo). Ao passar, grava `build_fingerprint` e move `phase` para `review`.

### 5. `/sdd-review` — Auditoria Independente e Fechamento Transacional
* **Agente:** `sdd-auditor` *(somente-leitura, `edit: deny`)* | **Quando usar:** assim que `/sdd-build` encerrar em `phase: review`.
* **O que faz:**
  1. Roda `eval_gate.py check-review --story US-XXX` (verifica integridade da spec, `AUDITOR_WROTE_CODE`, avisos de `WARN_SELF_MOCK`, `WARN_FILE_BLOAT`, `WARN_CHECK_ASSERTION` e lições aplicáveis).
  2. Inspeciona as **4 Frentes** direto em disco (`git diff`, story, testes, `/DESIGN.md`): Superfície, Visual (incluindo bloqueio de conteúdo fictício vazado de protótipos), Testes Reais e Segurança.
  3. **Aprovado:** roda `eval_gate.py finalize-story --story US-XXX --actor auditor` (roda `test_cmd_full`, marca `[x]`, faz commit atômico `feat(US-XXX): ...`, atualiza `.sdd-code-map.json` + `.sdd-code-graph.json` e volta para `idle`).
  4. **Reprovado:** lista `arquivo:linha` + motivo e roda `reject-story` (volta `phase` para `build`; na 3ª reprovação consecutiva aciona o Circuit Breaker em `blocked_human`).

### 6. `/sdd-fix` — Hotfix Cirúrgico com Regressão Obrigatória
* **Agente:** `sdd-builder` | **Quando usar:** bug em produção, ajuste pontual de regra/layout ou falha fora da story atual.
* **O que faz:**
  1. `eval_gate.py fix-start --desc "<resumo>"` (captura baseline do worktree).
  2. Diagnóstico com causa raiz comprovada + `impact_analyzer.py --files <arquivos>`.
  3. Teste de regressão (obrigatório) + correção mínima.
  4. Se mudou comportamento observável de uma story entregue (`US-XXX`), atualiza a linha *in-place* + 1 linha datada em `## Adendos` (ou `--story NONE` para bugs transversais).
  5. `eval_gate.py fix-close --story <US-XXX|NONE>` (exige teste no diff, roda `test_cmd_full` + linter + smoke se tocar UI, commita apenas os arquivos do fix e limpa `active_fix`).

### 7. `/sdd` — Roteador Inteligente de Retomada
* **Quando usar:** quando você abre o terminal no dia seguinte e não lembra em que fase parou.
* **O que faz:** lê `.sdd/state/.sdd-state.json` e direciona automaticamente para o próximo passo, respeitando a segregação de agente (avisa para trocar para `/sdd-review` com `sdd-auditor` se `phase == "review"`).

---

## 4. Comandos Determinísticos de Terminal (`eval_gate.py` e Auxiliares)

Estes comandos rodam direto no PowerShell/Bash em milissegundos, **sem gastar tokens de LLM**:

| Comando | Para que serve |
| :--- | :--- |
| `python .sdd/engine/scripts/eval_gate.py doctor` | Diagnostica Git, Python, `arquitetura.md`, tetos de docs, upgrade pendente, smoke e `design-prototypes/` |
| `python .sdd/engine/scripts/eval_gate.py add-story --title "..." [--priority Alta] [--depends US-002] [--commit]` | Cadastra nova fatia no backlog com auto-numeração segura |
| `python .sdd/engine/scripts/eval_gate.py add-lesson --scope "templates/**" --rule "..."` | Registra regra na Memória Episódica (máx. 160 chars; seguro durante `build`/`review`) |
| `python .sdd/engine/scripts/eval_gate.py stats` | Exibe telemetria: First-Pass %, reprovações/story, taxa do `check-build`, smoke checks e top erros |
| `python .sdd/engine/scripts/eval_gate.py sync-agents --commit` | Aplica `agent_models` de `docs/arquitetura.md` em `.opencode/agents/` (revisão cross-model) |
| `python .sdd/engine/scripts/eval_gate.py smoke --story US-001` | Executa o Playwright isoladamente contra as rotas/âncoras da story |
| `python .sdd/engine/scripts/eval_gate.py unlock-story --story US-XXX --reason "..."` | Destrava a spec atual (volta para `idle`) para corrigir erro de especificação |
| `python .sdd/engine/scripts/eval_gate.py abort --target story\|fix` | Cancela story ativa (reverte para `[ ]`) ou cancela hotfix ativo |
| `python .sdd/engine/scripts/discovery.py` | Atualiza `.sdd-code-map.json` e o grafo incremental `.sdd-code-graph.json` |
| `python .sdd/engine/scripts/impact_analyzer.py --files app/models.py` | Consulta o *blast radius* em 2 saltos (direto, indireto, dependências e testes relacionados) |

*(Todos os subcomandos de `eval_gate.py` e `impact_analyzer.py` aceitam `--json` para automação.)*

---

## 5. Recursos Avançados (Configuração em `docs/arquitetura.md`)

Dentro do bloco ```` ```json sdd-runtime ```` em `docs/arquitetura.md` (abertura e fechamento na coluna 0):

```json
{
  "language": "pt-BR",
  "project_type": "web",
  "interface_visual": true,
  "routing_mode": "explicit",
  "test_cmd_story": ["python", "manage.py", "test"],
  "test_cmd_full": ["python", "manage.py", "test"],
  "route_files": ["**/urls.py"],
  "test_files": ["**/test_*.py", "**/tests.py", "**/tests/*.py"],
  "migration_globs": ["**/migrations/*.py"],
  "agent_models": {
    "builder": "openai/gpt-5.3-codex",
    "auditor": "anthropic/claude-sonnet-4-5"
  },
  "lint_cmd": ["python", "-m", "ruff", "check"],
  "max_file_lines": 400,
  "smoke_cmd": ["python", "scripts/sdd_smoke.py"],
  "smoke_base_url": "http://127.0.0.1:8000",
  "smoke_default_routes": ["/"],
  "smoke_timeout_sec": 60,
  "smoke_on": "build"
}
```

### 5.1 Revisão Cross-Model, Linter e Memória Episódica (Onda 1)
* **Cross-Model Review:** preencha `agent_models` com modelos de provedores diferentes e rode `python .sdd/engine/scripts/eval_gate.py sync-agents --commit` (em `phase: idle`). Modelos externos são aplicados em `.opencode/agents/` e omitidos de forma segura em `.claude/agents/`.
* **Linter por Família + Guardrails:** configure `lint_cmd` (`["python", "-m", "ruff", "check"]`, `["npx", "eslint"]`, etc.) e `max_file_lines`. O motor filtra automaticamente as extensões compatíveis com o linter para não quebrar projetos fullstack, bloqueia tautologias AST (`TEST_TAUTOLOGY`) e envia `WARN_SELF_MOCK` e `WARN_FILE_BLOAT` ao Auditor.
* **Memória Episódica:** até 5 lições compatíveis com o Manifesto são injetadas automaticamente no `approve-files` e no `check-review`.

### 5.2 Browser-in-the-Loop Leve e Opt-in com Playwright (Onda 2)
Por padrão vem desligado (`smoke_cmd: []`). Para ativar em projetos web:

1. **Copiar o runner Playwright para o projeto:**
   - **Windows (PowerShell):**
     ```powershell
     New-Item -ItemType Directory -Force -Path .\scripts | Out-Null
     Copy-Item .\.sdd\engine\optional\smoke-templates\sdd_smoke_playwright.py .\scripts\sdd_smoke.py -Force
     ```
   - **Linux / macOS:**
     ```bash
     mkdir -p scripts
     cp .sdd/engine/optional/smoke-templates/sdd_smoke_playwright.py scripts/sdd_smoke.py
     ```
2. **Instalar Playwright + Chromium dentro do `.venv` do projeto:**
   ```powershell
   .\.venv\Scripts\python.exe -m pip install playwright
   .\.venv\Scripts\playwright.exe install chromium
   ```
   *(Linux/macOS: `./.venv/bin/python -m pip install playwright && ./.venv/bin/playwright install chromium`)*
3. **Configurar `smoke_*` em `docs/arquitetura.md`** (conforme exemplo JSON acima; `smoke_on` aceita `"build"`, `"finalize"` ou `"both"`). Se não houver servidor ativo em `smoke_base_url` local e existir `manage.py`, o runner sobe `runserver --noreload` temporariamente e encerra ao final (ou use `SDD_SMOKE_SERVER_CMD` para outras stacks).
4. **Autenticação opcional (via variáveis de ambiente, nunca versionadas):**
   ```powershell
   $env:SDD_SMOKE_LOGIN_URL = "/accounts/login/"
   $env:SDD_SMOKE_USER = "usuario_teste"
   $env:SDD_SMOKE_PASS = "senha_teste"
   ```
5. **Validar, testar e commitar antes da próxima story:**
   ```powershell
   python .sdd/engine/scripts/eval_gate.py doctor
   python .sdd/engine/scripts/eval_gate.py smoke --story US-001
   git add scripts/sdd_smoke.py docs/arquitetura.md
   git commit -m "chore(sdd): enable playwright smoke check"
   ```

### 5.3 Grafo de Contexto Leve (v7.3.0)
* Ativo automaticamente via `discovery.py`, `finalize-story` e `fix-close`, gravando cache incremental `(mtime_ns, size)` em `.sdd/state/.sdd-code-graph.json` (ignorado no Git e nunca despejado no prompt do agente, preservando `.sdd-code-map.json` enxuto).
* O `impact_analyzer.py` consulta o grafo com **4 travas**: BFS direcional até **2 saltos** (`used_by` em até 2 saltos; `uses` em 1 salto sem rebote), corte automático de **hubs intermediários (`> 15` dependentes)**, tetos independentes (**top `12` código + top `8` testes**) e atualização incremental sob demanda em milissegundos.

### 5.4 Protótipos Visuais como Referência de Estilo (`design-prototypes/` — v7.3.1)
* Crie `design-prototypes/` na raiz do projeto (ignorada no `.gitignore`, no `discovery.py`, no grafo e no `eval_gate.py`) e adicione protótipos em `.html` ou prints exportados do Figma (`.png`, `.jpg`, `.jpeg`, `.webp`).
* No `/sdd-init` e `/sdd-discovery` (com `interface_visual: true`), o `sdd-builder` destila paleta, superfícies, tipografia, bordas, sombras, componentes e estados para `/DESIGN.md` (Seções 1–3, 5 e 6), mantendo a **separação estrita Estilo × Conteúdo** (proibido importar textos, abas, menus ou telas fictícias).
* No `/sdd-build`, os protótipos são estritamente somente-leitura e consultados apenas sob demanda (ex.: `US-000` ou componente visual inédito).

---

## 6. Cenários Reais do Cotidiano do Desenvolvedor

### Cenário 1: "Surgiu uma demanda urgente no meio do dia, fora do backlog"
* **Para já implementar agora (`phase: idle`):**
  ```text
  /sdd-story Adicionar filtro por status e busca textual na listagem de chamados
  ```
* **Para apenas anotar enquanto está no meio de outra story (`phase: build`):**
  ```powershell
  python .sdd/engine/scripts/eval_gate.py add-story --title "Adicionar filtro por status na listagem de chamados" --priority Alta --depends US-003
  ```

### Cenário 2: "O `/sdd-review` reprovou a `US-011` (`phase: build`, tentativa 1/2)"
Não rode `/sdd-story` nem recomece do zero. O Manifesto aprovado foi preservado:
```text
/sdd-build Corrigir os bloqueadores apontados na auditoria da US-011
```
O `sdd-builder` corrige os pontos, roda `check-build` (voltando para `review`) e você chama `/sdd-review` novamente.

### Cenário 3: "Durante o `/sdd-build`, descobri que a regra da spec estava errada"
O `sdd-builder` não pode alterar `docs/stories/US-011.md` (`SPEC_TAMPERED`). Destrave formalmente:
```powershell
python .sdd/engine/scripts/eval_gate.py unlock-story --story US-011 --reason "Corrigir regra de prazo de 5 para 10 dias úteis"
```
Depois rode `/sdd-story US-011` para ajustar a spec e retravar o hash (`lock-story`), seguido de `/sdd-build`.

### Cenário 4: "Durante o `/sdd-build`, o agente precisou tocar em um arquivo fora do Manifesto (`SCOPE_DRIFT`)"
O agente para e pede sua aprovação delta. Após seu aval, executa:
```powershell
python .sdd/engine/scripts/eval_gate.py approve-files --story US-011 --human-confirmed --delta --files chamados/utils.py
```
E reexecuta `check-build`.

### Cenário 5: "Estourou um bug em produção enquanto eu estava no meio da `US-012`"
1. Guarde o trabalho inacabado da `US-012` (`git stash -u` ou commit WIP em branch separada) para evitar `DIRTY_STORY_WORKTREE`.
2. Rode `/sdd-fix Corrigir erro 500 ao salvar chamado sem anexo`.
3. O agente cria o teste de regressão, aplica a correção, atualiza a story afetada (ou `--story NONE`) e fecha com `fix-close` (commit isolado).
4. Restaure seu trabalho (`git stash pop`) e retome a `US-012` com `/sdd-build`.

### Cenário 6: "A auditoria bateu 3 reprovações e travou em `blocked_human` (Circuit Breaker)"
Leia `last_review_reason` em `.sdd/state/.sdd-state.json` e decida:
* **Se o problema é de implementação/escopo:** forneça orientação objetiva no `/sdd-build <instrução clara>`.
* **Se a story ficou grande ou ambígua demais:** rode `unlock-story` (ou `abort --target story`), divida em duas fatias menores via `add-story` e recomece limpo.

### Cenário 7: "Quero uma UI caprichada mas não sou designer"
1. Exporte 1 a 3 telas do Figma/Stitch/v0 como `.html` ou `.png`/`.jpg` dentro de `design-prototypes/`.
2. Rode `/sdd-init` (greenfield) ou `/sdd-discovery` (brownfield) — ou, em projeto já iniciado (`phase: idle`), peça ao `sdd-builder` para atualizar `/DESIGN.md` (Seções 1–3, 5 e 6) preservando o menu real da Seção 4.
3. Valide com `eval_gate.py doctor` e siga para `/sdd-story` → `/sdd-build`.

### Cenário 8: "O mesmo erro de template/CSS aconteceu 2 vezes no Playwright"
Converta o incidente em regra permanente de 1 linha na Memória Episódica:
```powershell
python .sdd/engine/scripts/eval_gate.py add-lesson --scope "templates/**" --rule "Sempre incluir data-sdd no container raiz e testar estado vazio sem variaveis indefinidas."
```
Nas próximas fatias que tocarem `templates/**`, `sdd-builder` e `sdd-auditor` recebem essa lição automaticamente.

---

## 7. Troubleshooting Completo (Códigos de Erro e Avisos)

### Portão de Fluxo, Git e Upgrade
| Código | Causa Raiz | Solução Prática |
| :--- | :--- | :--- |
| `FRAMEWORK_UPGRADE_UNCOMMITTED` | Arquivos do framework (`AGENTS.md`, `.gitignore`, `.sdd/engine/`, `.opencode/`) sem commit | Commite os arquivos do framework ou use `-CommitUpgrade` no instalador |
| `UPGRADE_BLOCKED` | Working tree sujo, story v7 aberta ou estado v6 (`docs/sdd/.sdd-state.json`) em `in_progress` | Commite/stash alterações pendentes ou, em migração v6 consciente, reexecute com `-Force` (`--force`) |
| `FSM_BLOCK` | Subcomando executado fora da fase esperada (ex.: `lock-story` fora de `idle`) | Rode `/sdd` ou inspecione `.sdd/state/.sdd-state.json`; use `unlock-story` ou `abort` se necessário |
| `DIRTY_STORY_WORKTREE` | Tentou abrir `/sdd-fix` com arquivos alterados de uma story em `build`/`review` | Rode `git stash -u` (ou trabalhe em branch separada) antes de `fix-start` |
| `GIT_IDENTITY_MISSING` | Git sem `user.name` ou `user.email` | Configure `git config user.name "..."` e `git config user.email "..."` |
| `FORBIDDEN_APPROVED_FILE` / `INVALID_TARGET_PATH` | Tentativa de incluir caminho efêmero ou `design-prototypes/` no Manifesto ou Seção 3 | Remova o caminho; `design-prototypes/` é somente-leitura e ignorada no Git |

### Portão de Especificação, Escopo e Auditoria
| Código | Causa Raiz | Solução Prática |
| :--- | :--- | :--- |
| `SPEC_TAMPERED` / `VISAO_TAMPERED` / `ARQ_TAMPERED` | Documento travado foi alterado durante `build`/`review` | Reverta o documento ou execute `unlock-story --story US-XXX --reason "..."` para reaprovar |
| `SCOPE_DRIFT` | Arquivo modificado/criado fora da lista de `approved_files` | Aprove com `approve-files --story US-XXX --human-confirmed --delta --files <extras>` ou reverta sobras |
| `AUDITOR_WROTE_CODE` | Algum arquivo do repositório mudou depois do `check-build` | Garanta que `/sdd-review` rode em `sdd-auditor` (somente-leitura); reverta a edição indevida |
| `IMMUTABLE_MIGRATION_EDITED` | Migração já rastreada no Git foi editada ou apagada | Reverta a migração antiga (`git checkout -- <migração>`) e crie uma **nova** migração |
| `ORPHAN_ROUTE` / `MISSING_COMPONENT` / `DESIGN_MENU_DRIFT` | Âncora da Seção 3 ausente no alvo, na entrada ou na Seção 4 do `/DESIGN.md` | Confirme que a âncora real (`data-sdd="..."` ou `app:rota`) está presente fora de comentários |
| `DOC_CAP` / `STORY_BUDGET` | Documento excedeu teto de linhas (`visao > 80`, `arquitetura > 120`, `DESIGN > 90`, `story > 80`) ou rotas (`> 2`) / ACs (`> 5`) | Enxugue texto redundante ou divida a story em duas fatias via `add-story` |

### Portão de Qualidade, Testes, Linter e Smoke
| Código / Aviso | Causa Raiz | Solução Prática |
| :--- | :--- | :--- |
| `TEST_TAUTOLOGY` | Teste adicionado contém asserção vazia (`assert True`, `assert 1 == 1`, etc.) | Substitua por asserção verificando comportamento real do sistema |
| `MISSING_TEST_AC` / `MISSING_REGRESSION_TEST` | Algum `AC-XX` não foi citado nos testes ou `/sdd-fix` não tocou em arquivo de teste | Adicione teste citando o `AC-XX` correspondente (ou teste reproduzindo o bug) |
| `HYGIENE_PRINT` / `HYGIENE_DEBUG` / `HYGIENE_SECRET` | `print()`/`console.log()`, `DEBUG = True` ou padrão de segredo no diff | Remova sobras de debug e use variáveis de ambiente para credenciais |
| `SMOKE_FAILED` / `SMOKE_TIMEOUT` | Erro HTTP `>= 400`, `console.error`, `pageerror`, seletor `data-sdd` invisível ou script ausente | Inspecione o erro/screenshot em `.sdd/state/smoke-failures/`, corrija e valide com `eval_gate.py smoke --story US-XXX` |
| `WARN_SMOKE_DISABLED` | `smoke_cmd` vazio em `docs/arquitetura.md` | Normal quando Playwright está desligado; para ativar, siga a Seção 5.2 |
| `WARN_SELF_MOCK` / `WARN_FILE_BLOAT` | Teste mockou o próprio módulo alterado ou arquivo ultrapassou `max_file_lines` | Não bloqueia o build; exige validação do Auditor para evitar falsa cobertura ou módulos inchados |
| `WARN_PROTOTYPES_UNIGNORED` / `WARN_PROTOTYPES_TRACKED` | `design-prototypes/` tem arquivos fora do `.gitignore` ou já rastreados no Git | Adicione `design-prototypes/` ao `.gitignore` e rode `git rm -r --cached design-prototypes` se já rastreado |

---

## 8. Protocolo do Piloto de Calibração (3 Fatias) e Dicas de Eficiência

Antes de adotar em sistemas críticos, valide a equipe em 3 fatias reais (+ `US-000` se greenfield):
1. **Fatia 1 (`US-001`):** Cadastro + listagem + item `MENU` em `/DESIGN.md`.
2. **Fatia 2 (`US-002`):** `ALTERAR` + `COMPONENTE` em tela existente (`data-sdd="..."`) + disparo do `impact_analyzer.py`.
3. **Fatia 3 (`US-003`):** Cenário `AC-AUTH` + revisão independente com `sdd-auditor` + 1 `/sdd-fix` simulando ajuste de regra.

**Scorecard de Aprovação do Piloto (7 Metas):**
| # | Métrica | Meta |
| :---: | :--- | :---: |
| 1 | Telas, botões ou rotas esquecidos após `check-build` PASS | `0` |
| 2 | Tempo humano para revisar cada `US-XXX.md` | `<= 3 min` |
| 3 | Média de reprovações no `/sdd-review` por fatia | `<= 1` |
| 4 | Ocorrências de `SPEC_TAMPERED` | `0` |
| 5 | Aderência visual ao `/DESIGN.md` | `100%` |
| 6 | Falsos bloqueios do `eval_gate.py` no piloto inteiro | `<= 1` |
| 7 | Intervenções manuais fora do fluxo padrão por fatia | `<= 1` |

### 6 Dicas de Ouro para Alta Eficiência
1. **Corte menor = entrega mais rápida:** fatias com 1 rota e 3–4 ACs têm taxa de `First-Pass` muito superior a fatias espremidas no teto. Se surgir uma 6ª pergunta no `grill-me`, divida em duas fatias via `add-story`.
2. **Âncoras inequívocas na Seção 3:** use sempre `data-sdd="..."` e nomes de rota explícitos — eles alimentam o contrato de superfície, o Playwright e o grafo de impacto simultaneamente.
3. **30 segundos no Manifesto economizam 10 minutos:** se um arquivo central apareceu no `impact_analyzer.py` e ficou fora do Manifesto, peça para incluir antes de aprovar em vez de esperar um `SCOPE_DRIFT`.
4. **Use Cross-Model no `/sdd-review`:** rodar `sdd-builder` em um modelo rápido e `sdd-auditor` em outra família reduz viés de confirmação e pega falhas sutis de segurança e validação server-side.
5. **Alimente a Memória Episódica com base no `eval_gate.py stats`:** a cada 4–5 stories, transforme o erro #1 do projeto em 1 lição curta via `add-lesson`.
6. **Separe commits de infraestrutura/framework:** deixe upgrades (`-CommitUpgrade`), setup de Playwright e `sync-agents --commit` em commits próprios antes de abrir a próxima story.

# CONSTITUTION.md — Lei Suprema de Engenharia, Arquitetura e Segurança

Este documento estabelece os princípios **inegociáveis** deste projeto. Nenhuma proposta de brainstorm, plano de implementação, tarefa ou código pode violar estas cláusulas sem aprovação explícita de um novo ADR (`ACCEPTED`) pelo responsável técnico.

---

## Artigo I — Arquitetura e Separação de Responsabilidades
1. **Clean Boundaries:** Rotas/Controllers tratam exclusivamente transporte HTTP e validação de schema; regras de negócio residem em Services/Use-Cases; persistência reside em Repositories/Selectors.
2. **Contract-First:** Nenhuma rota ou cliente pode expor ou consumir campos ausentes em `docs/sdd/contracts/` (validado contra *Contract Drift*).
3. **Imutabilidade de ADRs:** Decisões marcadas como `ACCEPTED` em `docs/sdd/adrs/` são restrições obrigatórias para todo código subsequente.

## Artigo II — Segurança Aplicada (AppSec / OWASP Top 10 & STRIDE)
1. **Zero Segredos no Código:** Chaves de API, tokens, senhas e chaves privadas nunca podem aparecer no código-fonte, testes ou arquivos versionados; usar exclusivamente variáveis de ambiente.
2. **Queries Parametrizadas:** É estritamente proibida a interpolação de strings em consultas SQL, comandos shell ou expressões dinâmicas.
3. **Uploads Seguros:** Todo upload de arquivo deve validar allowlist de extensões, verificar *magic bytes* do conteúdo, impor limite de tamanho em *stream* e renomear o arquivo para `UUIDv4`.
4. **Defesa contra Prompt Injection:** Todo conteúdo externo ou fornecido por usuário enviado a modelos de IA deve ser delimitado por `<untrusted_data>...</untrusted_data>` e validado por schema estrito antes de qualquer ação ou persistência.
5. **Autorização Explícita & STRIDE:** Todo endpoint que manipula recursos por ID deve validar propriedade/escopo de acesso (prevenção de IDOR). Tarefas `HIGH` e `CRITICAL` exigem mitigação documentada em `docs/sdd/THREAT_MODEL.md`.

## Artigo III — Privacidade e Conformidade LGPD
1. **Minimização de Dados:** Coletar e persistir apenas os atributos estritamente necessários ao cumprimento da finalidade documentada no PRD.
2. **Zero PII em Logs:** É estritamente proibido registrar CPF, CNPJ, e-mail, telefone, senhas, tokens ou dados sensíveis em logs de aplicação ou rastreamentos de erro. Aplicar mascaramento antes de emitir qualquer evento.

## Artigo IV — Interface, Design System & Acessibilidade (`DESIGN.md`)
1. **Aderência Estrita ao `DESIGN.md`:** Toda interface deve consumir os design tokens definidos em `DESIGN.md`, proibindo cores hexadecimais soltas e layouts genéricos não especificados.
2. **Contraste WCAG 2.1 AA:** Todas as combinações de texto e fundo devem atingir razão de contraste **>= 4.5:1** (texto normal) e **>= 3.0:1** (elementos grandes e controles).
3. **HTML5 Semântico & Foco:** Elementos interativos devem usar tags nativas (`<button>`, `<a>`, `<input>` com `<label>`) e indicadores `:focus-visible`.

## Artigo V — Banco de Dados, Supply Chain & Readiness Operacional
1. **Migrações Seguras & Reversíveis:** Nenhuma migração pode executar comandos destrutivos (`DROP TABLE`, `DROP COLUMN`, `TRUNCATE`) sem revisão humana explícita e função de `rollback`/`downgrade`.
2. **Supply Chain & SBOM:** Dependências devem ter versões pinadas, passar sem vulnerabilidades críticas e gerar SBOM (`docs/sdd/sbom.cdx.json`) na entrega.
3. **Readiness & Timeouts:** Toda chamada HTTP ou de LLM externa deve declarar *timeout* explícito; serviços devem expor `/health` e `/ready` e propagar `X-Request-ID`.

## Artigo VI — Qualidade, Testes e Governança SDD
1. **Cobertura Mínima:** Camadas de domínio e serviços devem manter cobertura de testes automatizados **>= 85%**.
2. **Zero Placeholders em Produção e Specs:** Código entregue e especificações aprovadas não podem conter `TODO`, `TBD` ou `FIXME`.
3. **Blast Radius Guard:** Nenhuma tarefa de implementação pode alterar arquivos fora do escopo registrado em `docs/sdd/.blast-radius.json`.
4. **Infraestrutura Hardened:** Containers devem executar com usuário não-root (`USER`), bancos de dados em rede interna isolada e healthchecks configurados.

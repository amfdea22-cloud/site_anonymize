# Guia Enterprise: Risk-Tiered SDD, Context Engineering & FinOps

1. **Matriz de Risk Tiers (`LOW` | `MEDIUM` | `HIGH` | `CRITICAL`):**
   - `LOW`: Ajustes de texto/UI sem lógica de negócio ou dados sensíveis -> Fast-Track permitido (Etapas 3+4 combinadas).
   - `MEDIUM`: Endpoints padrão e regras de negócio internas -> Pipeline completo (Etapas 0..5).
   - `HIGH`: Alterações em schema de banco, integrações externas ou permissões -> Exige `THREAT_MODEL.md` (STRIDE) e revisão de migração.
   - `CRITICAL`: Autenticação, criptografia, LGPD/PII, pagamentos ou multi-tenancy -> Exige `THREAT_MODEL.md`, cobertura >= 90% no módulo e auditoria adversarial rigorosa.
2. **Roteamento FinOps por Persona:**
   - `architect` e `devils-advocate` -> Modelos `reasoning` (maior precisão arquitetural e detecção de falhas).
   - `implementer`, `tdd-engineer` e `ui-ux-designer` -> Modelos `coding` (melhor relação custo/velocidade de geração de código).
   - Correções mecânicas de lint/formatação -> Modelos `fast`.
3. **Context Handoff Seletivo (`ACTIVE_HANDOFF.md`):**
   - Atualizado automaticamente no `/sdd-approve` para transportar apenas os ADRs e lições com tags compatíveis com a próxima etapa.

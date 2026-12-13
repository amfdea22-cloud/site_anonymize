# THREAT_MODEL.md — Análise de Ameaças STRIDE (Tarefas HIGH / CRITICAL)

- **Work Item / Milestone:** [M1 / CR-XXX / BUG-XXX]
- **Risk Tier:** [HIGH | CRITICAL]
- **Data:** YYYY-MM-DD

## Matriz STRIDE & Mitigações Obrigatórias

| Categoria STRIDE | Vetor Identificado no Escopo | Controle Mitigador Obrigatório | Teste Correspondente (`tests/`) |
| :--- | :--- | :--- | :--- |
| **S**poofing | [Ex: Falsificação de token JWT / sessão] | [Ex: Validação de assinatura, expiração e issuer] | `test_auth_rejects_forged_token` |
| **T**ampering | [Ex: Alteração indevida de payload / parâmetros] | [Ex: Schema estrito Pydantic/Zod + queries parametrizadas] | `test_contract_rejects_extra_fields` |
| **R**epudiation | [Ex: Ação crítica sem trilha de auditoria] | [Ex: Audit log imutável com user_id, timestamp e request_id] | `test_audit_log_recorded_on_mutation` |
| **I**nformation Disclosure | [Ex: Vazamento de CPF/token em log ou erro HTTP] | [Ex: Mascaramento LGPD + handler global sanitizado] | `test_logs_mask_pii_fields` |
| **D**enial of Service | [Ex: Upload gigante ou chamada externa sem timeout] | [Ex: Limite em stream + timeout explícito + rate limit] | `test_rejects_oversized_stream` |
| **E**levation of Privilege | [Ex: IDOR acessando recurso de outro tenant/usuário] | [Ex: Filtro obrigatório por tenant_id/owner_id no selector] | `test_idor_access_denied` |

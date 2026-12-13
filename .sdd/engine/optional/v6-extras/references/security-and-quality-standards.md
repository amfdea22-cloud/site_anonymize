# Referência Rápida de Segurança & Qualidade (Espelho da CONSTITUTION.md)
- Upload seguro: allowlist + magic bytes + limite em stream + `UUIDv4`.
- Prompt injection: `<untrusted_data>...</untrusted_data>` + validação estrita de schema.
- LGPD: zero PII (CPF, e-mail, tokens, senhas) em logs/exceções.
- Banco & Readiness: migrações sem `DROP` destrutivo sem revisão, `downgrade` obrigatório e `timeout=` em toda chamada HTTP/LLM externa.
- Cobertura mínima >= 85% no núcleo de domínio e serviços.

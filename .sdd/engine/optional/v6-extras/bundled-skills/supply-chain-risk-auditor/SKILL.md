---
name: supply-chain-risk-auditor
description: Auditoria de dependencias, fixacao de versoes, vulnerabilidades conhecidas (CVEs), licencas e SBOM CycloneDX.
---

# Auditoria de Cadeia de Suprimentos (`supply-chain-risk-auditor`)

1. **Pinagem Estrita de Versões:** Verifique se `requirements.txt`, `pyproject.toml`, `package.json` e lockfiles não utilizam curingas (`*`, `latest`) ou intervalos irrestritos.
2. **Varredura de Vulnerabilidades:** Execute `pip-audit` / `safety` (Python) ou `npm audit --audit-level=high` (Node.js) quando disponíveis no ambiente.
3. **Higiene & Superfície de Ataque:** Questione qualquer nova dependência adicionada na entrega: ela é realmente necessária, é mantida ativamente e possui licença compatível com o projeto?
4. **Geração de SBOM:** Garanta que `python scripts/eval_gate.py --stage 5 --generate-sbom` gere `docs/sdd/sbom.cdx.json` atualizado.

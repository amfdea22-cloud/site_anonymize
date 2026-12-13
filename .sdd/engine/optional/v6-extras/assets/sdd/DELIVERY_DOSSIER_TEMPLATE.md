# DELIVERY_DOSSIER.md — Pacote de Evidências & Nota Técnica de Entrega

- **Projeto:** PROJECT_NAME
- **Demanda / Issue ALM:** [Provider: #ID]
- **Data de Geração:** YYYY-MM-DD HH:MM
- **Status do Gate Determinístico (`eval_gate.py`):** PASS

## 1. Resumo Executivo da Entrega
[Descrição objetiva do escopo entregue, milestones concluídos e impacto arquitetural.]

## 2. Rastreabilidade & Governança Aplicada
- **Constituição & Design System:** `docs/sdd/CONSTITUTION.md` + `DESIGN.md` (WCAG 2.1 AA validado)
- **ADRs Aplicados:** [Lista de ADRs vigentes]
- **Threat Model STRIDE:** [Aplicável / Não aplicável]
- **SBOM Gerado:** `docs/sdd/sbom.cdx.json`

## 3. Evidências de Qualidade, Segurança & FinOps
- **Resultado `eval_gate.py --stage 5`:** PASS (0 violações de segredos, LGPD, A11y ou migrações destrutivas)
- **Cobertura de Testes:** >= 85%
- **Métricas de Execução (`METRICS.json`):** [Aprovações de primeira, auto-fix retries e custo estimado]

## 4. Histórico de Commits & Artefatos Alterados
[Lista gerada automaticamente pelo `scripts/alm_sync.py dossier`]

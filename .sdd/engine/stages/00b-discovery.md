# Estágio 00b: Descoberta em Projeto Existente (`/sdd-discovery`)

- **Papel:** `.sdd/engine/agents/builder.md` (`sdd-builder`)
- **Skill:** `.sdd/engine/bundled-skills/grill-me/SKILL.md`
- **Idioma Obrigatório:** Inicie em **Português Brasileiro (`pt-BR`)** na Pergunta 0 e adote o idioma escolhido pelo usuário em todas as respostas e documentos.

## Fluxo Obrigatório
1. **Pergunta 0 — Escolha de Idioma (fora do teto de domínio):**
   - Confirme o idioma preferido para interações, perguntas, revisões e documentação *(padrão recomendado: `pt-BR` — Português Brasileiro)* e grave em `sdd-runtime.language`.
2. **Mapeamento Determinístico do Código Legado:**
   - Se `docs/arquitetura.md` ainda não existir, identifique a stack do repositório (usando `.sdd/engine/profiles/` como referência) e gere o rascunho de `docs/arquitetura.md` com o bloco `json sdd-runtime` (incluindo `"language"`).
   - Execute `python .sdd/engine/scripts/discovery.py` para gerar `.sdd/state/.sdd-code-map.json` a partir do código real.
3. **Alinhamento Curto (`grill-me`, máx. 5 perguntas de domínio, 1 por turno):**
   - Confirme objetivo atual, termos canônicos já usados no código, padrões visuais existentes (se `interface_visual: true`) e quais **novas evoluções/fatias** o usuário quer construir a partir de agora.
4. **Documentação de Baseline sem Inflação:**
   - Preencha `## 5. Baseline Existente` em `docs/arquitetura.md` (`<= 15` linhas resumindo módulos/rotas atuais).
   - Gere `docs/visao.md` (`<= 80` linhas, refletindo nomes reais do código no Glossário).
   - Se `interface_visual: true`, documente o padrão visual em `/DESIGN.md` (excl. Seção 4 `<= 90` linhas): se houver protótipos em `design-prototypes/` (`.html`, `.png`, `.jpg`, `.jpeg`, `.webp`), extraia fielmente o sistema visual (Seções 1–3, 5 e 6) separando estritamente **estilo × conteúdo** (proibido copiar textos/menus/telas fictícias; se houver mais de 3 arquivos, confirme com o usuário os 1–3 principais; se houver apenas imagens e o modelo não suportar visão, avise o usuário). Caso contrário, extraia do padrão visual existente no código.
   - Gere `docs/requisitos.md` contendo **exclusivamente novas fatias verticais** (nunca liste funcionalidades legadas como `[x]`).
5. **Inicialização e Diagnóstico:**
   - Execute `python .sdd/engine/scripts/eval_gate.py init-state`
   - Execute `python .sdd/engine/scripts/eval_gate.py doctor`
6. **Encerramento:**
   - Oriente o usuário a iniciar a primeira evolução com `/sdd-story US-001`.

# Backlog de Requisitos (Fatias Verticais)

> Regras: toda linha entrega valor ponta a ponta (dados + regra + superfície + entrada + teste).
> Exceção única de bootstrap: `US-000` (Walking Skeleton de qualidade).
> Nunca detalhar uma story antes da anterior estar `[x]`.
> Legenda: `[ ]` Pendente | `[~]` Em andamento | `[x]` Concluída

## Baseline Legado (não é backlog)
- Site estático já entregue: 14 seções, 7 módulos JS, i18n PT/EN/ES, formulários Web3Forms, `/DESIGN.md`. Baseline detalhado em `docs/arquitetura.md` §5.

| Status | ID | Fatia Vertical (Objetivo) | Prioridade | Depende de |
| :---: | :--- | :--- | :---: | :--- |
| `[~]` | `US-000` | Walking skeleton de qualidade: `package.json` com scripts `build`/`dev`/`test`, pasta `tests/` com smoke do bundle e do servidor, runner verde | Crítica | — |
| `[ ]` | `US-001` | Formulários blindados: honeypot + hCaptcha + timeout (`AbortController`) no Web3Forms, com estado de sucesso/erro acessível e teste do fluxo | Alta | `US-000` |
| `[ ]` | `US-002` | Modais acessíveis: focus trap, retorno de foco ao elemento de origem e fallback `<noscript>`, com teste de teclado | Média | `US-000` |
| `[ ]` | `US-003` | SEO técnico: `robots.txt`, `sitemap.xml`, canonical, Open Graph/Twitter Cards e JSON-LD (`Organization`, `FAQPage`), com meta por idioma | Média | `US-000` |
| `[ ]` | `US-004` | i18n completo: tradução de `placeholder`, `aria-label`, `title`, `meta description`/OG e `hreflang` para EN e ES, com teste de cobertura | Média | `US-000` |
| `[ ]` | `US-005` | Smoke HTTP do servidor estatico: validar GET /, bundle, 404 e bloqueio de path traversal | Média | `US-000` |

## Fora do Backlog Atual
- Build moderno (esbuild/ESM, bundle fora do Git): candidato a `US-005` após `US-000`.
- Pré-renderização/SSG, persistência de ROI na URL e CSP/headers: dependem de decisão futura de build/hospedagem.

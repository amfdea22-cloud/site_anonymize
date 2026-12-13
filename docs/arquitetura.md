---
sdd-runtime:
  language: pt-BR
project: site_anonymize
status: rascunho
version: 0.1.0
updated: 2026-12-13
---

# Arquitetura — Site ANONYMIZE

> Documento base para o SDD Orchestrator. Descreve o sistema **como ele é hoje**, não como deveria ser.
> Itens marcados com ⚠️ são riscos ou dívidas técnicas reconhecidas.

## 1. Visão geral

Landing page institucional/comercial de página única da **ANONYMIZE** — plataforma de anonimização irreversível de dados pessoais e tarjamento automatizado de documentos, posicionada para conformidade com **LGPD** (Lei 13.709/2018) e **LAI** (Lei 12.527/2011).

| Aspecto | Definição |
|---|---|
| Tipo de produto | Site estático (SPA de uma página), sem backend próprio de negócio |
| Objetivo | Aquisição B2B (órgãos públicos e escritórios): demo/orçamento, conta grátis, WhatsApp |
| Idiomas | `pt` (padrão), `en`, `es` |
| Dependências de runtime | Nenhuma (zero npm). Apenas Node.js para build e servidor local |
| Persistência | `localStorage` (idioma + preferências de cookies). Nenhum banco de dados |
| Integração externa | Web3Forms (envio de formulários), WhatsApp `wa.me`, Google Fonts |

## 2. Stack e restrições

- **HTML5 + CSS3 + JavaScript ES2020** puro. Sem framework, sem bundler, sem `package.json`.
- Módulos fonte em `scripts/*.js` (ES Modules com `import`/`export`).
- Build caseiro (`build.mjs`) concatena os módulos em um **IIFE** e publica `scripts/app.bundle.js`.
- Formatação visual centralizada em tokens CSS (`styles/design-system.css`).
- Servidor local mínimo em `server.mjs` (Node `http`, bind em `127.0.0.1`, porta `4173`).

Consequências:
- ✅ Deploy trivial (qualquer host estático), superfície de ataque pequena, sem supply chain npm.
- ⚠️ Sem `package.json`, não há `scripts` padronizados, versionamento de dependências, lint, formatação ou testes automatizados.

## 3. Estrutura de diretórios

```
site_anonymize/
├── index.html                  # Shell: meta, skip-link, slots de montagem, 1 script
├── build.mjs                   # Gerador do bundle (regex sobre os módulos)
├── server.mjs                  # Servidor estático de desenvolvimento
├── assets/
│   ├── logo-anonymize-light.svg
│   ├── logo-anonymize-dark.svg
│   └── logo-anonymize-icon.svg # Favicon
├── scripts/
│   ├── icons.js               # Biblioteca SVG inline (icon(), brandMarkSvg())
│   ├── i18n.js                # PAGE_META, DICT (PT→EN/ES), translateElement()
│   ├── data.js                # Conteúdo estruturado (copy, planos, FAQ, navegação)
│   ├── sections.js            # Renderizadores institucionais + esc()
│   ├── areas.js               # Renderizadores das áreas de produto
│   ├── modals.js              # Modais, constantes de contato, mailto/WhatsApp
│   ├── main.js                # Estado, orquestração, eventos, submit
│   └── app.bundle.js          # ⚠️ GERADO — não editar manualmente
├── styles/design-system.css    # ~60 KB, tokens + todos os componentes
├── docs/arquitetura.md         # Este documento
└── referencias/                # ⚠️ ignorado pelo git (PDF de referência)
```

## 4. Fluxo de renderização

Arquitetura **"slots + funções puras de view + estado único mutável"**:

```
index.html
  └─ 16 <div id="slot-*">  (header, hero, concept, redaction, multiformat,
                            comparison, techniques, lai, proxy, integrations,
                            implementation, roi, plans, faq, institutional,
                            footer, whatsapp, modal)

scripts/main.js
  ├─ state = { lang, mobileOpen, openDropdown, sim, roi, tech, faq, modal, ... }
  ├─ mount(id, html) → el.innerHTML = html; translateElement(el, state.lang)
  └─ renderAll() → chama cada render*() e monta no slot correspondente
```

1. `DOMContentLoaded` não é usado: `renderAll()` e `bindEvents()` executam no fim do bundle (`defer`).
2. Nenhuma reatividade: cada interação **muta `state`** e remonta **apenas o slot afetado**.
3. Eventos por **delegação global** (`document` `click`/`input`/`change`/`submit`/`keydown`, `window` `scroll`), despachados por atributos `data-*` (`data-set-lang`, `data-open-modal`, `data-faq-toggle`, `data-sim-cat`, ...).
4. Após remontagem, o foco é restaurado manualmente em sliders (`querySelector` + `focus()` + `setSelectionRange`).
5. Simulador do hero usa `setTimeout` encadeados (780/1450/2100 ms) registrados em `simTimers` e limpos por `clearSimTimers()`.

### 4.1 Mapa de renderizadores

| Slot | Função | Módulo |
|---|---|---|
| `slot-header` | `renderHeader(mobileOpen, openMenu, lang)` | `sections.js` |
| `slot-hero` | `renderHero(simState)` | `sections.js` |
| `slot-concept` | `renderConceptLgpd()` | `sections.js` |
| `slot-comparison` | `renderComparison(view)` | `sections.js` |
| `slot-techniques` | `renderTechniques(techState)` | `sections.js` |
| `slot-redaction` | `renderDocumentRedaction(inspectLayer)` | `sections.js` |
| `slot-lai` | `renderLgpdPracticeLai()` | `sections.js` |
| `slot-implementation` | `renderImplementationGuide(track)` | `sections.js` |
| `slot-plans` | `renderPlans(annual)` | `sections.js` |
| `slot-faq` | `renderFaq(faqState)` | `sections.js` |
| `slot-institutional` | `renderInstitutionalCta()` | `sections.js` |
| `slot-footer` | `renderFooter()` | `sections.js` |
| `slot-whatsapp` | `renderWhatsAppButton(lang)` | `sections.js` |
| `slot-roi` | `renderCostAndRoi(roiState)` | `areas.js` |
| `slot-multiformat` | `renderMultiformatAndSuite()` | `areas.js` |
| `slot-integrations` | `renderIntegrationsAndRegex(regexFilter)` | `areas.js` |
| `slot-proxy` | `renderPortalProxy()` | `areas.js` |
| `slot-modal` | `renderModal(modalState)` | `modals.js` |

## 5. Estado da aplicação

Objeto único `state` em `scripts/main.js` (sem imutabilidade):

| Grupo | Campos | Persistido |
|---|---|---|
| Idioma | `lang: 'pt' \| 'en' \| 'es'` | `localStorage.anonymize_lang` |
| Navegação | `mobileOpen`, `openDropdown` | não |
| Simulador | `sim.mode`, `sim.categories`, `sim.scanning`, `sim.extractTested`, `sim.justRedacted` | não |
| ROI | `roi.pagesPerMonth`, `roi.hourlyCost`, `roi.copied` | não |
| Técnicas | `tech.selectedId`, `tech.kFactor`, `tech.epsilon` | não |
| Comparativo/FAQ | `comparisonView`, `faq.filter`, `faq.openIds` | não |
| Implementação/Planos | `implTrack`, `annualBilling` | não |
| Modal | `activeModal`, `submitting`, `submitted*`, `prefillPages`, `cookies` | `cookies` em `localStorage.anonymize_cookie_prefs` |

Regras relevantes:
- `roi.pagesPerMonth` é sempre limitado a `[50, 50000]` (slider) e `[100, 50000]` (input/slider handler).
- ROI não é persistido: recarregar a página reseta a simulação (o modal de demo herda `state.roi.pagesPerMonth` como `prefillPages`).
- `prefers-reduced-motion` desativa apenas a animação automática inicial do simulador.

## 6. Build e execução

```powershell
node build.mjs     # regenera scripts/app.bundle.js a partir dos módulos
node server.mjs    # http://127.0.0.1:4173 (PORT opcional)
```

### 6.1 Como o bundle é produzido

`build.mjs` lê os 7 módulos na ordem `icons → i18n → data → sections → areas → modals → main`, remove **por regex** as linhas de `import ... from '...'` e os prefixos `export `, e concatena tudo dentro de `(() => { 'use strict'; ... })();`.

⚠️ **Fragilidades do build:**
- Ordem de concatenação é manual e implícita: mover código entre módulos pode quebrar a resolução de símbolos em runtime.
- A regex de `import` só remove imports de uma linha; imports multilinha ou `import()` dinâmico quebrariam o bundle.
- Sem minificação, tree-shaking, sourcemaps ou hashing: o bundle final tem **~211 KB** (praticamente a soma dos fontes).
- `scripts/app.bundle.js` é versionado no git → risco de divergência entre fonte e artefato publicado.
- Nenhuma validação automática (sem lint, sem type-check real — apenas `// @ts-check` dependente de editor).

## 7. i18n

- `PAGE_META` define `htmlLang` e `title` por idioma; `applyPageMeta()` aplica em `<html lang>` e `document.title`.
- `DICT` mapeia **texto em português normalizado** → `{ en, es }` (~centenas de entradas).
- `translateElement(root, lang)` percorre os nós de texto (`TreeWalker`) e substitui o conteúdo quando a chave normalizada existe; preserva espaços nas bordas.
- O seletor de idioma (`renderLanguageSwitcher`) grava a escolha e chama `renderAll()`.

⚠️ **Lacunas conhecidas do i18n:**
- Traduz **somente nós de texto**: `placeholder`, `aria-label`, `title`, `alt` e `meta description` permanecem em português em EN/ES.
- Como a chave é a frase completa em PT, qualquer ajuste de copy invalida silenciosamente a tradução (não há alerta de chave órfã).
- `PAGE_META` não inclui `description` nem Open Graph/Twitter Cards por idioma.
- Conteúdo vindo de `data.js` precisa estar no dicionário com a string exata, inclusive pontuação.

## 8. Design system

- Fonte única: `styles/design-system.css` (~60 KB), organizada por tokens em `:root`.
- Paleta: base clara (`#f8fafc`) + navy profundo (`#060d1a`) + acento azul (`#1d4ed8`) e ciano elétrico (`#00d4ff`).
- Tipografia: `Plus Jakarta Sans` (sans) e `JetBrains Mono` (mono), carregadas via Google Fonts com `preconnect`.
- Escala: `--radius-*`, `--shadow-*` (incluindo `--shadow-glow`), `--container-max: 1200px`, `--header-height: 76px`.
- Breakpoints: `max-width` **1120, 900, 680, 640, 400** + `prefers-reduced-motion`.
- Acessibilidade base: `:focus-visible`, `.sr-only`, skip-link `#conteudo-principal`, `aria-pressed` no seletor de idioma, `role="dialog" aria-modal="true" aria-labelledby="modal-title"` nos modais.

⚠️ Muitos estilos inline (`style="..."`) convivem com o CSS — dificulta CSP estrita e consistência visual.

## 9. Integrações externas e fluxo de conversão

### 9.1 Formulários

Modais identificados por `data-modal-form`: `signup` (conta grátis), `login` (demonstração), `demo` (orçamento).

Fluxo de `submit`:
1. `preventDefault()` e coleta via `FormData`.
2. `login` → apenas mensagem de demonstração (não autentica). ⚠️ Não há backend/SSO real.
3. `signup`/`demo` → `POST https://api.web3forms.com/submit` com `access_key`, `subject`, `from_name`, `replyto` e campos.
4. Sucesso (`res.ok && json.success`) → status `sent`, mensagem de confirmação.
5. Falha/exceção → status `fallback`, expondo `mailto:` pré-preenchido e link `wa.me`.
6. Não há timeout explícito no `fetch`, nem retry, nem telemetria de erro.

Contatos fixos em `modals.js`: `empresa.hubup@gmail.com` e `+55 81 99757-9346`.

### 9.2 Outras dependências

| Dependência | Uso | Risco |
|---|---|---|
| Web3Forms | Entrega dos leads por e-mail | `WEB3FORMS_ACCESS_KEY` pública no bundle → spam/abuso; depende de terceiro (sem SLA) |
| `wa.me` | Fallback de contato | Sem risco técnico; número exposto publicamente (intencional) |
| Google Fonts | Tipografia | Requisição a terceiro; LGPD (transferência internacional); falha degrada para fontes de sistema (ok) |

## 10. Segurança e privacidade

**Pontos positivos**
- `server.mjs` valida path traversal via `normalize` + `startsWith(ROOT)` e responde 403; escuta apenas em `127.0.0.1`.
- Sem cookies de sessão, sem autenticação real, sem banco de dados → superfície mínima.
- `esc()` em `sections.js` é usado nos renderizadores para conteúdo dinâmico.
- `localStorage` é sempre acessado dentro de `try/catch`.

**Riscos e pendências**
- ⚠️ Sem CSP, sem `X-Content-Type-Options`, sem `Referrer-Policy` (depende do host estático).
- ⚠️ Chave Web3Forms exposta → recomendar hCaptcha (suportado pelo Web3Forms), honeypot e restrição de domínio.
- ⚠️ Coleta de dados pessoais (nome, e-mail, telefone, órgão) sem prova de consentimento explícita, política de retenção ou base legal documentada além dos modais de Privacidade/DPO.
- ⚠️ Banner de cookies grava preferências, mas **não existe script de analytics** a ser bloqueado — o controle é hoje apenas declarativo.
- ⚠️ `referencias/` está no `.gitignore` (contém PDF de referência); confirmar ausência de dados sensíveis no repositório.
- ⚠️ `app.bundle.js` versionado: se contiver segredos futuros, eles vazam para o histórico.

## 11. Acessibilidade

Implementado: skip-link, `lang` dinâmico no `<html>`, `aria-pressed`, diálogo com `aria-modal` + `aria-labelledby`, `aria-hidden` em SVGs decorativos, fechamento por `Escape`, `prefers-reduced-motion`, `:focus-visible`.

⚠️ Lacunas:
- Modais não implementam **focus trap** nem devolvem o foco ao elemento de origem.
- `aria-label`/`placeholder` não são traduzidos (ver §7).
- Sem teste automatizado de acessibilidade (axe/Lighthouse) nem regressão visual.
- Conteúdo depende de JS para existir: sem bundle, a página fica vazia (sem `<noscript>`).

## 12. SEO e performance

- `index.html` entrega apenas metas básicas (`title`, `description`, favicon, viewport).
- HTML inicial **não contém o conteúdo** — todo o corpo é renderizado no cliente. ⚠️ Impacto direto em SEO e em LCP/CLS.
- Ausentes: `robots.txt`, `sitemap.xml`, canonical, Open Graph/Twitter Cards, JSON-LD (`Organization`, `FAQPage`, `SoftwareApplication`).
- Bundle único de ~211 KB sem code splitting, sem compressão/brotli no servidor local, sem cache com hash de conteúdo.
- Fontes de terceiro bloqueiam renderização da tipografia; considerar `font-display: swap` (já no `&display=swap`) e self-hosting.
- Sem `defer`/`async` para terceiros além do próprio bundle (`defer`).

## 13. Dívida técnica priorizada

| Prioridade | Item | Impacto |
|---|---|---|
| P0 | Adicionar `package.json` com scripts (`build`, `dev`, `lint`, `test`) e cadeia de validação | Base para qualquer automação de qualidade |
| P0 | Prevenção de spam nos formulários (hCaptcha/honeypot + restrição de domínio Web3Forms) e timeout no `fetch` | Proteção de receita e reputação |
| P1 | Eliminar o build por regex: adotar bundler real (esbuild/Vite) ou servir ES Modules nativos com `type="module"` | Corrige fragilidade estrutural do build |
| P1 | Não versionar `app.bundle.js` (gerar no CI/deploy) | Evita divergência fonte × artefato |
| P1 | Traduzir atributos (`placeholder`, `aria-label`, `title`) e `meta description`/OG por idioma | Qualidade do produto trilíngue |
| P1 | Pré-renderizar o HTML (SSG) ou adicionar fallback `<noscript>` | SEO e resiliência |
| P2 | Focus trap + retorno de foco nos modais | Acessibilidade |
| P2 | `robots.txt`, `sitemap.xml`, canonical, JSON-LD, OG/Twitter | Descoberta e compartilhamento |
| P2 | CSP e headers de segurança no host | Hardening |
| P2 | Dividir `data.js` (48 KB) e `sections.js` (67 KB) por domínio | Manutenibilidade |
| P2 | Persistir estado de ROI e simulador (ou URL state) | UX em recargas/compartilhamento |

## 14. Alinhamento com o SDD

| Fase | Foco neste projeto |
|---|---|
| `init` | Criar `.sdd/`, registrar `sdd-runtime.language: pt-BR`, validar este documento |
| `discovery` | Formalizar personas (gestor público, DPO, escritório), jobs-to-be-done, métricas de conversão, requisitos de LGPD |
| `spec` | Especificar requisitos por área (hero/simulador, ROI, planos, formulários, i18n, SEO, a11y) com critérios verificáveis |
| `story` / `build` | Fatiar por dívida priorizada (§13), com testes automatizados e preview |
| `review` | Auditoria independente (`sdd-auditor`, somente leitura) sobre o diff |

## 15. Decisões arquiteturais registradas (ADR resumido)

| # | Decisão | Motivo | Revisitar se |
|---|---|---|---|
| 1 | Zero dependências de runtime | Deploy simples, sem supply chain | Surgir necessidade de SSR/SSG ou i18n robusto |
| 2 | Estado único mutável + remontagem por slot | Simplicidade sem framework | Crescer o número de interações cruzadas |
| 3 | Bundle IIFE gerado por regex | Evitar toolchain | Sempre — é a maior fragilidade (§6.1) |
| 4 | i18n por dicionário de frase PT | Não duplicar markup | Copy mudar com frequência ou precisar de hreflang |
| 5 | Web3Forms como backend de contato | Sem servidor próprio | Volume/latência/SLA exigirem API própria |
| 6 | CSS único com tokens | Consistência visual | Precisar de CSS crítico por rota |

---

**Próximo passo:** executar `/sdd-init` para materializar `.sdd/engine` e validar/substituir o estado de bootstrap em `.sdd/state/.sdd-state.json`; em seguida `/sdd-discovery`.

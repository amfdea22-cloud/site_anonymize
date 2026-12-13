# Arquitetura — ANONYMIZE (site institucional)

## 1. Stack e Configuração de Runtime
- **Linguagem / Framework:** HTML5, CSS3 e JavaScript ES2020 puro (ES Modules). Sem framework e sem dependências npm.
- **Build:** `build.mjs` concatena `scripts/*.js` em `scripts/app.bundle.js` (IIFE) removendo `import`/`export` por regex.
- **Banco de Dados:** não se aplica — site estático; estado apenas em `localStorage`.
- **Execução Local:** `node build.mjs` e `node server.mjs` → `http://127.0.0.1:4173` (porta via `PORT`).
- **Testes:** Node Test Runner nativo (`node --test`), zero dependências; suíte a partir de `tests/`.

```json sdd-runtime
{
  "language": "pt-BR",
  "project_type": "static-site",
  "interface_visual": true,
  "routing_mode": "explicit",
  "route_files": ["index.html"],
  "test_files": ["tests/**/*.test.js"],
  "migration_globs": [],
  "test_cmd_story": ["node", "--test", "tests/"],
  "test_cmd_full": ["node", "--test", "tests/"],
  "lint_cmd": [],
  "lint_extensions": [],
  "max_file_lines": 400,
  "agent_models": {
    "builder": "",
    "auditor": ""
  },
  "smoke_cmd": [],
  "smoke_base_url": "",
  "smoke_default_routes": [],
  "smoke_timeout_sec": 60,
  "smoke_on": "build"
}
```

## 2. Estrutura de Pastas
- `index.html` — shell com skip-link, metas e 18 slots de montagem.
- `scripts/` — módulos ES: `icons`, `i18n`, `data`, `sections`, `areas`, `modals`, `main` (+ `app.bundle.js` gerado).
- `styles/design-system.css` — tokens e todos os componentes visuais.
- `assets/` — logos SVG (light, dark, ícone/favicon).
- `docs/` — visão, requisitos, arquitetura e `stories/`.
- `build.mjs` / `server.mjs` — gerador de bundle e servidor estático de desenvolvimento.
- `referencias/` — material de referência (ignorado no Git).

## 3. Padrões de UI e Navegação (Contrato Canônico)
- **Interface Visual:** `Sim` — contrato único em `/DESIGN.md` (paleta, tipografia, componentes, menu e modais).
- **Autoridade Única:** `/DESIGN.md` é o único documento canônico de UI; proibido redefinir tokens ou componentes fora dele.

## 4. Regras Transversais (Dados e Segurança)
- **Persistência:** sem banco; `localStorage` apenas para idioma (`anonymize_lang`) e cookies (`anonymize_cookie_prefs`), sempre em `try/catch`.
- **Autenticação / Autorização:** não existe login real; o modal `login` é demonstração — nenhuma rota ou ação é protegida.
- **Proteção de Dados:** conteúdo dinâmico passa por `esc()`; nenhum segredo de servidor. A `access_key` do Web3Forms é pública por design do provedor e exige mitigação antiabuso (hCaptcha/domínio restrito).
- **Falha Segura:** falha no envio cai em fallback `mailto:`/`wa.me` sem expor stack trace; `fetch` sem timeout é dívida conhecida.
- **Servidor Local:** `server.mjs` valida path traversal (`normalize` + `startsWith`) e escuta somente em `127.0.0.1`.

## 5. Baseline Existente
- SPA de uma página com 14 seções montadas no cliente: hero, conceito LGPD, tarjamento, multiformato, comparativo, técnicas, LAI, proxy, integrações, implementação, ROI, planos, FAQ e CTA institucional.
- Componentes globais: header com mega-menu, footer, botão WhatsApp e modal polimórfico (signup, login, demo, cookies, DPO, termos, privacidade, API).
- `main.js` concentra estado único mutável, montagem por slot, delegação global de eventos e submit para Web3Forms.
- `data.js` centraliza copy, navegação, planos, FAQ e listas técnicas; `i18n.js` traduz nós de texto via dicionário PT→EN/ES.
- Total aproximado: 7 módulos JS (~213 KB concatenados), 1 CSS (~60 KB), sem `package.json`, lint, testes ou CI.

## 6. Decisões Técnicas Registradas
- **2026-12-13 Zero dependências de runtime:** deploy estático simples, sem supply chain npm; revisitado se houver necessidade de SSG/SSR.
- **2026-12-13 i18n por dicionário de frase em PT:** evita duplicar markup; revisitado se a copy mudar com frequência.
- **2026-12-13 Web3Forms como backend de contato:** dispensa servidor próprio; revisitado se volume/SLA exigirem API dedicada.
- **2026-12-13 Node Test Runner nativo:** mantém zero dependências e roda em Node 24.

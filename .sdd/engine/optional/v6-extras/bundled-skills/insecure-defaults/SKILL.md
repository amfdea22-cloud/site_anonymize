---
name: insecure-defaults
description: Detector de configuracoes inseguras fail-open, segredos de fallback, timeouts ausentes e controles de seguranca opcionais.
---

# Auditoria de Padrões Inseguros (`insecure-defaults`)

Varra código de produção, configurações (`settings.py`, `.env.example`, `docker-compose.yml`) e middlewares em busca de:

1. **Segredos ou Chaves de Fallback:** Expressões como `os.getenv("SECRET_KEY", "dev-secret")` ou tokens hardcoded. Variáveis críticas devem falhar de forma segura (*fail-closed*) se ausentes em produção.
2. **Modo Debug & CORS Aberto:** `DEBUG = True`, `ALLOWED_HOSTS = ["*"]` ou `Access-Control-Allow-Origin: *` em rotas autenticadas.
3. **Chamadas Externas sem Timeout ou TLS:** Requisições HTTP/LLM sem `timeout=` explícito ou com `verify=False`.
4. **Containers & Banco Expostos:** Serviços Docker rodando como `root` ou portas de banco de dados publicadas diretamente no host (`0.0.0.0:5432`).

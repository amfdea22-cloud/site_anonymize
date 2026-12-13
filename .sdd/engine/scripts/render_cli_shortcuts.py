#!/usr/bin/env python3
"""Renderiza deterministicamente os 28 atalhos Multi-CLI + 4 agentes nativos a partir do commands.manifest.json."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from _sdd_common import read_text_norm, write_utf8_nobom


def render_shortcut_content(target_name: str, target_cfg: dict[str, str], cmd: dict[str, Any]) -> str:
    arg_token = target_cfg["arg_token"]
    prompt = cmd["prompt"].replace("{{ARG}}", arg_token)
    desc = cmd["description"]
    native_agent = cmd.get("native_agent", "")

    if target_name == "claude" and native_agent == "sdd-auditor":
        prompt = (
            "DELEGAÇÃO DE SUBAGENTE (Claude Code): invoque o subagente nativo `sdd-auditor` "
            "(somente-leitura, `disallowedTools: Write, Edit`) com contexto limpo para executar esta auditoria. "
            + prompt
        )

    if target_cfg["ext"] == ".toml":
        esc_desc = desc.replace('"', '\\"')
        esc_prompt = prompt.replace('"""', '\\"\\"\\"')
        return f'description = "{esc_desc}"\nprompt = """\n{esc_prompt}\n"""\n'

    lines = ["---", f"description: {desc}"]
    if target_name == "opencode" and native_agent:
        lines.append(f"agent: {native_agent}")
    lines.append("---")
    return "\n".join(lines) + f"\n{prompt}\n"


def render_yaml_permissions(perm_map: dict[str, Any]) -> list[str]:
    lines: list[str] = ["permission:"]
    for key, val in perm_map.items():
        if isinstance(val, dict):
            lines.append(f"  {key}:")
            for pattern, action in val.items():
                esc_pat = pattern.replace('"', '\\"')
                lines.append(f'    "{esc_pat}": {action}')
        else:
            lines.append(f"  {key}: {val}")
    return lines


def render_native_agent_content(target_name: str, agent_cfg: dict[str, Any], model: str = "") -> str:
    desc = agent_cfg["description"]
    body = agent_cfg["body"].rstrip()
    model_clean = model.strip()
    if target_name == "opencode":
        fm_lines = [
            "---",
            f"description: {desc}",
            f"mode: {agent_cfg['opencode_mode']}",
        ]
        if model_clean:
            fm_lines.append(f"model: {model_clean}")
        fm_lines.extend(render_yaml_permissions(agent_cfg["opencode_permission"]))
        fm_lines.append("---")
        return "\n".join(fm_lines) + f"\n{body}\n"
    if target_name == "claude":
        lines = [
            "---",
            f"name: {agent_cfg['name']}",
            f"description: {desc}",
        ]
        if model_clean:
            lines.append(f"model: {model_clean}")
        if agent_cfg.get("claude_disallowed_tools"):
            lines.append(f"disallowedTools: {agent_cfg['claude_disallowed_tools']}")
        lines.append("---")
        return "\n".join(lines) + f"\n{body}\n"
    raise ValueError(f"Target sem suporte a agente nativo: {target_name}")


def compute_rendered_map(source_root: Path) -> dict[str, str]:
    manifest_path = source_root / "cli-shortcuts" / "commands.manifest.json"
    manifest = json.loads(read_text_norm(manifest_path))
    rendered: dict[str, str] = {}
    for target_name, target_cfg in manifest["targets"].items():
        for cmd in manifest["commands"]:
            rel = f"cli-shortcuts/{target_cfg['dir']}/{cmd['name']}{target_cfg['ext']}"
            rendered[rel] = render_shortcut_content(target_name, target_cfg, cmd)
        agents_dir = target_cfg.get("agents_dir", "")
        if agents_dir:
            for ag in manifest.get("native_agents", []):
                rel_ag = f"cli-shortcuts/{agents_dir}/{ag['name']}.md"
                rendered[rel_ag] = render_native_agent_content(target_name, ag)
    return rendered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gera os 28 atalhos Multi-CLI + 4 agentes nativos")
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--check", action="store_true", help="Apenas valida paridade sem gravar")
    args = parser.parse_args(argv)
    source = args.source.resolve()
    rendered = compute_rendered_map(source)

    if args.check:
        mismatches: list[str] = []
        for rel, expected in sorted(rendered.items()):
            fpath = source / rel
            if not fpath.exists() or read_text_norm(fpath) != expected:
                mismatches.append(rel)
        if mismatches:
            print("[cli-parity] FAIL — arquivos divergentes:", ", ".join(mismatches), file=sys.stderr)
            return 1
        print(f"[cli-parity] OK — {len(rendered)} artefatos (28 comandos + 4 agentes nativos) sincronizados.")
        return 0

    for rel, content in sorted(rendered.items()):
        write_utf8_nobom(source / rel, content)
    print(f"[render-cli] {len(rendered)} artefatos (28 comandos + 4 agentes nativos) gerados com sucesso.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

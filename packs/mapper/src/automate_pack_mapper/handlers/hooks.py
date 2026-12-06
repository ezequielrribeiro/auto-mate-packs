"""Handler do ``/mapper hooks``: hooks de git do workspace."""

from __future__ import annotations


def run(pack, args):
    from automate_pack_mapper import hooks
    from automate_pack_mapper.core.engine import MapperEngine

    action = args.action or "status"
    engine = MapperEngine(
        config_path=args.get("config"),
        interactive=False,
        project=args.get("project"),
    )

    if action == "install":
        installed = hooks.install(engine.config)
        print(f"hooks instalados: {', '.join(installed)}")
        return True, {"installed": installed}

    if action == "uninstall":
        removed = hooks.uninstall(engine.config)
        print(f"hooks removidos: {', '.join(removed) if removed else 'nenhum'}")
        return True, {"removed": removed}

    if action == "status":
        state = hooks.status(engine.config)
        for name in ("post-commit", "post-merge"):
            print(f"{name}: {'instalado' if state.get(name) else 'ausente'}")
        print(f"log: {state['log']}")
        return True, state

    print(f"[mapper] acao de hooks desconhecida: {action}")
    return False, {"error": "acao desconhecida"}

"""Catálogo dos comandos do ``playwright-cli`` expostos pelo pack.

O catálogo é estático para dar descoberta e *usage* ao ``/help`` e ao
catálogo MCP. O subcomando ``run`` encaminha qualquer argumento cru, então
comandos novos do ``playwright-cli`` continuam acessíveis sem atualizar o pack.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CliCommand:
    """Um comando do ``playwright-cli``."""

    name: str
    usage: str
    description: str
    group: str


def markup_safe(usage: str) -> str:
    """Escapa ``[`` para o Rich não interpretar placeholders como markup."""
    return (usage or "").replace("[", r"\[")


def _cmd(group: str, name: str, usage: str, description: str) -> CliCommand:
    return CliCommand(
        name=name,
        usage=markup_safe(usage or "[opções]"),
        description=description,
        group=group,
    )


COMMANDS: tuple[CliCommand, ...] = (
    # Core
    _cmd("core", "open", "[url] [--headed] [--browser=<tipo>] [--persistent] [--config=<arquivo>]", "Abre o browser, opcionalmente navegando para uma URL"),
    _cmd("core", "attach", "[nome] [--cdp=<url>] [--extension=<navegador>] [--config=<arquivo>]", "Conecta a um browser em execução"),
    _cmd("core", "close", "", "Fecha o browser da sessão"),
    _cmd("core", "detach", "", "Desconecta de um browser anexado sem fechá-lo"),
    _cmd("core", "goto", "<url>", "Navega para uma URL"),
    _cmd("core", "type", "<texto> [--submit]", "Digita texto em um elemento editável"),
    _cmd("core", "click", "<alvo> [botão] [--modifiers=<tecla>]", "Clica em um elemento da página"),
    _cmd("core", "dblclick", "<alvo> [botão] [--modifiers=<tecla>]", "Clique duplo em um elemento da página"),
    _cmd("core", "fill", "<alvo> <texto> [--submit]", "Preenche um campo editável"),
    _cmd("core", "drag", "<origem> <destino>", "Arrasta e solta entre dois elementos"),
    _cmd("core", "drop", "<alvo> [--path=<arquivo>] [--data=<tipo=conteúdo>]", "Solta arquivos ou dados em um elemento"),
    _cmd("core", "hover", "<alvo>", "Passa o mouse sobre um elemento"),
    _cmd("core", "select", "<alvo> <valor>", "Seleciona uma opção em um dropdown"),
    _cmd("core", "upload", "<arquivos...>", "Envia arquivos pelo seletor de arquivos aberto"),
    _cmd("core", "check", "<alvo>", "Marca um checkbox ou radio button"),
    _cmd("core", "uncheck", "<alvo>", "Desmarca um checkbox ou radio button"),
    _cmd("core", "snapshot", "[alvo] [--depth=<n>] [--filename=<arquivo>] [--boxes]", "Captura snapshot da página com refs dos elementos"),
    _cmd("core", "find", "<texto> [--regex] [--max-results=<n>] [--filename=<arquivo>]", "Busca texto ou regex no snapshot da página"),
    _cmd("core", "eval", "<função> [alvo] [--filename=<arquivo>] [--format=<formato>]", "Avalia JavaScript na página ou em um elemento"),
    _cmd("core", "dialog-accept", "[prompt]", "Aceita um diálogo da página"),
    _cmd("core", "dialog-dismiss", "", "Dispensa um diálogo da página"),
    _cmd("core", "resize", "<largura> <altura>", "Redimensiona a janela do browser"),
    _cmd("core", "delete-data", "", "Apaga os dados da sessão"),
    # Navegação
    _cmd("navigation", "go-back", "", "Volta para a página anterior"),
    _cmd("navigation", "go-forward", "", "Avança para a próxima página"),
    _cmd("navigation", "reload", "", "Recarrega a página atual"),
    # Teclado
    _cmd("keyboard", "press", "<tecla>", "Pressiona uma tecla do teclado"),
    _cmd("keyboard", "keydown", "<tecla>", "Mantém uma tecla pressionada"),
    _cmd("keyboard", "keyup", "<tecla>", "Solta uma tecla pressionada"),
    # Mouse
    _cmd("mouse", "mousemove", "<x> <y>", "Move o mouse para uma posição"),
    _cmd("mouse", "mousedown", "[botão]", "Pressiona o botão do mouse"),
    _cmd("mouse", "mouseup", "[botão]", "Solta o botão do mouse"),
    _cmd("mouse", "mousewheel", "<dx> <dy>", "Rola a roda do mouse em pixels"),
    # Captura
    _cmd("capture", "screenshot", "[alvo] [--filename=<arquivo>] [--full-page] [--type=<formato>] [--hires]", "Captura screenshot da página ou de um elemento"),
    _cmd("capture", "pdf", "[--filename=<arquivo>]", "Salva a página atual como PDF"),
    # Abas
    _cmd("tabs", "tab-list", "", "Lista as abas abertas"),
    _cmd("tabs", "tab-new", "[url] [--isolated-context=<nome>]", "Abre uma nova aba"),
    _cmd("tabs", "tab-close", "[índice]", "Fecha uma aba"),
    _cmd("tabs", "tab-select", "<índice>", "Seleciona uma aba"),
    # Storage
    _cmd("storage", "state-load", "<arquivo>", "Carrega estado de storage (cookies, localStorage) de um arquivo"),
    _cmd("storage", "state-save", "[arquivo]", "Salva o estado de storage atual em um arquivo"),
    _cmd("storage", "cookie-list", "[--domain=<domínio>] [--path=<caminho>]", "Lista cookies da sessão"),
    _cmd("storage", "cookie-get", "<nome>", "Obtém um cookie pelo nome"),
    _cmd("storage", "cookie-set", "<nome> <valor> [--domain=...] [--path=...] [--httpOnly] [--secure] [--sameSite=...]", "Define um cookie"),
    _cmd("storage", "cookie-delete", "<nome> [--domain=...] [--path=...]", "Remove um cookie"),
    _cmd("storage", "cookie-clear", "", "Limpa todos os cookies"),
    _cmd("storage", "localstorage-list", "", "Lista os pares chave-valor do localStorage"),
    _cmd("storage", "localstorage-get", "<chave>", "Obtém um valor do localStorage"),
    _cmd("storage", "localstorage-set", "<chave> <valor>", "Define um valor no localStorage"),
    _cmd("storage", "localstorage-delete", "<chave>", "Remove uma chave do localStorage"),
    _cmd("storage", "localstorage-clear", "", "Limpa o localStorage"),
    _cmd("storage", "sessionstorage-list", "", "Lista os pares chave-valor do sessionStorage"),
    _cmd("storage", "sessionstorage-get", "<chave>", "Obtém um valor do sessionStorage"),
    _cmd("storage", "sessionstorage-set", "<chave> <valor>", "Define um valor no sessionStorage"),
    _cmd("storage", "sessionstorage-delete", "<chave>", "Remove uma chave do sessionStorage"),
    _cmd("storage", "sessionstorage-clear", "", "Limpa o sessionStorage"),
    # Emulação
    _cmd("emulation", "set-color-scheme", "<scheme>", "Emula esquema de cor claro ou escuro"),
    _cmd("emulation", "clear-color-scheme", "", "Remove a emulação de esquema de cor"),
    _cmd("emulation", "set-reduced-motion", "<motion>", "Emula preferência de movimento reduzido"),
    _cmd("emulation", "clear-reduced-motion", "", "Remove a emulação de movimento reduzido"),
    _cmd("emulation", "set-forced-colors", "<colors>", "Emula modo de cores forçadas"),
    _cmd("emulation", "clear-forced-colors", "", "Remove a emulação de cores forçadas"),
    _cmd("emulation", "set-contrast", "<contrast>", "Emula preferência de contraste"),
    _cmd("emulation", "clear-contrast", "", "Remove a emulação de contraste"),
    _cmd("emulation", "set-media", "<media>", "Emula tipo de mídia CSS"),
    _cmd("emulation", "clear-media", "", "Remove a emulação de mídia CSS"),
    # Rede
    _cmd("network", "requests", "[--static] [--filter=<regex>] [--all] [--clear]", "Lista as requisições de rede da página"),
    _cmd("network", "request", "<índice>", "Mostra os detalhes de uma requisição de rede"),
    _cmd("network", "request-headers", "<índice>", "Mostra apenas os headers da requisição"),
    _cmd("network", "request-body", "<índice>", "Mostra apenas o body da requisição"),
    _cmd("network", "response-headers", "<índice>", "Mostra apenas os headers da resposta"),
    _cmd("network", "response-body", "<índice> [--filename=<arquivo>]", "Mostra o body da resposta"),
    _cmd("network", "route", "<padrão> [--status=<n>] [--body=<json>] [--body-file=<arquivo>] [--abort] [--upstream=<url>]", "Mocka, aborta ou modifica requisições de rede"),
    _cmd("network", "route-list", "", "Lista as rotas de rede ativas"),
    _cmd("network", "unroute", "[padrão]", "Remove rotas de rede"),
    _cmd("network", "network-state-set", "<online|offline>", "Define o estado da rede do browser"),
    _cmd("network", "config-print", "[--config=<arquivo>]", "Mostra a configuração resolvida do playwright-cli"),
    # DevTools
    _cmd("devtools", "console", "[nível] [--all] [--clear]", "Lista mensagens do console da página"),
    _cmd("devtools", "run-code", "[código] [--filename=<arquivo>]", "Executa um trecho de código Playwright"),
    _cmd("devtools", "recording-start", "", "Começa a gravar ações do usuário"),
    _cmd("devtools", "recording-stop", "", "Para a gravação e imprime as ações como código Playwright"),
    _cmd("devtools", "tracing-start", "", "Começa a gravar um trace"),
    _cmd("devtools", "tracing-stop", "", "Para a gravação do trace"),
    _cmd("devtools", "video-start", "[arquivo] [--size=<LxA>] [--cursor] [--fps=<n>]", "Começa a gravar vídeo da sessão"),
    _cmd("devtools", "video-stop", "", "Para a gravação de vídeo"),
    _cmd("devtools", "video-chapter", "<título> [--description=<texto>] [--duration=<ms>]", "Adiciona um capítulo ao vídeo"),
    _cmd("devtools", "video-show-actions", "[--duration=<ms>] [--position=<posição>]", "Anota as ações no vídeo"),
    _cmd("devtools", "video-hide-actions", "", "Remove as anotações de ações do vídeo"),
    _cmd("devtools", "show", "[--annotate] [--kill] [--port=<porta>]", "Abre o dashboard visual do playwright-cli"),
    _cmd("devtools", "pause-at", "<arquivo>:<linha>", "Executa um teste pausado até uma localização"),
    _cmd("devtools", "resume", "", "Retoma a execução de um teste pausado"),
    _cmd("devtools", "step-over", "", "Avança um passo na execução do teste"),
    _cmd("devtools", "generate-locator", "<alvo>", "Gera um locator Playwright para um elemento"),
    _cmd("devtools", "highlight", "[alvo] [--style=<css>] [--hide]", "Destaca um elemento com uma sobreposição visual"),
    # WebMCP
    _cmd("webmcp", "webmcp-list", "", "Lista as ferramentas WebMCP registradas pela página"),
    _cmd("webmcp", "webmcp-call", "<nome> [--params=<json>] [--frame=<frame>]", "Chama uma ferramenta WebMCP da página"),
    # Instalação e sessões
    _cmd("sessions", "install-browser", "[browser] [--with-deps] [--list] [--force] [--only-shell] [--no-shell]", "Instala um browser do Playwright"),
    _cmd("sessions", "list", "[--all] [--json]", "Lista as sessões do playwright-cli"),
    _cmd("sessions", "close-all", "", "Fecha todos os browsers do workspace"),
    _cmd("sessions", "kill-all", "", "Encerra à força os daemons do playwright-cli"),
)

COMMAND_NAMES = frozenset(entry.name for entry in COMMANDS)

# Nomes reservados pelo pack ou pelo dispatcher do Auto-Mate.
RESERVED_SUBCOMMANDS = frozenset(
    {"install", "doctor", "version", "commands", "help-command", "run", "help"}
)


def iter_commands() -> tuple[CliCommand, ...]:
    """Todos os comandos catalogados, em ordem estável."""
    return COMMANDS


def handler_name(command: str) -> str:
    """Nome da função gerada em ``handlers/run.py`` para um comando."""
    return "cmd_" + command.replace("-", "_").replace(".", "_")


def split_command(argv: list[str]) -> tuple[list[str], str | None, list[str]]:
    """Separa ``[opções globais] <comando> [args]`` de uma linha do CLI.

    ``-s``, ``--session`` e ``--config`` consomem o token seguinte quando não
    usam ``=``. Devolve ``(prefixo, comando, resto)``.
    """
    pre: list[str] = []
    index = 0
    while index < len(argv):
        token = str(argv[index])
        if token in ("-s", "--session", "--config") and index + 1 < len(argv):
            pre.extend([token, str(argv[index + 1])])
            index += 2
            continue
        if token.startswith("-"):
            pre.append(token)
            index += 1
            continue
        return pre, token, [str(item) for item in argv[index + 1 :]]
    return pre, None, []

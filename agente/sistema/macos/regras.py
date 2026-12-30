"""O que a política, o motor e as instruções precisam saber sobre o macOS.

Escrito sem um Mac para conferir: os nomes dos programas precisam ser revistos antes de existir um executor
(PORTABILIDADE.md). Na dúvida, as listas proíbem a mais.
"""
from __future__ import annotations

import re
from pathlib import Path

COMANDO = "./agente.sh"
CLAUDE = "claude"  # o Claude Code que vem com o claude-agent-sdk
EXEMPLOS = "google chrome, microsoft edge, safari"
COMPUTADOR = "Mac"
DICAS = "- No Editor de Texto, crie um documento novo e não altere anotações existentes.\n"
PROCESSO = r"^[\w .+-]+$"

NAVEGADORES = {"google chrome", "microsoft edge", "firefox", "opera", "brave browser", "vivaldi", "chromium", "arc",
               "safari", "sunbrowser"}
PROCESSOS_PROIBIDOS = {
    "terminal", "iterm2", "warp", "ghostty", "kitty", "alacritty", "wezterm-gui", "hyper", "tabby",
    "bash", "zsh", "sh", "python", "python3", "node", "claude", "code", "cursor", "electron", "xcode",
    "script editor", "automator", "shortcuts", "osascript",
    "system settings", "system preferences", "activity monitor", "console", "disk utility", "installer",
    "migration assistant", "directory utility", "screen sharing", "keychain access", "passwords",
    "securityagent", "loginwindow", "coreauthd", "universalaccessauthwarn", "spotlight", "dock", "controlcenter",
    "systemuiserver", "1password", "bitwarden", "keepassxc",
    "adspower", "adspower global", "flowerbrowser", "dolphin anty", "anty", "incogniton", "incogniton browser",
    "multilogin", "gologin", "orbita", "lauth",
}
APP_PROIBIDO = re.compile(
    r"com\.apple\.(Terminal|ScriptEditor|Automator|shortcuts|systempreferences|ActivityMonitor|Console|DiskUtility"
    r"|keychainaccess|Passwords|ScreenSharing|MigrateAssistant|installer|dt\.)|iterm2|visualstudio|VSCode|claude"
    r"|adspower|dolphin|anty|incogniton|lauth|://|\.(command|sh|tool|pkg|dmg|workflow|scpt)$", re.I)
EXPLORADOR = "finder"
CLASSES_EXPLORADOR = {"AXStandardWindow"}
MENUS_EXPLORADOR = {"AXMenu"}
CLASSE_DIALOGO = "AXSheet"
OCULTOS = {"", "windowserver", "textinputmenuagent"}
# "ctrl" chega ao sistema como Command (ver executores/base.py).
TECLAS_PROIBIDAS = [
    {"ctrl", "tab"}, {"ctrl", "espaco"}, {"ctrl", "alt", "esc"}, {"ctrl", "alt", "p"}, {"ctrl", "shift", "q"},
    {"f12"}, {"ctrl", "alt", "i"}, {"ctrl", "alt", "j"}, {"ctrl", "alt", "c"}, {"ctrl", "alt", "u"},
]
EXTENSOES_EXECUTAVEIS = {".app", ".command", ".sh", ".zsh", ".bash", ".tool", ".pkg", ".mpkg", ".dmg", ".workflow",
                         ".scpt", ".scptd", ".applescript", ".terminal", ".action", ".shortcut", ".webloc", ".dylib",
                         ".so", ".js", ".py", ".pyw", ".rb", ".pl", ".jar", ".exe", ".bat", ".cmd", ".ps1", ".msi",
                         ".vbs", ".plist", ".mobileconfig"}

APLICATIVOS_PADRAO: dict[str, str] = {}
ATALHOS_PADRAO: dict[str, str] = {}


def pastas_proibidas() -> list[Path]:
    casa = Path.home()
    return [*map(Path, ("/System", "/Library", "/Applications", "/usr", "/bin", "/sbin", "/etc", "/private/etc",
                        "/private/var", "/var", "/opt", "/cores", "/dev")), casa / "Library", casa / "Applications"]

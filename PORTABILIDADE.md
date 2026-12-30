# Levar o Kronos AI para outro computador

Situação em 13/12/2026: **funciona no Windows 10 e 11. No macOS ainda não abre**: o núcleo está separado e pronto, mas falta escrever a parte que controla o Mac, o que exige um Mac para testar.

## O que levar

| Item | Levar? | Observação |
|---|---|---|
| `agente\`, `testes\`, arquivos `.md`, `requirements*.txt`, `config.json`, `agente.bat` | sim | o programa |
| `conversas\` | sim | histórico completo |
| `arquivos\anexos\` e `arquivos\coladas\` | sim | cópias do que você anexou; sem elas, o histórico abre, mas sem os anexos |
| `skills\` | sim | suas skills, em texto; servem sem mudança em qualquer sistema |
| `permissoes.json` | sim | do Windows para o Mac, ficam sites, limites, limpeza e Meta. Programas, pastas, janelas e botões são pedidos de novo |
| `interface.json`, `meta_criados.json` | sim | preferências e registro do que foi criado na Meta |
| `.venv\` | não | é refeito no computador novo |
| `perfil_navegador\` | não | logins do navegador do agente, cifrados para este Windows; entre de novo |
| `dados_interface\`, `execucoes\` | não | cache e registros antigos |

Não vão em arquivo nenhum, de propósito: o login do Claude e o token da Meta. Entre de novo e cadastre o token de novo.

O projeto ainda não tem memória própria. Quando tiver, segue a regra dos dados, abaixo.

**Sincronização futura das skills:** cada uma é uma pasta independente, com nome fixo que não muda quando você a renomeia, e todo acesso passa pela classe `Acervo`, em `skills.py`. Uma versão na nuvem substitui ou espelha essa classe, sem mexer no motor nem na página. Nada disso foi implementado.

## Como copiar

1. Feche o Kronos AI.
2. No PowerShell, dentro da pasta do projeto, copie para um pendrive ou disco (troque `E:\` pelo seu):

```powershell
robocopy . "E:\AGENTE-IA" /E /XD .venv perfil_navegador dados_interface execucoes __pycache__
```

A cópia contém conversas e anexos. Trate o pendrive como pessoal e apague-a dele depois.

### Em outro Windows

Instale o Python 3.12 (64 bits) e, dentro da pasta copiada:

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install -r requirements-windows.txt
```

```powershell
.\agente.bat login
```

Depois, abra com dois cliques em `agente.bat`. Use uma pasta sua, como Downloads ou Documentos.

### No MacBook

Copie a pasta do mesmo jeito. Para continuar o desenvolvimento, instale o Python 3.12 para Apple Silicon (arm64, não a versão Intel) e, no Terminal, dentro da pasta:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-macos.txt
.venv/bin/python -m agente status
```

`status` só confere o login do Claude. Abrir a interface vai responder que a parte do macOS ainda não existe, até a próxima fase.

## Como o projeto está dividido

| Camada | Onde | Depende do sistema? |
|---|---|---|
| Inteligência: modelo, instruções, ferramentas, velocidade | `cerebros\`, `ferramentas.py`, `velocidade.py` | não |
| Regras e execução: motor, política, permissões, parada | `motor.py`, `politica.py`, `permissoes.py`, `parada.py` | não; leem nomes de programas e pastas em `regras` |
| Dados: histórico, anexos, documentos, skills | `historico.py`, `anexos.py`, `documentos.py`, `skills.py` | não |
| Página | `web\` | não; no Mac, os atalhos usam Command |
| Contrato do controle visual | `executores\base.py` | não |
| Controle visual, capturas, senhas e janela | `sistema\windows\`, futuramente `sistema\macos\` | **sim, e só aqui** |

`sistema\__init__.py` detecta o sistema e o processador e entrega o módulo certo. Em `config.json`, `"executor": "auto"` é este computador, qualquer que seja. Uma máquina na nuvem entra como outro valor: uma classe que cumpra `executores\base.py`, registrada em `executores\__init__.py`, sem mudar motor nem cérebro.

## O que falta para o Mac

Caminhos prováveis, a confirmar no Mac. Todos os pacotes de `requirements.txt` já têm versão para Apple Silicon.

| Módulo de `sistema\macos\` | Função | No Windows | Caminho provável no Mac |
|---|---|---|---|
| `regras` | programas, pastas e teclas proibidos | `regras.py` | **escrito, a conferir** |
| `mouse`, `teclado` | mover, clicar, digitar | SendInput | Quartz Events |
| `tela` | captura e percepção de mudanças | GDI | ScreenCaptureKit ou Quartz |
| `janelas` | listar, identificar, focar | user32 | Accessibility e Quartz Window Services |
| `aplicativos` | abrir programas, pastas e páginas | explorer.exe | NSWorkspace |
| `elementos` | botões, campos, textos | UI Automation e OCR do Windows | Accessibility e Vision. `dialogo_aceita_varios` e `escrever_campo` são opcionais: sem eles, o motor digita os caminhos, em lotes menores |
| `area` | área de transferência | user32 | NSPasteboard |
| `vigia` | Ctrl+Alt+P e painel | RegisterHotKey e Tk | atalho global e painel nativos |
| `captura` | menu + | PrintWindow e Tk | ScreenCaptureKit |
| `cofre` | senhas e tokens | Gerenciador de Credenciais | Keychain |
| `interface` | janela do Kronos | WebView2 | WKWebView, pelo pywebview |

Diferenças que vão aparecer:

- O macOS exige que você libere, em Ajustes do Sistema > Privacidade e Segurança, **Acessibilidade** e **Gravação de Tela**.
- A tela Retina tem mais pontos que coordenadas. O executor precisa converter.
- No macOS, janelas só podem ser criadas na thread principal. O painel e a marcação de região, que no Windows usam Tk em outra thread, terão de ser diferentes.
- Aplicativos podem ficar abertos sem janela, e o nome do programa não termina em `.exe`.
- Falta um `agente.sh` e adaptar alguns textos das ferramentas, que citam o menu Iniciar e o Explorador.

A parada de emergência vem primeiro: sem ela, o agente não deve controlar o Mac.

## Regras para as próximas fases

1. Nada de Windows fora de `sistema\windows\`. `testes.test_portabilidade` reprova se aparecer.
2. O núcleo tem de carregar sem o Windows. O mesmo teste imita um Mac para conferir.
3. Caminhos sempre com `pathlib`. Nos arquivos de dados, caminhos dentro do projeto são gravados relativos.
4. Dados novos (memória) em texto ou JSON UTF-8, dentro do projeto, sem caminhos do computador.
5. Dependência de um sistema só vai no `requirements-<sistema>.txt` dele. As comuns precisam ter versão para arm64.

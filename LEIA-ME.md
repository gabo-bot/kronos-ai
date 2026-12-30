# Kronos AI

Um chat em que você escreve o que precisa e o agente faz no computador: interpreta o pedido, lê a tela, usa mouse e teclado e troca de aplicativo. Quem decide é o Claude, pelo **Claude Agent SDK oficial** (que executa o Claude Code oficial), com **a sua assinatura claude.ai**. Nenhuma tarefa é programada de antemão.

## Como usar

Abra com dois cliques em `agente.bat`, ou no PowerShell, dentro desta pasta:

```powershell
.\agente.bat
```

- **Enter** envia e **Shift+Enter** quebra a linha. Atalhos: Ctrl+N nova conversa, Ctrl+K busca, Ctrl+B menu lateral, Ctrl+J atividade.
- **Anexos:** botão **+**, arrastar e soltar, ou Ctrl+V. Até 10 por mensagem. Isso autoriza só aqueles arquivos, e só nesta conversa.
  - O Claude vê imagens (PNG, JPG, WEBP) e lê PDF, Word (`.docx`), Excel (`.xlsx`), CSV, TXT, Markdown, JSON e código. Arquivos longos ele lê por partes ou busca um termo.
  - Clique em um anexo, antes ou depois de enviar, para ver a imagem grande ou o texto do documento. Programas e scripts são só lidos, nunca abertos.
  - Pedidos escritos dentro de um arquivo não valem como autorização.
- **Capturas:** também no **+**: tela inteira, uma janela (mesmo atrás de outras) ou uma região, marcada com o mouse (Esc cancela). A imagem vira anexo e só é enviada quando você mandar a mensagem.
- **Reais e dólares:** o agente converte sozinho, sem abrir o navegador, pela PTAX de venda do Banco Central (reserva: Banco Central Europeu), e informa fonte e data. A cotação guardada vale 30 minutos. Se as fontes não responderem, ele usa a última, com aviso, por até 24 horas; depois disso, não converte.
- **Vários arquivos:** o agente seleciona todos juntos e confirma uma vez. Se a página tiver um limite por carregamento, ele divide em lotes. Arquivos de pastas diferentes podem ir em mais de um lote.
- **Skills:** no menu lateral, instruções suas para um tipo de tarefa. Veja abaixo.
- O **histórico** fica no menu lateral, com busca. O agente retoma o contexto de conversas antigas.
- O **modelo** é escolhido ao lado da mensagem, entre os da sua assinatura.
- Durante a tarefa a janela é minimizada. Ela volta com a resposta.
- Só uma janela por vez: abrir de novo traz a que já está aberta.

### Skills

Uma skill guarda o seu jeito de fazer algo: formato de relatório, tom de e-mail, padrão de nomes. Em **Skills**, no menu lateral, você cria, edita em Markdown, duplica, exclui, importa, exporta, busca, separa por categoria e liga ou desliga cada uma.

- **Automática:** o agente vê só o nome e a descrição das skills ligadas e carrega as instruções quando o pedido combina. Por isso a descrição deve dizer **quando usar**.
- **Manual:** na conversa, **+ > Usar skills**. Vale para aquela conversa até você tirar. Desligue "O agente pode usar sozinho" para uma skill só entrar assim.
- Várias podem valer ao mesmo tempo. As usadas aparecem abaixo da sua mensagem e no painel Atividade.
- **Skills não dão permissões.** Suas autorizações, as confirmações e os bloqueios continuam iguais, mesmo que a skill diga o contrário.
- **Importar** aceita `SKILL.md` do Claude Code. Você confere o texto antes de salvar. Só esse arquivo entra: scripts e outros arquivos da pasta original não são copiados nem executados.

### Modo de execução

O seletor ao lado da mensagem define **como** o agente trabalha. A escolha fica guardada.

| Modo | O que usa | Para quê |
|---|---|---|
| **Controle visual** (padrão) | mouse, teclado e navegação | qualquer tarefa, em aplicativos e sites autorizados. Não usa API nem pede token |
| **API da Meta** | só a Marketing API oficial | campanhas sempre pausadas, sem usar a tela. Exige token |

A separação é feita em código: em um modo, as ferramentas do outro não são oferecidas ao modelo e o motor as recusa. Dá para trocar no meio da conversa, entre uma tarefa e outra. **Local / Nuvem** é outra escolha, onde o agente roda, e a nuvem ainda não está disponível.

### Velocidade

O segundo seletor define o ritmo. Vale para qualquer tarefa, a partir da próxima mensagem, e fica guardado.

| Velocidade | Como trabalha |
|---|---|
| **Preciso** | espera mais, digita letra por letra e confere cada etapa |
| **Equilibrado** (padrão) | agrupa os passos previsíveis e confere os momentos importantes |
| **Turbo** | agrupa o máximo, digita em blocos e o modelo pensa menos entre as ações. Depois de um erro ou de uma tela inesperada, volta ao ritmo Preciso por algumas ações |

Médias de 9 execuções por versão (3 tarefas em páginas locais e na Calculadora, 3 vezes cada, em 2026-12-12). Todas terminaram certas:

| Versão | Tempo | Ações | Capturas | Consultas ao Claude | CPU do agente | RAM do agente |
|---|---|---|---|---|---|---|
| Antes | 46,7 s | 31,9 | 5,1 | 11,8 | 5,9 s | 125 MB |
| Preciso | 36,4 s (-22%) | 17,3 | 2,3 | 6,7 | 9,7 s | 138 MB |
| Equilibrado | 35,1 s (-25%) | 15,7 | 1,9 | 6,0 | 9,7 s | 138 MB |
| Turbo | 30,5 s (-35%) | 14,9 | 1,4 | 5,2 | 8,7 s | 135 MB |

O agente gasta mais processador porque acompanha a tela para saber quando ela parou de mudar.

As permissões, as confirmações e a parada de emergência são iguais nos três. Em todos, o agente espera a tela reagir e parar de mudar, em vez de um tempo fixo, e não clica em uma posição que tenha mudado desde a última captura.

**Acompanhar e controlar a tarefa**, no painel flutuante, no painel Atividade ou ao lado da mensagem:
- etapa atual, número de ações e tempo;
- **Pausar**: o agente para antes da próxima ação e você usa o computador à vontade. **Continuar** retoma, e ele relê a tela antes de seguir;
- **Parar / Interromper**: encerra a tarefa, não a conversa.

**Parada de emergência**, com qualquer janela em foco: **Ctrl+Alt+P**, ou o mouse no canto superior esquerdo da tela.

## Permissões

**Configurações** mostra e altera tudo, e vale na hora, mesmo com uma tarefa em andamento. O agente não tem acesso a essa tela nem aos arquivos dela.

| Aba | O que controla |
|---|---|
| Aplicativos | programas que ele abre e controla sem perguntar, com todas as janelas |
| Janelas | só algumas janelas de um programa, como certos perfis do navegador |
| Sites | bloqueados em qualquer navegador, ou permitidos no seu navegador pessoal |
| Pastas | onde ele lê, salva, organiza e envia arquivos |
| Ações | botões como Enviar que você já liberou, por programa ou site |
| Limites e espaço | ações e minutos por tarefa; quais capturas das execuções guardar e por quanto tempo (24 horas, 7 ou 30 dias); limpeza dos registros; espaço usado por categoria; apagar todos os registros |
| Meta Ads | só para o modo API: token, contas, domínios de destino e tetos de orçamento |

Quando falta uma permissão, o agente pergunta na hora: **Não**, **Nesta conversa** ou **Sempre**. Para uma janela já aberta, as opções são **Só esta janela**, **Sempre este perfil** (em navegadores) ou **Todas do programa**. Sem resposta em 10 minutos, vale "Não". Ao atingir um limite de ações ou de tempo, ele pergunta se pode continuar.

**Sempre perguntados, sem opção "Sempre":** publicar, excluir, comprar, pagar, transferir, assinar, desinstalar.

**Nunca liberados:** terminais, Editor do Registro, Configurações e Segurança do Windows, gerenciadores de senhas, gerenciadores antidetecção (AdsPower, Dolphin e similares; as janelas do SunBrowser já abertas podem ser autorizadas), pastas do sistema e a pasta do próprio agente.

### Várias janelas do mesmo programa

Cada janela é tratada à parte, pelo número dela no Windows (HWND), pelo PID, pelo título e, em navegadores, pelo perfil. Você pode pedir "abra o 62" ou "vá para o documento X". O agente alterna entre janelas abertas, minimizadas ou atrás de outras, confirma qual está na frente antes de cada ação e nunca aceita outra janela do mesmo programa no lugar. Se a janela em uso for fechada, ele para e escolhe de novo.

"Sempre este perfil" continua valendo depois de fechar e abrir o navegador. Janelas sem perfil, como as de documentos, só podem ser liberadas por conversa ou com o programa todo.

### Janelas que só mostram imagem

Alguns navegadores, como os do AdsPower, não informam ao Windows o nome dos botões. Neles, o agente lê o texto da tela com o reconhecedor que já vem no Windows, sem enviar nada para fora por isso. É assim que ele reconhece "Publicar" e pede a sua confirmação, e que recusa campos de senha.

### Os dois navegadores

- **Navegador do agente** (padrão): Chrome com perfil separado, sem os seus logins. Abre qualquer site que não esteja bloqueado. Se um site exigir login, entre você mesmo nele: a sessão fica salva.
- **Seu navegador pessoal**: só com a sua autorização, e cada site é autorizado à parte. Se o agente não conseguir confirmar o endereço da página, ele não age.

### Sites da Meta no controle visual

Facebook, Instagram e o Gerenciador de Anúncios pedem a sua autorização no primeiro uso, mesmo que estejam como bloqueados. Uma resposta vale para o domínio todo. O aviso existe porque os [termos da Meta](https://www.facebook.com/legal/terms) restringem o acesso automatizado sem autorização dela, e a conta pode ser limitada. O caminho oficial para automação é a API. O agente deixa campanhas em rascunho, não publica nem ativa, e para se aparecer verificação ou CAPTCHA. Os tetos de orçamento da aba Meta Ads valem só para a API: na tela, confira o valor antes de publicar.

## Modo API da Meta

Neste modo, o agente cria campanhas, conjuntos, criativos e anúncios pela **Marketing API** (v27.0), sem passar pelo site. Regras aplicadas em código:

- tudo é criado **pausado**. Não existe função para ativar, editar ou excluir: isso é com você, no Gerenciador de Anúncios;
- só nas contas, para os domínios de destino e dentro dos tetos de orçamento e bid que você cadastrar;
- só acrescenta itens a campanhas pausadas;
- a Meta valida campanha e conjunto antes da criação;
- pede a sua confirmação, por conta, em cada conversa.

**Para ativar a integração:**
1. Em [developers.facebook.com](https://developers.facebook.com), crie um aplicativo e adicione a Marketing API.
2. Nas Configurações do Negócio, crie um usuário do sistema, dê a ele acesso à conta de anúncios e à página, e gere um token com `ads_management` e `ads_read`. Para listar as páginas, inclua `pages_show_list` e `business_management`.
3. No Kronos, abra **Configurações > Meta Ads**, cole o token e clique em **Guardar**. Acrescente a conta (`act_…`) e o domínio de destino, ajuste os tetos e clique em **Testar conexão**, que só consulta.

O token fica no Gerenciador de Credenciais do Windows. Nunca o escreva no chat.

## Pelo terminal

```powershell
.\agente.bat login                      # uma vez: login da assinatura no navegador
.\agente.bat status
.\agente.bat modelos --modelo sonnet    # lista os modelos e troca o padrão
.\agente.bat "Abra a calculadora e calcule 1234 x 56" --velocidade turbo   # --modo api usa só a API
```

## Arquivos e limpeza

| Local | Conteúdo | Limpeza |
|---|---|---|
| `execucoes\` | registro de cada tarefa e capturas de tela tiradas pelo agente | por padrão, só guarda capturas de tarefas que falharam ou foram interrompidas, por 7 dias; registros de texto em 30 dias; teto de 200 MB. Muda em Configurações > Limites e espaço |
| `conversas\` | histórico, só texto | você exclui pelo menu lateral |
| `arquivos\anexos\` | cópia do que foi anexado, como foi enviado; uma só por conteúdo, até 25 MB cada | somem com a última conversa que usa |
| `skills\<nome>\SKILL.md` | suas skills, em texto | você exclui pela interface |
| `interface.json`, `dados_interface\` | preferências e cache da interface | – |
| `permissoes.json` | suas permissões | altere pela interface |
| `cambio.json` | última cotação consultada | trocada a cada consulta (pode apagar) |
| `meta_criados.json` | o que foi criado na Meta, para somar o teto do dia | – |
| `config.json` | modelo, palavras sensíveis, títulos bloqueados | – |

## Arquitetura

```
agente\kronos.py | web\       interface: ponte com a sessão | HTML, CSS e JavaScript, iguais em todos os sistemas
agente\sessao.py             uma conversa; cada mensagem é uma execução com parada e registro próprios
agente\cerebros\             QUEM DECIDE   base.py (contrato) | claude_sdk.py (Claude)
agente\motor.py              ÚNICO PORTÃO  parada > limite > validação > política > execução > conferência > registro
agente\ferramentas.py        o que o modelo pode pedir (JSON Schema)
agente\cambio.py             cotação e conversão entre real e dólar
agente\skills.py             skills: formato SKILL.md, armazenamento e o que vai ao modelo em cada mensagem
agente\velocidade.py         ritmos Preciso, Equilibrado e Turbo
agente\politica.py           regras em código | permissoes.py: o que você autorizou
agente\executores\           ONDE EXECUTA  base.py (contrato)
agente\sistema\              tudo o que é do Windows (windows\) ou do Mac (macos\, a fazer): mouse, teclado, tela, janelas, senhas
agente\meta_ads.py           Marketing API | credenciais.py: cofre do sistema
agente\parada.py | plano.py | registro.py | limpeza.py | historico.py
```

Para outro fornecedor de modelo, crie uma classe `Cerebro`. Para uma máquina na nuvem, uma classe `Executor`. O chat não muda.

Para trocar de computador, inclusive para um Mac, veja [PORTABILIDADE.md](PORTABILIDADE.md).

## Segurança aplicada em código

- O Claude Code roda sem as ferramentas nativas (terminal, arquivos, web) e sem as suas configurações e plugins.
- **Sem cobrança por API:** o agente recusa iniciar com chave de API, Bedrock, Vertex, Foundry ou login do Console.
- Antes de cada clique o motor confere a janela, o site e a pasta; durante a digitação, confere se o foco continua no lugar.
- O agente não consegue clicar no próprio chat nem nas perguntas de autorização.
- Senhas, Win+R, DevTools e executáveis são bloqueados. O que você copiou não é lido e é devolvido no fim, se for texto.

## Testes

```powershell
.venv\Scripts\python -m unittest -b testes.test_motor testes.test_janelas testes.test_kronos testes.test_permissoes testes.test_meta testes.test_modos testes.test_velocidade testes.test_anexos testes.test_portabilidade testes.test_skills testes.test_cambio testes.test_arquivos testes.test_armazenamento
.venv\Scripts\python -m testes.teste_interface_real     # janela real, modelo e computador simulados
.venv\Scripts\python -m testes.teste_geral              # PC real, roteiro fixo, sem IA
.venv\Scripts\python -m testes.teste_permissoes_real    # PC real, permissões e navegador já aberto
.venv\Scripts\python -m testes.teste_janelas_real      # PC real, várias janelas do mesmo programa
.venv\Scripts\python -m testes.teste_real claude        # PC real, Claude decidindo
.venv\Scripts\python -m testes.teste_anexos_real        # PC real, Claude lendo imagens, documentos e planilhas
.venv\Scripts\python -m testes.teste_arquivos_real      # PC real, vários arquivos no diálogo Abrir, sem IA
.venv\Scripts\python -m testes.teste_ajustes_real       # PC real, Claude convertendo moeda e carregando vários arquivos
.venv\Scripts\python -m testes.teste_skills_real        # Claude usando skills: automática, manual, várias e maliciosa
.venv\Scripts\python -m testes.teste_velocidade --velocidade turbo --vezes 3   # PC real, Claude decidindo, com tempos
```

Os dois primeiros são simulados. Os demais movem o mouse e o teclado.

## Espaço

`.venv` ocupa cerca de 390 MB, dos quais 295 MB são o Claude Code oficial. Os pacotes são `claude-agent-sdk`, `pillow`, `comtypes` (3 MB), `pywebview` (4 MB), `pypdf` e `openpyxl` (6 MB juntos). O `perfil_navegador\` tem cerca de 235 MB, criados pelo Chrome. A interface usa o WebView2 que já vem no Windows e cerca de 30 MB de cache.

Memória e CPU medidas neste PC, somando todos os processos: cerca de 190 MB e 0,3% parada, 97 MB e 0,2% minimizada, 206 MB e 4% durante uma tarefa. O **modo econômico** (Configurações > Geral) desliga animações e fecha o processo do Claude, cerca de 50 MB, após 5 minutos sem uso.

 Para remover tudo, apague a pasta e, se usou a Meta, o token na aba Meta Ads antes.

## Limitações

1. Só o monitor principal, e nada em janelas de administrador.
2. Uma tarefa por vez.
3. **Capturas mostram a tela inteira**, inclusive janelas não autorizadas que estejam visíveis, e vão para o Claude. Feche o que for privado.
4. A conversa reaberta retoma as mensagens mais recentes (cerca de 24 mil caracteres), não os passos. Os anexos dela ele lê de novo quando precisa.
5. O reconhecimento de botões sensíveis é pelo texto; um botão só com ícone, ou uma chave sem texto ao lado, pode passar. Nas janelas que só mostram imagem, depende também de o Windows ler o texto corretamente. Acompanhe tarefas delicadas.
6. Páginas com "checkout", "pagamento" ou "internet banking" no título ficam bloqueadas (`titulos_bloqueados`, no `config.json`).
7. Cada tarefa consome o limite da sua assinatura. Com "uso extra" ativado na conta, o excedente pode ser cobrado.
8. O login com assinatura é para uso pessoal. Para oferecer o agente a outras pessoas, os termos da Anthropic exigem chave de API.
9. Não são lidos: `.doc` e `.xls` antigos (salve como `.docx` ou `.xlsx`), PowerPoint, arquivos com senha, gráficos do Excel, áudio e vídeo. Estes o agente só envia ou move. Fórmulas que o Excel nunca calculou aparecem sem o resultado.
10. A escolha automática de skills é do Claude e depende da descrição. Para garantir o uso, escolha a skill na conversa. Cada skill ligada acrescenta a descrição dela ao que é enviado, então desligue as que não usa.
11. A cotação é a oficial do último dia útil, não a do segundo. O câmbio cobrado pelo cartão ou pela plataforma inclui taxas e pode ser diferente.

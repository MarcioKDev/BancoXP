# BancoXP

No BancoXP, o operador pode registrar créditos e débitos, ver o saldo de cada conta e consultar quanto um cliente tinha em determinada data e hora. Você pode rodar o painel no seu computador e testar essas operações com dados fictícios. O SQLite guarda os dados em um arquivo na pasta do projeto, então basta instalar o Python e as dependências. [Justificativa da arquitetura](arquitetura.md)

## Executar no Windows

1. Instale o Python 3.14 para Windows. [Instalador do Python](https://www.python.org/downloads/release/python-31410/)
2. No GitHub, selecione **Code → Download ZIP** e extraia o conteúdo para uma pasta local. [Baixar o ZIP da branch principal](https://github.com/MarcioKDev/BancoXP/archive/refs/heads/main.zip)
3. Abra o PowerShell na pasta extraída que contém `manage.py` e execute os comandos na ordem abaixo.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py dados_demo
.\.venv\Scripts\python.exe manage.py runserver
```

| Comando | Para que serve |
| --- | --- |
| `py -3.14 -m venv .venv` | Cria a pasta `.venv`, que guarda o ambiente Python do projeto e as dependências instaladas nele. |
| `pip install -r requirements.txt` | Instala as dependências nas versões indicadas pelo projeto. |
| `manage.py migrate` | Cria o arquivo `db.sqlite3` no primeiro uso e prepara as tabelas de acordo com as migrações do projeto. |
| `manage.py dados_demo` | Cria o usuário `operador` e carrega os clientes, as contas e os lançamentos do roteiro. Pode rodar de novo sem duplicar os exemplos nem perder o que você registrou. |
| `manage.py runserver` | Inicia o servidor local para você abrir o painel pelo navegador. |

Na primeira vez que rodar `dados_demo`, escolha e confirme uma senha para o usuário `operador`. O PowerShell mantém a senha oculta enquanto você digita. Depois de rodar `runserver`, deixe a janela aberta e entre pelo navegador. [Abrir o painel local](http://127.0.0.1:8000/)

Durante a inicialização, o Django exibe o aviso de uso do servidor de desenvolvimento. Esse é o servidor usado no roteiro de avaliação local. [Documentação do Django](https://docs.djangoproject.com/en/5.2/ref/django-admin/#runserver)

Se a porta `8000` estiver ocupada, rode `.\.venv\Scripts\python.exe manage.py runserver 8001` e abra o [painel na porta 8001](http://127.0.0.1:8001/).

## Roteiro de avaliação

O roteiro começa com os saldos que `dados_demo` coloca em um banco novo. Se já tiver registrado algum lançamento e quiser começar de novo, extraia o ZIP em outra pasta e siga os passos de instalação nela.

1. **Comece pela Marina.** Entre como `operador` com a senha que você definiu. Use **Buscar**, que aceita nome ou código, para abrir **Marina Costa**. Ela tem **R$ 120,00** no total, sendo **R$ 70,00** na conta corrente e **R$ 50,00** na poupança. Clique em **Limpar busca** e depois em **Trocar cliente** para conferir os **R$ 225,00** de **Rafael Alves**. Volte à ficha de Marina para seguir.
2. **Veja quanto a Marina tinha às 09:30.** Abra **Saldo histórico**, informe **14/11/2026 às 09:30**, no horário de Brasília, e clique em **Consultar saldo**. O painel mostra **R$ 150,00**. Consulte o mesmo dia às **10:00** e o saldo será de **R$ 120,00**, pois o débito registrado às 10:00 já entra na conta. Clique em **Fechar** para voltar à ficha.
3. **Tente debitar mais do que há na conta.** Em **Novo lançamento**, escolha a conta corrente, marque **Débito**, digite `80,00` e clique em **Revisar lançamento**. O aviso de saldo insuficiente aparece porque a conta só tem **R$ 70,00**. Essa tentativa deixa o saldo e o extrato como estavam.
4. **Revise o valor antes de confirmar.** Digite `10,00` e revise. Clique em **Editar**, troque o valor por `20,00` e revise de novo. A tela mostra qual conta será debitada e quanto vai sobrar. Se quiser desistir antes de gravar, clique em **Fechar**. Para seguir com o exemplo, clique em **Confirmar débito**. A conta corrente passa a ter **R$ 50,00**, o total cai para **R$ 100,00** e o débito aparece destacado no extrato.
5. **Registre um crédito e encontre o lançamento.** Em **Novo lançamento**, escolha a poupança, marque **Crédito** e digite `10,00`. Clique em **Revisar lançamento** e depois em **Confirmar crédito**. A poupança passa a ter **R$ 60,00** e o total sobe para **R$ 110,00**. No **Extrato**, escolha a poupança e o tipo **Créditos** e clique em **Filtrar**. A lista agora mostra os créditos da poupança, e o saldo de **R$ 110,00** continua visível no painel.
6. **Reabra o painel e confira o saldo.** Clique em **Sair** para encerrar a sessão. Pare o servidor com `Ctrl+C` no PowerShell e rode `.\.venv\Scripts\python.exe manage.py runserver` de novo. Entre pelo navegador. Os lançamentos e o saldo final de **R$ 110,00** de Marina continuam no banco.

## Verificar o projeto

Abra outro PowerShell na pasta do projeto e rode os comandos abaixo. A opção `-W error` faz o Python tratar avisos como erros.

```powershell
.\.venv\Scripts\python.exe -W error -m compileall -q -f manage.py bancoxp operacoes
.\.venv\Scripts\python.exe -W error manage.py check
.\.venv\Scripts\python.exe -W error manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe -W error manage.py test --noinput
```

| Verificação | O que confirma |
| --- | --- |
| `compileall` | Recompila o código Python para identificar erros de sintaxe e avisos de compilação. |
| `manage.py check` | Executa as verificações do Django sobre a configuração e os modelos. |
| `manage.py makemigrations --check --dry-run` | Confere se os modelos correspondem às migrações existentes e avisa se houver migração pendente. |
| `manage.py test --noinput` | Executa os testes em um SQLite temporário, separado do banco de avaliação. A suíte confere regras de saldo, reenvio, concorrência e comportamento em caso de falha. |

Para rodar só o teste de carga, use o comando abaixo. O teste envia 120 débitos em oito threads e mostra quanto tempo levou e quantas tentativas encontraram o banco ocupado.

```powershell
.\.venv\Scripts\python.exe -W error manage.py test --tag=carga --noinput
```

As escolhas de tecnologia, o fluxo de movimentação e o comportamento em caso de concorrência ou falha estão em [arquitetura.md](arquitetura.md).

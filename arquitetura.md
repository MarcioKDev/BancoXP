# Arquitetura do painel de operações bancárias

## Escopo

O BancoXP simula o painel de um operador de banco. Na ficha de um cliente, dá para ver os saldos das contas, consultar quanto ele tinha em determinado horário e registrar uma movimentação. Um cliente pode ter dinheiro em mais de uma conta, por isso o débito é conferido na conta escolhida. O projeto roda localmente com dados fictícios. [Guia de execução e avaliação](README.md)

## Estrutura da aplicação

O projeto usa Python, como pede o enunciado. Com o Django, já temos login, formulários, acesso ao banco e migrações. Assim, o código do trabalho pode se concentrar nas regras de saldo e de movimentação. As telas e essas regras ficam na mesma aplicação. Para rodar o painel, basta iniciar o Django, e cada lançamento pode ser gravado em uma única transação. [Autenticação no Django](https://docs.djangoproject.com/en/5.2/topics/auth/)

```mermaid
flowchart LR
    A[Navegador do operador] --> B[Views e formulários Django]
    B --> C[Serviço de movimentações]
    B --> D[Modelos e consultas Django]
    C --> D
    D --> E[(SQLite local)]
```

Quando o operador pede para registrar um débito, a view recebe o pedido e o formulário confere se a conta pertence ao cliente e se o valor foi preenchido corretamente. O serviço de movimentações usa os modelos do Django para conferir o saldo e gravar no banco. As regras de gravação ficam no serviço para que possam ser testadas direto no Python, sem abrir o painel. [Views](operacoes/views.py) · [Formulários](operacoes/forms.py) · [Serviço](operacoes/services.py) · [Modelos](operacoes/models.py)

## Banco de dados da entrega local

Para a avaliação local, o SQLite deixa a instalação mais simples. O Python acessa o arquivo `db.sqlite3` pelo módulo `sqlite3`, então dá para rodar o projeto sem instalar um servidor de banco. As migrações criam as tabelas. Depois, `dados_demo` coloca no banco os clientes, as contas e os lançamentos fictícios usados no roteiro do README. [SQLite no Python](https://docs.python.org/3/library/sqlite3.html)

Um arquivo JSON exigiria escrever o controle de gravações simultâneas e o tratamento de falhas durante uma atualização. O SQLite já oferece transações, chaves estrangeiras, restrições e índices. Ele aceita uma transação de escrita por vez, mesmo se os operadores estiverem movimentando contas diferentes. Para uma operação bancária com vários processos escrevendo ao mesmo tempo, a proposta é usar o PostgreSQL. [Usos do SQLite](https://www.sqlite.org/whentouse.html) · [Transações do SQLite](https://www.sqlite.org/lang_transaction.html)

## Dados e cálculo de saldo

| Entidade | Dados principais |
| --- | --- |
| Cliente | Identificador e nome de exibição |
| Conta | Número, tipo, cliente vinculado e saldo atual em centavos |
| Movimentação | Conta, tipo, valor em centavos, data e hora, operador e chave única da solicitação |

Uma conta começa com saldo zero. O sistema guarda R$ 25,90 como `2590` centavos, evitando imprecisões de ponto flutuante. O valor do lançamento é positivo e o tipo indica se ele soma ou subtrai. O próprio banco impede saldo negativo, lançamentos de valor zero ou negativo e chaves de solicitação duplicadas. O servidor registra o horário, o banco armazena em UTC e a interface apresenta a hora de Brasília. [Modelos e restrições](operacoes/models.py)

Na ficha do cliente, o saldo atual é a soma dos saldos de suas contas. Guardar o saldo de cada conta permite conferi-lo sem percorrer o extrato inteiro toda vez que alguém abre a ficha ou registra um débito. Por isso, a movimentação e o novo saldo precisam ser gravados juntos.

Para saber quanto o cliente tinha em determinado horário, o banco soma os créditos e desconta os débitos de todas as suas contas até aquele instante, incluindo o que foi registrado exatamente no horário escolhido. O índice por conta e horário ajuda nas consultas do extrato, que mostra dez linhas por página. A consulta histórica ainda precisa somar os lançamentos do período. [Consulta de saldos e extrato](operacoes/views.py)

Imagine que um crédito seja gravado enquanto o painel está carregando. Se o saldo já foi lido, o crédito aparece na próxima consulta, junto com o saldo atualizado. Para isso, a consulta que lê os saldos também pega o maior ID de movimentação gravado até ali. O extrato e o histórico usam esse ID como limite na mesma página. Isso funciona no SQLite porque há uma escrita por vez e o painel só acrescenta lançamentos. [Consulta do painel](operacoes/views.py) · [IDs automáticos no SQLite](https://www.sqlite.org/autoinc.html)

## Ações do painel

O Django monta as páginas em HTML. O CSS e o JavaScript ficam na pasta do projeto. O JavaScript abre os painéis laterais e mostra o saldo da conta escolhida. Quando o operador confirma uma operação, o servidor é quem confere os dados e grava o lançamento.

| Ação | O que acontece e por quê |
| --- | --- |
| Entrar e sair | O Django inicia uma sessão após validar as credenciais e a encerra ao sair. Isso restringe o acesso ao painel e permite vincular os lançamentos ao operador. |
| Buscar ou trocar cliente | A busca encontra o cliente pelo nome ou código, e a troca atualiza os saldos e o extrato para as contas daquela pessoa. O cliente selecionado fica identificado inclusive no painel de lançamento para dar contexto à operação. |
| Filtrar o extrato e mudar de página | Os filtros por conta e tipo ajudam a encontrar lançamentos sem percorrer todo o histórico na tela. Eles se aplicam ao extrato e deixam a consulta consolidada considerar todas as contas. A paginação aparece quando há mais de dez resultados. |
| Consultar saldo histórico | O painel mostra o total junto da data e hora de Brasília usadas no cálculo. Exibir o resultado nesse painel permite distinguir o valor daquela data e o saldo atual mostrado na ficha. |
| Preencher e revisar um lançamento | O operador seleciona conta, crédito ou débito e valor. A revisão mostra o saldo previsto. Erros como valor inválido ou débito acima do saldo aparecem no formulário para correção antes da gravação. |
| Editar ou fechar a revisão | **Editar** volta ao formulário com os valores preenchidos. **Fechar**, antes da confirmação, volta à ficha do cliente. A etapa de revisão apenas calcula o efeito previsto no saldo. |
| Confirmar um lançamento | O serviço lê o saldo novamente porque outra operação pode ter sido registrada após a revisão. Após gravar, a página mostra o saldo atualizado e destaca o lançamento no extrato. |
| Tentar novamente | Quando a escrita fica ocupada, a tela permite repetir a confirmação com a mesma chave. Assim, o serviço consegue reconhecer uma solicitação que já tenha sido gravada. |

## Concorrência e falhas

Se chegam dois débitos de R$ 80 para uma conta com R$ 100, o primeiro deixa R$ 20. O segundo precisa ler esses R$ 20 antes de tentar debitar. Para que isso aconteça, a transação começa no modo `IMMEDIATE`. O SQLite reserva a escrita antes de o serviço ler o saldo, e a segunda operação espera a primeira terminar. A espera pelo bloqueio está configurada em dois segundos. [SQLite no Django](https://docs.djangoproject.com/en/5.2/ref/databases/#sqlite-notes)

1. O serviço procura a chave da solicitação. Se a mesma operação do mesmo operador já foi gravada, devolve o lançamento existente. Se os dados ou o operador forem diferentes, rejeita o reenvio.
2. Para um débito novo, verifica se o valor cabe no saldo da conta escolhida.
3. Registra a movimentação e atualiza o saldo na mesma transação. Se uma etapa falhar, o banco desfaz ambas.

| Situação | Comportamento |
| --- | --- |
| Outra gravação mantém o banco ocupado | Se a espera expirar, a confirmação apresenta uma mensagem temporária e preserva a solicitação para tentar novamente com a mesma chave. O teste de bloqueio também verifica uma leitura enquanto outra conexão mantém a reserva de escrita. |
| A gravação foi concluída e a resposta se perdeu | Reenviar aquela mesma solicitação recupera o lançamento original e mantém o saldo. |
| O banco fica inacessível | Uma falha de acesso ao SQLite durante a consulta ou ao salvar a sessão retorna uma página de indisponibilidade (HTTP 503). O arquivo SQLite é um ponto único de falha. |
| O processo do Django é reiniciado | O saldo e os lançamentos confirmados continuam no arquivo, desde que ele esteja íntegro e seja reaberto na próxima execução. |

## Evolução para uma implantação bancária

Para produção, a proposta é usar **PostgreSQL em um servidor de banco separado**. Ele permite que diferentes instâncias da aplicação compartilhem os dados e que transações em contas diferentes avancem em paralelo. Essa configuração exige um custo adicional de administração, conexão segura, monitoramento e recuperação do banco. [PostgreSQL no Django](https://docs.djangoproject.com/en/5.2/ref/databases/#postgresql-notes) · [Bloqueios no PostgreSQL](https://www.postgresql.org/docs/current/explicit-locking.html#LOCKING-ROWS)

1. Configurar a conexão no Django com credenciais do ambiente e aplicar as migrações no PostgreSQL. Os modelos preservam o formato dos dados e as restrições de saldo e de chave única. Se houver histórico a transferir, comparar os saldos e os lançamentos após a transferência.
2. No serviço, substituir a reserva de escrita do SQLite por um bloqueio na linha da conta com `select_for_update()` antes de validar o saldo. Manter a gravação do lançamento e do saldo na mesma transação. O tratamento de espera e de conflitos de chave precisa ser adaptado ao PostgreSQL e verificado com os testes de concorrência, reversão e reenvio. [Bloqueio de linhas no Django](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update)
3. Ler saldos, extrato e histórico em uma transação que mantenha a mesma visão dos dados entre consultas. No PostgreSQL, transações podem receber identificadores em uma ordem e gravar em outra. Uma transação de leitura com isolamento `REPEATABLE READ` permite manter a visão consistente. [Isolamento de transações no PostgreSQL](https://www.postgresql.org/docs/current/transaction-iso.html)
4. Dimensionar a infraestrutura com testes de carga representativos da operação. Configurar redundância, backups e testes de restauração para retomar a operação em caso de falha de máquina ou disco. O resultado do teste local serve para conferir o comportamento da solução acadêmica.

## Proteção dos dados

Só um usuário do grupo **Operadores** ou um superusuário consegue acessar o painel, e cada lançamento registra quem fez a operação. O Django guarda um hash da senha. A proteção CSRF exige um token nos formulários de escrita para impedir que outro site use a sessão do operador para fazer um lançamento.

Como as páginas mostram saldos e extratos, o painel envia `Cache-Control: no-store` para que navegadores e caches intermediários descartem a resposta. Se houver falha no banco, a aplicação registra o código do erro para facilitar a investigação. [Controle de cache no Django](https://docs.djangoproject.com/en/5.2/topics/cache/#controlling-cache-using-other-headers)

Na entrega, o servidor de demonstração é local e o repositório contém a lógica que cria os dados fictícios. O Git ignora `db.sqlite3` e `.env`. Em uma implantação bancária, a proteção também precisaria incluir HTTPS, controle de acesso mais restrito aos clientes, gestão de segredos e proteção do banco e dos backups. [Configurações do projeto](bancoxp/settings.py) · [Arquivos ignorados](.gitignore)

## Como verificar a entrega

| Cenário | O que conferir |
| --- | --- |
| Saldo histórico com duas contas | Para Marina Costa, o saldo inicial da demonstração é R$ 120 e o saldo em 14/11/2026 às 09:30 é R$ 150. O teste também verifica que os filtros do extrato não alteram o saldo consolidado. |
| Dois débitos simultâneos de R$ 80 com R$ 100 na conta | Um débito aceito, o outro rejeitado por saldo insuficiente e saldo final de R$ 20. |
| Reenvio de uma confirmação | Um único lançamento e uma única alteração no saldo. |
| Falha entre registrar e atualizar o saldo | A transação é desfeita. O extrato e o saldo ficam como estavam antes da tentativa. |
| Bloqueio temporário da escrita | Uma leitura termina com os dados já gravados, a confirmação que excede a espera recebe um erro temporário e o reenvio após liberação conclui o lançamento uma vez. |
| Lançamento concluído enquanto o painel carrega | Saldo, extrato e histórico da página consideram o mesmo conjunto de movimentações. Uma nova consulta mostra o lançamento. |
| Data fora do intervalo aceito pelo banco | O painel indica o erro de preenchimento ao lado do campo de data e hora. |
| Falha ao salvar a sessão | O acesso retorna HTTP 503 e a resposta não fornece um novo cookie de sessão. |
| Confirmação sem token CSRF | O Django rejeita a requisição com HTTP 403 antes de registrar a operação. |

Na revisão no Windows, os 18 testes passaram com avisos do Python tratados como erros. No teste do serviço, oito threads fizeram 120 débitos de R$ 1,00 em quatro contas de um banco SQLite temporário em disco. As 120 operações foram confirmadas, com zero erros de ocupação. O tempo total foi de 850,1 ms, e 95% das operações levaram até 98,7 ms nessa execução. [Testes do serviço](operacoes/tests/test_movimentacoes.py) · [Testes do painel](operacoes/tests/test_painel.py) · [Testes de validação](operacoes/tests/test_validacao.py)

Em uma instalação separada, o teste via HTTP deixou uma conexão ocupando a escrita no SQLite. O painel continuou aceitando consultas. A tentativa de confirmação voltou com HTTP 503 e conservou os dados do formulário. Quando a conexão liberou o banco, foi possível reenviar e gravar uma única vez. Em outra rodada, oito sessões abriram o formulário, revisaram e confirmaram 80 créditos em 3,06 s, com os saldos conferindo com o extrato. Esses tempos são da execução local e podem variar de um computador para outro.

O código Python, as migrações e a documentação estão no repositório público. O README traz o roteiro de avaliação, com instruções para instalar, usar cada função do painel e repetir a compilação, a verificação do Django e os testes. [Repositório](https://github.com/MarcioKDev/BancoXP) · [README](README.md)

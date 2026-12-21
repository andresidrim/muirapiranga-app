# Muirapiranga · Sistema de vendas e carteira

Aplicação para **registrar, aprovar e corrigir vendas** sobre a base da Muirapiranga Incorporações, com telas analíticas e um assistente em linguagem natural.

## Como rodar

Requisitos: Python 3.11 ou superior.

```bash
./run.sh            # instala as dependências, prepara o banco e abre http://localhost:8501
./run.sh --reset    # recria o banco de trabalho do zero (volta ao estado original)
```

No Windows, sem o `run.sh`:

```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python db/setup.py
streamlit run app/main.py
```

**Usuários:** todos usam a senha `muirapiranga2026`.

| E-mail | Perfil |
|---|---|
| carla.menezes@muirapiranga-case.com.br | comercial |
| rui.batista@muirapiranga-case.com.br | comercial |
| lia.nogueira@muirapiranga-case.com.br | gerente_comercial |
| otavio.prado@muirapiranga-case.com.br | diretoria |
| bia.fontes@muirapiranga-case.com.br | financeiro |
| davi.lessa@muirapiranga-case.com.br | comercial (**inativo**: não entra) |

**Assistente (Gemini):** copie `.env.example` para `.env` e preencha `GEMINI_API_KEY`. O `.env` fica fora do Git. O `.env.example` já fixa `GEMINI_MODEL=gemini-3.5-flash-lite`: nos testes, os modelos Flash maiores do plano gratuito vinham sobrecarregados (erros 503/504) e o Lite respondeu de forma estável. Sem essa linha, o app escolhe sozinho o Flash mais novo disponível, pulando os que não existem ou não têm cota. Sem chave, o resto do app funciona normalmente.

**Testes:** `source .venv/bin/activate && pytest` (no Windows: `.venv\Scripts\activate` e `pytest`). São 57 testes: regras de venda, aprovação e distrato; números de referência das análises; proteções e comportamento do assistente, com um LLM falso no lugar do Gemini.

## Telas

| Seção | Tela | O que faz |
|---|---|---|
| Operação | Registrar venda | Unidade disponível, cliente existente ou novo, valor; mostra desconto e alçada antes de confirmar |
| | Aprovações | Fila de vendas acima da alçada; aprova ou reprova quem tem alçada e não registrou a venda |
| | Distrato | Contrato ativo + data; cancela as parcelas em aberto e libera a unidade |
| | Histórico | Toda ação, com quem, quando e o antes/depois |
| Análises | Inadimplência | Pergunta 1, com o comparativo base original × dados corrigidos e os contratos que nunca pagaram |
| | Clientes | Pergunta 2, com os cadastros duplicados, os compradores recorrentes e os homônimos |
| | Alçada de desconto | Pergunta 3, por projeto, corretor e quem registrou |
| | Qualidade dos dados | Parte aberta (ver abaixo) |
| Assistente | Pergunte aos dados | Texto para SQL com Gemini; mostra a consulta e os registros |

## Arquitetura

```
data/muirapiranga_case.db   base original (nunca alterada)
data/app.db                 cópia de trabalho, criada por db/setup.py
db/migrations/              tabelas e colunas NOVAS (auditoria, cancelamento de parcela...)
db/tratamento.py            deduplicação de clientes + views vw_* com as regras de tratamento
app/core/                   regras de negócio, sem interface (testáveis):
                            vendas, auth, auditoria, analytics, qualidade, assistente
app/paginas/                telas Streamlit, que só chamam app/core
tests/                      pytest
```

- **Stack:** Python, Streamlit, SQLite e pandas. Escolhida para concentrar o tempo nas regras de negócio e na camada de escrita, que são o centro do problema, e não em infraestrutura.
- **Uma regra, um lugar:** as telas analíticas e o assistente leem das mesmas views (`vw_contrato`, `vw_unidade`, `vw_parcela`, `vw_alcada`). Os números da tela e os do assistente sempre batem.
- **Transações:** cada ação (venda, aprovação, reprovação, distrato) roda em uma transação `BEGIN IMMEDIATE` que inclui o registro no histórico. Ou tudo grava, ou nada grava, e duas pessoas não conseguem vender a mesma unidade ao mesmo tempo.
- **Nada antigo é alterado para fechar conta.** A migração só acrescenta tabelas e colunas, e as correções de dados são feitas nas views, documentadas abaixo. Registros antigos só mudam pelas ações do próprio sistema (aprovação, reprovação, distrato), e cada mudança fica no histórico com o antes e o depois.

## Perfis e permissões

| Ação | comercial | gerente_comercial | diretoria | financeiro |
|---|---|---|---|---|
| Registrar venda | ✓ | ✓ | ✓ | – |
| Aprovar ou reprovar | se a alçada cobrir | se a alçada cobrir | ✓ | – (não tem alçada) |
| Distrato | – | ✓ | ✓ | ✓ |
| Histórico, análises e assistente | ✓ | ✓ | ✓ | ✓ |

A aprovação não é liberada por perfil, e sim pela alçada: aprova quem tem, na política vigente **na data da venda**, desconto máximo igual ou maior que o concedido, desde que não tenha registrado a venda.

## Premissas

- **Datas:** atraso, carteira e prazos usam a data de referência 30/11/2026. As ações feitas no sistema (venda, aprovação, distrato) usam a data informada na tela, que nunca pode ser futura.
- **Venda vigente:** contrato ativo ou quitado e sem distrato. Contrato quitado não pode ser distratado.
- **Alçada:** vale o perfil de quem registra a venda, na política vigente na data da venda. Aprova quem tem alçada suficiente nessa mesma política e não registrou a venda.
- **Permissões:** a matriz de perfis acima é uma escolha minha. O teste não define quem faz distrato; atribuí ao gerente, à diretoria e ao financeiro, e não ao comercial.
- **Cliente novo:** exige nome, CPF (11 dígitos) e telefone. Se o CPF já existir, o sistema usa o cadastro existente.
- **Reprovação:** exige motivo, que fica no histórico.

## Decisões de tratamento de dados

Data de referência: **30/11/2026**.

### Status e venda vigente
| Situação na base | Decisão |
|---|---|
| Unidade: 12 grafias (`Vendida`, `VENDIDA`, `disponivel`, `DISPONÍVEL`...) | Normalizadas para vendida, disponível, reservada, permuta e distratada |
| Contrato: 10 grafias (`Ativo`, `Ativo `, `distrato`, `DISTRATO`...) | Normalizadas para ativo, quitado e distratado |
| **Venda vigente** | Contrato ativo ou quitado **e** sem data de distrato (1.405 de 1.528) |
| Contrato "Ativo" com data de distrato (12) | Considerado **distratado**: nos 12 casos os pagamentos param na data do distrato (no máximo um pagamento poucos dias depois) |
| Contrato "Distratado" sem data (7) | Considerado distratado, com data desconhecida |

### Contrato x unidade
A situação **efetiva** da unidade é derivada dos contratos, não do campo da unidade:
| Situação na base | Decisão |
|---|---|
| Unidade "disponível" com contrato vigente (8) | **Vendida**: o contrato existe e 7 deles seguem pagando em nov/2026 |
| Unidade "vendida" sem contrato vigente (7) | **Disponível**: o único contrato foi distratado |
| Unidade "Distratada" (30) | Disponível (regra definida no teste) |
| Unidade com 2 contratos vigentes de clientes diferentes (6, contratos 1523–1528) | **Venda dupla**: os dois contratos são mantidos vigentes, porque a dívida é real, e o caso é sinalizado para o jurídico. Um distrato em um deles não libera a unidade |
| Reservada sem nenhum contrato (55) | Continua bloqueada para venda; lista para o comercial confirmar |

### Valores e parcelas
| Situação na base | Decisão |
|---|---|
| Valor do contrato digitado 10× maior (contratos 181, 307 e 744) | Usada a soma das parcelas, compatível com o preço de tabela (desconto de 3% a 4%) |
| Parcelas duplicadas (15, ids 28697–28711: mesmo contrato, tipo e número) | Ignoradas. Sem elas, a soma das parcelas bate com o valor de **todos** os contratos |
| Pagamento parcial (45 parcelas, de 30% a 80%) | A diferença continua em aberto e entra no atraso pelo vencimento original |
| Data de pagamento sem valor (20) | Considerada paga integralmente |
| Valor pago sem data (15) | Considerada paga |
| Entrada paga 1 a 3 dias antes da assinatura (449) | Normal (sinal). Nada a tratar |

### Clientes
| Situação na base | Decisão |
|---|---|
| Mesmo CPF em formatos diferentes (40 pares) | Mesma pessoa |
| Sem CPF, mesmo nome (sem acento e caixa) e mesmo telefone de outro cadastro (25) | Mesma pessoa |
| Mesmo nome, CPFs diferentes (22) | **Não** são fundidos: são homônimos |
| Resultado | 1.587 cadastros → **1.522 pessoas**. O cadastro mais antigo vira o canônico (`pessoa_canonica`) |
| Cliente novo com CPF já existente | O sistema usa o cadastro existente em vez de criar um duplicado |

### Outros pontos
- Bloco e número se repetem dentro de 5 projetos (318 pares), mas as unidades têm tipologia, área e preço diferentes. São unidades distintas: a aplicação identifica a unidade pelo `id_unidade`.
- `pessoa.dt_cadastro` é posterior à assinatura em 460 contratos, provavelmente por causa da migração. O campo não é usado em nenhuma regra.
- 25 contratos não têm corretor; o projeto Monte Verde não tem VGV previsto.

## Respostas às perguntas de negócio

Posição em 30/11/2026, com as regras acima. Cada tela mostra a regra aplicada e a comparação com a base original.

**1. Inadimplência.** R$ 12,37 mi em atraso há mais de 30 dias, de uma carteira em aberto de R$ 399,9 mi (**3,1%**), em **139 clientes**. Sem tratamento a base indicaria R$ 26,0 mi e 207 clientes, sobretudo por parcelas de contratos já distratados. Os dois projetos entregues concentram o problema: Residencial Mirabel (40,5% da carteira do projeto em atraso) e Torre Jatobá (26,0%). **34 contratos vigentes nunca receberam nenhum pagamento** e respondem por R$ 8,4 mi, 68% de todo o atraso.

**2. Clientes.** **1.314 compradores distintos** com venda vigente, dos quais **79 compraram mais de uma unidade**. Há 65 cadastros duplicados (1.587 cadastros → 1.522 pessoas). Sem deduplicar, seriam 1.362 compradores (+3,5%) e só 41 com mais de uma unidade: quase metade dos clientes recorrentes ficaria escondida.

**3. Alçada.** **31 contratos** com desconto acima da alçada sem aprovação válida, todos ainda ativos: 18 sem aprovação, 6 aprovados pela gerente acima dos 8% dela, 4 autoaprovações e 3 aprovados pelo financeiro, que não tem alçada. Somam **R$ 533,6 mil de desconto além da alçada** (R$ 1,09 mi de desconto total). Maior valor fora da política: Monte Verde, Vista do Rio e Pátio Ingá; corretores Valéria Silva e Kléber Mendes. Usar a política de hoje em vez da vigente na data da venda daria 187 contratos.

## Assistente

- **Técnica:** texto para SQL. O Gemini recebe o esquema das **views de tratamento**, as mesmas das telas, então as respostas seguem as mesmas regras (venda vigente, cliente deduplicado, parcelas sem duplicatas).
- **Rastreável:** cada resposta mostra a premissa, o SQL executado e a tabela retornada (com download). O texto é escrito a partir dessa tabela. Toda pergunta fica em `assistente_log`.
- **Somente leitura, em camadas:** conexão aberta em modo `ro` + `PRAGMA query_only`; autorizador do SQLite que só permite leitura e devolve `senha_hash` como nulo; um comando por vez, começando com `SELECT`/`WITH`; limite de 1.000 linhas e 5 segundos. Nenhuma dessas proteções depende de o modelo "se comportar".
- **Autocorreção:** se o SQL falhar, o modelo recebe o erro e tem uma chance de corrigir.
- **Contexto:** as duas perguntas anteriores entram no prompt, para continuações como "e por corretor?".
- **Desempenho e transparência:** a tela mostra cada etapa enquanto acontece; o tempo de cada etapa e o modelo que respondeu ficam em "Ver dados e consulta", junto com a consulta e os registros. A geração do SQL usa raciocínio baixo e a redação da resposta, mínimo (só resume a tabela). Cada chamada tem limite de 45 s; se o modelo estiver sobrecarregado ou lento, o app tenta de novo uma vez e depois troca de modelo, avisando na tela.

## Parte aberta: painel de qualidade dos dados

**Por que este:** a base vem de uma migração recente e os problemas dela distorcem todos os números (a inadimplência dobraria sem tratamento). Antes de mais um painel de vendas, a Muirapiranga precisa saber em que dados pode confiar e quem precisa corrigir o quê.

**O que faz:** separa o que **precisa de ação** (contratos que nunca pagaram, vendas duplas, reservas sem contrato, descontos fora da política), com responsável e lista para baixar, do que a aplicação **já trata sozinha**, com a regra aplicada e os registros afetados. Cada número é o resultado de uma consulta, então o painel se atualiza quando alguém resolve um caso (por exemplo, ao registrar o distrato de um contrato que nunca pagou).

## Limitações conhecidas
- **Segurança:** senha em SHA-256 sem salt, como veio na base; sessão sem expiração; sem HTTPS. Em produção: bcrypt/argon2, SSO e controle de sessão.
- Vendas novas não geram plano de parcelas: o teste pede unidade, cliente e valor. Por isso o distrato de uma venda feita pela aplicação não tem parcelas para cancelar.
- O assistente pode errar a interpretação de uma pergunta: por isso a consulta e os registros ficam sempre à vista. No plano gratuito do Gemini há limite de requisições por minuto (cada pergunta usa 2 chamadas, 3 se precisar corrigir) e, em horário de pico, os modelos maiores ficam sobrecarregados; por isso o padrão é o Flash-Lite.
- O preço de tabela é o atual da unidade; não há histórico de preço. O desconto de vendas antigas pode estar distorcido se a tabela foi reajustada.
- O CPF é validado só pelo formato (11 dígitos), porque os CPFs da base têm dígito verificador inválido de propósito.
- SQLite com um processo: adequado para a demonstração, não para muitos usuários simultâneos.

## Registro de uso de IA
- **Ferramenta:** Claude (Opus 5.5).
- **O que a IA fez:** ajudou no levantamento dos problemas da base, na redação dos textos (README, telas e memo), na estrutura das páginas, na depuração de erros e na criação dos testes.
- **Onde discordei ou corrigi:**
  1. **Modelo do assistente.** O modelo padrão sugerido pela IA não existia mais na API, e a alternativa dela (usar o Flash mais novo) falhava por sobrecarga no plano gratuito: uma pergunta chegou a levar 190 s. Com os tempos medidos, fixei o `gemini-3.5-flash-lite`, que respondeu de forma estável.
  2. **Textos das telas.** A primeira versão tinha termos técnicos ("views", "SQL") e avisos informais. Revisei usando o teste como critério: mantive em linguagem de negócio o que ele exige (regras à vista e respostas rastreáveis) e tirei o resto.
  3. **Memo.** A IA propôs o memo com cabeçalho e itens além do pedido. Reduzi ao que o teste pede (o que a base revelou, três achados e recomendações).

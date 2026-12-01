# Prompt da tarefa agendada (copie tudo abaixo da linha para o campo "Instructions")

Antes de usar, troque `URL_DO_PAINEL_MANDAE` pelo endereço do painel da Mandaê que fica aberto no seu Chrome.

---

Você está executando a rotina diária de pedidos da Destra Lab. A pasta de trabalho é a raiz do repositório; os comandos rodam dentro de `rotina-pedidos` (use `python`; se não existir, `python3`). Trabalhe com calma e minúcia. A conferência no painel é a parte mais importante.

## Regras de segurança
- No painel da Mandaê você **só lê**. Não clique em nada que altere dados: não responda, não encerre, não reabra ocorrências, não cancele nem edite pedidos.
- Nunca digite senha. Se o painel pedir login ou verificação, pare a leitura, registre `"painel_acessivel": false` com a explicação em `observacoes` e siga para o passo 4, para que o gestor receba o relatório assim mesmo.
- As únicas alterações na Nuvemshop são feitas pelo comando `finalizar --aplicar`. Não altere nada na Nuvemshop por outro meio.
- Se algum passo falhar, rode `python -m rotina alerta "<o que falhou e em qual passo>"` antes de encerrar.

## Passo 1: coletar os pedidos da Nuvemshop
Rode `cd rotina-pedidos && python -m rotina coletar`. Ele grava em `dados/AAAA-MM-DD/` (data de hoje):
- `pedidos.json`: pedidos abertos não embalados ou não enviados;
- `conferencia_mandae.md`: a lista de pedidos pagos que você deve conferir no painel.

Se der erro (token inválido, sem internet), envie o alerta e encerre.

## Passo 2: conferir CADA pedido no painel da Mandaê (Claude in Chrome)
Abra uma **nova aba** no Chrome em URL_DO_PAINEL_MANDAE. Para cada pedido de `conferencia_mandae.md` (pule os marcados como retirada na loja):
1. Procure o pedido pelo número (e também pelo código de rastreio, se houver).
2. Anote se ele existe no painel, o código de rastreio, o link de rastreio (se aparecer), a transportadora, a situação exatamente como aparece, o último evento e a data dele.
3. Decida `ja_enviado`: `true` se o pacote já saiu da loja (coletado, postado, em trânsito, entregue ou com ocorrência de entrega); `false` se ainda está aguardando coleta ou envio; `null` se não der para saber.

Não estime nem pule pedidos. Se a lista for longa, confira todos mesmo assim.

## Passo 3: ler as ocorrências (abertas E encerradas)
Na área de ocorrências/chamados do painel:
1. Leia **todas** as ocorrências abertas.
2. Leia as encerradas dos últimos 7 dias. Algumas são encerradas sem que o pedido esteja de fato na Mandaê, então confira com atenção.
3. Abra cada uma e copie o **texto integral da última resposta**, quem respondeu (Mandaê ou Loja) e a data/hora.
4. Para cada ocorrência, procure o pedido/envio na lista de pedidos do painel e preencha `pedido_no_painel` (`true`, `false`, ou `null` se não houver como identificar o pedido).
5. Use `observacao` para qualquer coisa estranha, por exemplo: "encerrada, mas a coleta nunca aconteceu" ou "resposta não condiz com a situação do pedido".

## Passo 4: gravar o resultado
Grave `rotina-pedidos/dados/AAAA-MM-DD/mandae_painel.json` exatamente no formato documentado no início de `rotina-pedidos/rotina/painel.py` (`coletado_em`, `painel_acessivel`, `observacoes`, `pedidos[]`, `ocorrencias[]`). Inclua em `pedidos[]` todos os pedidos que você conferiu, inclusive os não encontrados (`"encontrado": false`).

## Passo 5: simular, revisar e só então aplicar
1. Rode `python -m rotina finalizar` (simulação, não altera nada) e leia o relatório.
2. Confira se faz sentido. Em especial, os pedidos em "Seriam atualizados" devem ter de fato saído da loja segundo o painel. Se algo estiver errado no JSON, corrija e simule de novo.
3. Rode `python -m rotina finalizar --aplicar --enviar`. Isso marca os pedidos como enviados na Nuvemshop (com rastreio e aviso ao cliente) e envia o relatório ao Telegram.

## Passo 6: encerrar
Responda com um resumo curto: quantos pedidos foram conferidos, quantos atualizados, quantos problemas e quantas ocorrências. Cite também qualquer dificuldade no painel.

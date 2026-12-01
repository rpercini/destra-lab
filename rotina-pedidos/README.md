# Rotina diária de pedidos: Nuvemshop + Mandaê + Telegram

Todo dia às 08:00, uma tarefa agendada do Claude no seu computador:

1. **Busca na Nuvemshop** todos os pedidos abertos **não embalados** ou **embalados e não enviados**.
2. **Confere cada pedido no painel da Mandaê** (pelo Claude in Chrome): se existe, código de rastreio e situação.
3. **Lê as ocorrências abertas e as encerradas** no painel, com o texto da última resposta, e verifica se o pedido de cada uma está de fato na Mandaê. Isso pega as que foram encerradas sem o pedido estar lá.
4. **Atualiza a Nuvemshop**: marca como *enviado*, com código e link de rastreio, todo pedido que a Mandaê mostra como já saído da loja (coletado, em trânsito, entregue ou com ocorrência de entrega).
5. **Envia o relatório ao gestor pelo Telegram.**

## Exemplo de relatório

```
📦 Relatório diário de pedidos
01/12/2026 08:12

Resumo
• Pedidos pagos sem envio na Nuvemshop: 6 (não embalados: 4 · embalados: 2)
• Marcados como enviados na Nuvemshop: 2
• Seguem pendentes de envio: 4
• Aguardando pagamento: 1
• Problemas: 6 (4 urgentes)
• Ocorrências: 2 abertas · 1 encerradas desde o último relatório

🚨 Precisa de atenção
🔴 #1001 Maria S.: pago há 6 dias úteis e não embalado (Mandaê: não consta na Mandaê)
🔴 #1004 Maria S.: ocorrência na entrega: "Destinatário ausente" (30/11 08:00)
🔴 #1007 saiu pela Mandaê (Coletado), mas não há código de rastreio para atualizar a Nuvemshop
🔴 Ocorrência T2 (#1001) foi encerrada, mas o pedido ainda não aparece na Mandaê. Reabrir/cobrar a Mandaê
🟡 Ocorrência T1 (#1004): a Mandaê respondeu e aguarda retorno da loja
🟡 Ocorrência T4: sem resposta da Mandaê há 4 dias

✅ Atualizados na Nuvemshop como enviados
• #1002 Maria S.: MDE1002 (em trânsito)
• #1004 Maria S.: MDE1004 (ocorrência na entrega)

🎫 Ocorrências em aberto
⚠️ T1 · #1004 · Destinatário ausente · aberta 30/11
   ↳ Mandaê, 30/11 20:00: "Favor confirmar o endereço e complemento."
...
☑️ Ocorrências encerradas desde o último relatório
⚠️ T2 · #1001 · Coleta não realizada · aberta 27/11 · encerrada 30/11
   ↳ Mandaê, 30/11 08:00: "Coleta reagendada."

⏳ Pendentes dentro do prazo
• #1003 Maria S.: não embalado, 0d úteis · Aguardando coleta
```

Marcas: 🆕 ocorrência nova · 💬 nova resposta desde ontem · ⚠️ ocorrência com alerta.

### Regras de alerta

| Situação | Gravidade |
|---|---|
| Pago e não enviado há ≥ 2 dias úteis (≥ 4 = urgente) | 🟡 / 🔴 |
| Ocorrência de entrega na Mandaê (ausente, endereço, devolução, extravio, avaria…) | 🔴 |
| Cancelado na Mandaê, mas aberto na Nuvemshop | 🔴 |
| Saiu pela Mandaê, mas sem código de rastreio | 🔴 |
| Saiu pela Mandaê, mas o pagamento não consta como pago | 🔴 (não atualiza) |
| Ocorrência **encerrada** com o pedido fora da Mandaê ou ainda não coletado | 🔴 |
| Em trânsito sem movimentação há ≥ 3 dias | 🟡 |
| Ocorrência aberta em que a Mandaê respondeu e aguarda a loja | 🟡 |
| Ocorrência aberta sem resposta da Mandaê há ≥ 2 dias | 🟡 |
| Falha ao atualizar a Nuvemshop | 🔴 |

Os prazos são ajustáveis no `.env`.

---

## Instalação (uma vez, no computador onde o Chrome fica aberto)

Requisitos: Python 3.9 ou superior (sem bibliotecas extras), Git e o app Claude (desktop) com Claude in Chrome.

```bash
git clone https://github.com/rpercini/destra-lab.git
```

```bash
cd destra-lab/rotina-pedidos
```

Copie `.env.example` para `.env` e preencha conforme as seções abaixo.

### 1. Nuvemshop: token de acesso

A API da Nuvemshop exige um aplicativo instalado na loja.

1. Acesse o portal de parceiros da Nuvemshop (partners.nuvemshop.com.br), crie um aplicativo e marque a permissão de **Pedidos (leitura e escrita)**.
2. Instale o aplicativo na sua loja pelo link de instalação do app. Você será redirecionado para a URL de redirecionamento configurada com `?code=XXXX` no endereço. Copie esse código; ele vale por poucos minutos.
3. Troque o código pelo token permanente:

```bash
python -m rotina nuvemshop-token --client-id SEU_CLIENT_ID --client-secret SEU_CLIENT_SECRET --code XXXX
```

4. Copie `NUVEMSHOP_STORE_ID` e `NUVEMSHOP_ACCESS_TOKEN` para o `.env`, e coloque seu e-mail em `NUVEMSHOP_USER_AGENT`.

### 2. Telegram: bot e chat do gestor

1. No Telegram, fale com **@BotFather**, envie `/newbot` e copie o token para `TELEGRAM_BOT_TOKEN`.
2. O gestor deve abrir o bot e enviar qualquer mensagem. Para um grupo, adicione o bot ao grupo e escreva algo lá.
3. Descubra o ID do chat e copie para `TELEGRAM_CHAT_ID`:

```bash
python -m rotina telegram-chats
```

### 3. Testar as conexões

```bash
python -m rotina testar --mensagem
```

Deve mostrar ✓ para Nuvemshop e Telegram, e o gestor deve receber uma mensagem de teste.

### 4. Mandaê (opcional: API)

Não é necessário: a situação dos pedidos e as ocorrências são lidas no painel pelo Claude in Chrome. Se você conseguir um token de API com a Mandaê, coloque em `MANDAE_API_TOKEN`. A rotina passa a consultar o rastreio também pela API, e o painel continua tendo prioridade.

### 5. Primeira execução acompanhada

Abra uma sessão normal do Claude Code no app, com esta pasta, o Chrome aberto e o painel da Mandaê logado. Cole o conteúdo de `PROMPT_ROTINA.md`, trocando `URL_DO_PAINEL_MANDAE` pelo endereço do painel. Acompanhe:

- Na primeira vez, **pare antes do `--aplicar`**: rode só `python -m rotina finalizar` (simulação) e confira se os pedidos que *seriam* marcados como enviados estão corretos.
- Só depois de validar, deixe rodar `finalizar --aplicar --enviar`.

### 6. Agendar para todo dia às 08:00

No app Claude (desktop), aba **Code**:

1. **Scheduled** (ou **Routines**, conforme a versão), depois **New task**, depois **Set up manually** e **Local**.
2. Nome: `Rotina de pedidos`. Em **Instructions**, cole o prompt de `PROMPT_ROTINA.md` com a URL do painel preenchida.
3. **Local folder**: a pasta `destra-lab` clonada. Em **Advanced settings**, ative **Only on this computer**.
4. Frequência: **Daily** às **08:00**. O horário segue o fuso do computador, que deve estar em Brasília.
5. **Permission mode**: comece com o padrão e clique em **Run now**. A cada pedido de permissão (rodar `python -m rotina …`, gravar o JSON, usar o Chrome), escolha **Always allow**. Assim as próximas execuções rodam sem parar para perguntar.

Para funcionar sozinho às 08:00, **o computador precisa estar ligado e acordado, com o app Claude e o Chrome abertos**, e o painel da Mandaê logado. Ative "Keep computer awake" nas configurações do app. Se o computador estiver desligado no horário, o app faz **uma** execução de recuperação quando for aberto.

---

## Comandos

| Comando | O que faz |
|---|---|
| `python -m rotina testar [--mensagem]` | confere tokens e conexões |
| `python -m rotina coletar` | busca pedidos pendentes e gera `dados/AAAA-MM-DD/conferencia_mandae.md` |
| `python -m rotina finalizar` | **simulação**: gera o relatório sem alterar nada |
| `python -m rotina finalizar --aplicar --enviar` | atualiza a Nuvemshop e envia ao Telegram |
| `python -m rotina alerta "texto"` | aviso avulso ao Telegram |
| `python -m unittest discover -s tests` | roda os testes |

Arquivos de cada dia ficam em `dados/AAAA-MM-DD/` (pedidos, conferência do painel, relatório, resultado). `dados/estado.json` guarda o que já foi reportado, para marcar novidades. A pasta `dados/` e o `.env` não vão para o Git.

## Segurança

- Na Mandaê, a rotina **só lê** o painel; nunca responde nem encerra ocorrências.
- Na Nuvemshop, a única alteração é **marcar como enviado** com o rastreio, e só quando o painel mostra que o pacote já saiu. Antes de marcar, o pedido é relido e, se já estiver enviado, nada é feito. Depois, confere se a mudança foi registrada.
- Tokens ficam apenas no `.env` do seu computador.

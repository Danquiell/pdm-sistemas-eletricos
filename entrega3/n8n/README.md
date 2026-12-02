# n8n: envio, verificações e avisos

O fluxo `Trabalho PDM - Entrega 3` faz pelo n8n o que os scripts `4_publicar_eventos.sh` e
`5_verificar.sh` e as consultas do BigQuery fazem à mão, e avisa no Discord. O fluxo está em `workflow.json`. Ele foi
gerado pelo `montar_workflow.py`, que lê o `../modelo_clima/eventos.sql`.

| Etapa | Nó | O que faz |
|---|---|---|
| 1 | Executar manualmente e Horário automático | Inicia o fluxo na apresentação ou a cada 30 minutos |
| 2 | Verifica a API | `GET /health` precisa responder 200 |
| 3 | Verifica o Dataflow | O job `alertas-usinas` precisa estar em `JOB_STATE_RUNNING` |
| 4 | API e Dataflow ok? | Se algum falhar: `AVISO: falha nas verificações`, sem publicar nada |
| 5 | Busca os eventos | Roda o `eventos.sql` com o filtro de datas trocado por `@dias` e `@usina` |
| 6 | Converte para base64 | Cada linha já é o evento em JSON, igual ao `eventos.jsonl` |
| 7 | Publica no Pub/Sub | Um `POST` em `topics/usina-dia:publish`, com até 500 mensagens por chamada |
| 8 | Espera e conferência | Conta eventos, erros e alertas desde o início da execução |
| 9 | Erro ou alerta? | `AVISO: erro ou alerta`, com as usinas marcadas, ou `Fim: tudo normal` |
| 10 | Envia ao Discord | Manda cada `FALHA` ou `AVISO` para o canal `#reports` do servidor `PDM \| ONS` |

O resultado também fica no nó de aviso, dentro do n8n. A mensagem do Discord diz o que a execução
fez (dias e usina enviados, ou só conferência), o resumo da conferência, os alertas de geração com o
aproveitamento real e o esperado, as usinas só com anomalia do K-Means em uma linha, até 3 erros e
o link da execução. Quando a conferência não encontra nada,
nenhuma mensagem é enviada. Se o Discord falhar, a execução continua e o erro aparece no nó
**Envia ao Discord**.

## Como executar

- **Na apresentação:** abra o workflow, ajuste o nó **Parâmetros** se precisar e clique em
  **Execute workflow**.
- **Por horário:** o nó **Horário automático** roda a cada 30 minutos, mas só com o workflow
  publicado. Para desligar o horário, despublique o workflow.

O horário usa os mesmos parâmetros. Com o Dataflow ligado, cada execução publica os eventos de novo.

## Parâmetros

Edite os valores no nó **Parâmetros** do n8n.

| Parâmetro | Padrão | Uso |
|---|---|---|
| `dias` | `2026-08-01` | Um ou mais dias, separados por vírgula |
| `usina` | vazio | `id_ons` de uma usina, como `CJU_BACAN`. Vazio envia todas |
| `espera_s` | `40` | Segundos de espera antes de conferir o BigQuery |
| `simular` | `false` | Busca e prepara os eventos, mas não publica nem verifica o Dataflow |
| `so_conferir` | `false` | Só confere os últimos `janela_min` minutos |
| `janela_min` | `30` | Janela do modo `so_conferir` |

## Resultado em 02/12/2026

Os testes foram feitos com o Dataflow em Running, depois do `PRONTO` do `aquecer.sh`.

| Parâmetros | Tempo | Resultado |
|---|---|---|
| `CJU_BACAN` em 08/08 e 16/08, espera de 20 s | 29 s | 2 de 2 eventos chegaram. 1 alerta de geração em 16/08: 48,7% real, 81,4% esperado, com apoio do ONS |
| 01/08 inteiro, espera de 40 s | 49 s | 234 de 234 chegaram, 0 erros, 5 alertas de geração e 12 anomalias do K-Means. Só a Canudos I tem apoio do ONS |
| Dataflow desligado | 3 a 20 s | `FALHA`: eventos não publicados |
| `simular` para 01/08 | 3 s | 234 eventos. Iguais ao `eventos.jsonl`, com diferença até 10⁻⁹ |
| Dataflow desligado, com o Discord | - | Mensagem `FALHA` recebida no `#reports` |
| `so_conferir` das últimas 24 h, com o Discord | - | Mensagem `AVISO` recebida no `#reports`: 237 eventos, 6 alertas de geração e 12 anomalias |

Os resultados são os mesmos dos Blocos 2 e 3 do roteiro. Os eventos que o n8n envia também entram na
consulta 3, que conta os últimos 30 minutos.

## Montar em outro n8n

1. No Google Cloud, crie uma conta de serviço com os papéis **Dataflow Viewer**, **BigQuery Job User**
   e **BigQuery Data Viewer**. Dê também o papel **Pub/Sub Publisher**, só no tópico `usina-dia`.
2. No n8n, crie uma credencial do tipo **Google Service Account API**. Preencha o email e a chave
   privada, ligue **Set up for use in HTTP Request node** e use o scope
   `https://www.googleapis.com/auth/cloud-platform`. A chave não vai para o GitHub.
3. Crie um bot no Discord Developer Portal, adicione o bot ao servidor e dê a ele permissão para
   ver o canal e enviar mensagens. No n8n, crie uma credencial **Discord Bot API** com o token.
4. Importe o `workflow.json` e escolha as credenciais nos nós HTTP, BigQuery e Discord. Em outro
   servidor do Discord, troque `DISCORD_SERVIDOR` e `DISCORD_CANAL` no `montar_workflow.py` e gere
   o workflow de novo. O workflow e as credenciais precisam estar no mesmo projeto do n8n.

Para gerar o `workflow.json` de novo depois de mudar o `eventos.sql`:

```bash
python3 montar_workflow.py
```

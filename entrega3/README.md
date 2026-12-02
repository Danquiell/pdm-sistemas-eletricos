# Entrega 3: alertas de geração em tempo real

O fluxo recebe os dados de uma usina em um dia, consulta dois modelos e grava a resposta no
BigQuery.

![Arquitetura da entrega 3](arquitetura.svg)

| Modelo | Pergunta que responde | Usa clima? |
|---|---|---|
| K-Means (entrega 1) | A energia desse dia está fora do padrão? | Não |
| Geração com clima (entrega 3) | A usina gerou menos do que deveria com esse clima? | Sim |

## Testar no computador

```bash
./testar.sh
```

O script instala as bibliotecas na primeira vez, roda os testes da API e do pipeline e mostra um
exemplo. Precisa do Linux, do Python 3.12 e de internet na primeira vez. Não acessa o GCP.

A usina eólica Canudos I (CJU_BACAN, BA) teve aproveitamento parecido em dois dias:

| Dia | Vento | Aproveitamento | Modelo esperava | Referência do ONS | Resposta |
|---|---|---|---|---|---|
| 08/08/2026 | 1,9 m/s | 49,7% | 45,7% | 42,4% | normal |
| 16/08/2026 | 3,0 m/s | 48,7% | 81,4% | 74,8% | alerta |

O exemplo foi escolhido porque o modelo e o ONS concordam, e ele não representa todos os alertas.
A causa do alerta não foi verificada.

## Executar no GCP

Os scripts usam os nomes definidos em `comum.sh`. Rode no Cloud Shell, dentro desta pasta e nesta
ordem:

| Comando | O que faz |
|---|---|
| `gcp/1_preparar.sh` | Liga a API do Dataflow e cria o tópico, a assinatura, o bucket e a tabela |
| `gcp/2_publicar_api.sh` | Publica a API, testa a versão nova e só depois muda o tráfego |
| `gcp/3_iniciar_dataflow.sh` | Inicia o pipeline com uma máquina |
| `gcp/aquecer.sh` | Envia um evento e espera ele aparecer no BigQuery. Só continue depois do `PRONTO` |
| `gcp/4_publicar_eventos.sh 2026-08-01` | Envia os 234 eventos do dia |
| `gcp/5_verificar.sh` | Mostra a situação da API, do pipeline e da última hora de eventos |
| `gcp/6_desligar.sh` | Encerra o pipeline |

O `aquecer.sh` e os scripts 1, 2, 3, 4 e 6 alteram o projeto, e os serviços ligados podem gerar custo.

### Resultado no GCP

Em 01/12/2026, o fluxo rodou em 4 ensaios com Pub/Sub, Dataflow, Cloud Run e BigQuery. As 1.182 linhas
avaliadas são iguais às calculadas no computador. Nos 936 eventos de 01/08, metade das chamadas à
API levou até 894 ms, e 95% levaram até 1.730 ms. Da entrada no Pub/Sub até o fim da chamada, a
mediana foi de 6,9 s, e o maior tempo, de 27,2 s. Esses tempos não incluem a gravação no BigQuery.

O status Running do Dataflow não garante que o fluxo já está pronto. Espere o `PRONTO` do
`aquecer.sh` antes de enviar os eventos.

## Modelo de geração com clima

É um modelo de regressão, não de clusterização. O algoritmo é o HistGradientBoosting, do
scikit-learn, que combina várias árvores de decisão. Ele usa regressão quantílica para estimar o
valor esperado (mediana) e um valor baixo, que só 5% dos dias parecidos devem ficar abaixo.

1. O aproveitamento é (energia gerada + energia perdida) / energia disponível. Somar a energia
   perdida evita que um corte registrado pareça uma queda. A energia disponível é 24 x potência
   disponível média.
2. O clima é a média das 8 estações do INMET mais próximas que têm pelo menos 80% das leituras
   necessárias no dia. Quanto mais perto a estação, maior o peso (1 / distância²).
3. O modelo usa tipo de usina, estado, época do ano, potência disponível, média e variação da
   usina no treino e oito medidas do clima. Temperatura, vento e radiação também são comparados
   com o normal da usina.
4. A pontuação é (esperado - real) / distância entre as duas estimativas. Há um alerta quando ela
   passa do limite. Esse limite vem dos 3 meses antes
   do teste e deixa 2% desses dias acima dele, o mesmo percentual usado no K-Means.

O modelo não usa os dias anteriores. Por isso, uma falha longa não muda o valor esperado quando o
clima e a potência disponível são os mesmos.

### Resultados

Na validação cruzada por tempo, cada uma das 5 rodadas treina com o passado e testa nos 3 meses
seguintes. No teste final, o treino vai até 28/02/2026, e o teste, de 01/03 a 19/08/2026. O erro
está em pontos percentuais de aproveitamento. Para comparar as versões com o mesmo número de
alertas, cada uma marca 2% dos dias. Uma queda simulada reduz a geração em 50%.

| Versão | Erro: 5 rodadas | Erro: teste final | Quedas encontradas: 5 rodadas | Quedas encontradas: teste final |
|---|---|---|---|---|
| Sem clima | 16,38 | 13,45 | 11,7% | 10,5% |
| Clima embaralhado | 16,03 | 13,35 | 11,6% | 10,2% |
| **Com clima** | **11,65** | **10,91** | **23,2%** | **20,9%** |

No clima embaralhado, cada dia recebe o clima de outro dia da mesma usina e do mesmo mês. Com o
limite fixo usado pela API, o teste final teve 556 alertas e encontrou 15,8% das quedas. Sem
clima, foram 843 alertas e 11,6% das quedas.

### Os alertas em dias reais estão certos?

Ainda não sabemos, porque não há uma lista de falhas reais. O `conferir_alertas.py` compara os
alertas com a geração de referência do ONS, que não é entrada do modelo. A referência apoia o alerta
quando a energia gerada mais a perdida fica pelo menos 20% abaixo dela. Todas as versões marcam 2%
dos dias.

| Dias comparados | Com apoio do ONS: 5 rodadas | Com apoio do ONS: teste final |
|---|---|---|
| Alertas sem clima | 30,0% | 30,9% |
| Alertas com clima embaralhado | 30,3% | 36,8% |
| Alertas com clima | 34,0% | 32,2% |
| Todos os dias | 5,6% | 7,8% |

Os alertas têm apoio do ONS com mais frequência do que o conjunto de todos os dias, mas cerca de 2
em cada 3 não têm esse apoio. O ganho do clima não se confirmou nessa comparação. A referência
também é uma estimativa e não confirma nem descarta um defeito.

Para refazer os resultados, depois de rodar o `testar.sh`:

```bash
cd modelo_clima
.venv/bin/python treinar.py
.venv/bin/python validar.py
.venv/bin/python conferir_alertas.py
```

## API

O `/v1/predict` mantém o formato da entrega 2. O `/v2/predict` recebe também `clima` e devolve o
resultado dos dois modelos. Cada linha de `modelo_clima/eventos.jsonl` é um pedido completo.

Quando não dá para avaliar a geração, `geracao.status` informa o motivo: `SEM_CLIMA`,
`USINA_SEM_TREINO`, `SEM_POTENCIA_DISPONIVEL`, `TIPO_DIFERENTE_DO_TREINO` ou
`FALTA_USINA_OU_DIA`. Nesses casos, o K-Means responde normalmente.

## Arquivos

| Arquivo | Para quê |
|---|---|
| `modelo_clima/geracao.py` | Conta do modelo, usada no treino e na API |
| `modelo_clima/treinar.py` e `validar.py` | Treino, teste final e validação cruzada |
| `modelo_clima/conferir_alertas.py` | Comparação dos alertas com a referência do ONS |
| `modelo_clima/app.py` | API com as rotas `/v1/predict` e `/v2/predict` |
| `modelo_clima/eventos.sql` | Consulta que gera os eventos com energia e clima |
| `pipeline/pipeline.py` | Dataflow: Pub/Sub, API e BigQuery |
| `pipeline/publicar.py` | Envia os eventos ao Pub/Sub |
| `pipeline/tabela.sql` e `consultas.sql` | Tabela e view da Gold e consultas da apresentação |
| `n8n/workflow.json` | Fluxo do n8n: verifica a API e o Dataflow, publica os eventos, confere o BigQuery e avisa no Discord. Veja o [README](n8n/README.md) |
| `n8n/montar_workflow.py` | Gera o `workflow.json` a partir do `eventos.sql` |

`detector.py`, `contexto.py` e `modelo_anomalia_perda.json` são os arquivos da entrega 2. Eles
também estão nesta pasta porque o contêiner da API precisa deles.

Para gerar os eventos de novo no Cloud Shell:

```bash
cd modelo_clima
bq query --quiet --use_legacy_sql=false --format=json --max_rows=10000 \
  < eventos.sql | jq -r '.[].evento' > eventos.jsonl
```

## Limites

- Não há uma lista de falhas reais. As quedas foram simuladas, e o alerta indica um dia para
  investigar. Com o limite da API, o modelo não encontra cerca de 84% das quedas de 50%.
- O valor esperado pode ficar muito longe da referência do ONS e passar de 100%. Na CJU_RSQ69, em
  05/08/2026, o modelo esperava 125,9%, e a referência indicava 17,7%.
- O número de alertas com o limite fixo varia entre os períodos. Nas 5 rodadas, a versão com
  clima teve de 179 a 911 alertas. O limite precisa ser revisto quando houver dados novos.
- As quedas simuladas não mudam a potência disponível. Uma falha que reduza essa potência pode
  não gerar alerta.
- O modelo só avalia o dia depois que ele termina e os dados chegam. A demonstração envia dados
  históricos de 01 a 19/08/2026 como se chegassem agora.
- O período do teste final já tinha sido usado em outras análises do projeto.
- A queda de 50%, a regra de 20% do ONS, as 8 estações, o peso, o mínimo de 30 dias de treino por usina e a faixa mínima
  de 0,02 foram escolhidos arbitrariamente. O mínimo de 80% das leituras vem da entrega 2, onde
  também foi uma escolha arbitrária.

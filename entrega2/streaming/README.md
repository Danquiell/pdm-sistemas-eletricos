# Streaming do clima (INMET) e junção com a energia

Esta pasta põe o clima do INMET dentro do GCP como se ele chegasse em tempo real e junta, por
usina e dia, o clima com a energia perdida que a entrega 1 calculou. É o que permite olhar um
dia marcado como anômalo pelo modelo e ver como estava o vento, a radiação e a chuva perto da
usina.

O "tempo real" é um replay: o produtor lê um recorte fixo do histórico do INMET (34 estações do
Nordeste, 01 a 19/08/2026, 14.521 leituras horárias) e publica uma leitura por vez no Pub/Sub,
a 20 por segundo. O resto do caminho é o mesmo que seria com dado chegando de verdade.

## Caminho do dado

```
snapshot_inmet_agosto2026.jsonl  (gerado pelo preparar.py, não fica no repositório)
  -> produtor.py            publica no tópico inmet-horario-stream
  -> Pub/Sub                assinatura push inmet-horario-processamento
  -> Cloud Run              serviço pipeline-ons-streaming, rota /inmet/pubsub (inmet_service.py)
  -> BigQuery bruto         sistema_eletrico.inmet_stream_raw          (tudo que chegou)
  -> BigQuery limpo         sistema_eletrico_silver.inmet_stream_horario
                            sistema_eletrico_silver.inmet_stream_rejeitados (com o motivo)
  -> view canônica          sistema_eletrico_gold.v_inmet_stream_horario  (sem reentregas)
  -> clima por dia          sistema_eletrico_gold.v_inmet_stream_diario
  -> clima + energia        sistema_eletrico_gold.v_energia_inmet_stream_diario
  -> API de anomalias       entrega2/inferencia, campo contexto_inmet da resposta
```

O mesmo serviço do Cloud Run tem uma segunda rota, `/pubsub` (`ons_legacy.py`), que recebe as
leituras de restrição do ONS do tópico `aula-pdm-sistema-eletrico` e grava em
`sistema_eletrico_silver.restricao_coff_stream`.

## Arquivos

| Arquivo | Para que serve |
|---|---|
| `preparar.py` | Cria as tabelas (`01_infra.sql`), congela o vínculo usina-estação de agosto em `inmet_replay_vinculos` e exporta o snapshot com o `manifesto.json` (lista de estações, número de leituras e SHA-256 do arquivo) |
| `produtor.py` | Publica o snapshot no Pub/Sub. Guarda o ponto onde parou em `checkpoint_<execução>.json` e continua dali se for interrompido |
| `main.py`, `inmet_service.py`, `ons_legacy.py` | O serviço do Cloud Run: rota do clima e rota do ONS |
| `contrato_referencia.py` | Regras de identidade do evento e de limpeza dos valores, usadas pelo serviço e pelos testes |
| `evento_inmet.schema.json` | Formato da mensagem do clima |
| `01_infra.sql` | Tabelas bruta, limpa e de rejeitados, e a view canônica |
| `02_views_pessoa3.sql` | Views de clima por dia e de clima + energia |
| `03_fila_de_erro.sh` | Liga a fila de erro (dead-letter) na assinatura do clima |
| `deploy.sh` | Publica o serviço do streaming no Cloud Run |
| `validar_pipeline.py` | Teste de aceite pelo Pub/Sub de verdade, numa execução `validacao_*` |
| `pessoa3.py` | Confere a view de clima + energia e recalcula o clima diário em Python, independente do SQL |
| `config_projeto.json` | Parâmetros do projeto e da API (contrato 1.1.0) |
| `openapi.json`, `predict_request.schema.json`, `predict_response.schema.json` | Contrato da API de anomalias |

## Ordem para montar do zero

Tudo no projeto `pdm-sistema-eletrico-2026`, região `us-central1`, com o gcloud logado
(o Cloud Shell já serve). Bibliotecas: `pip install -r requirements.txt`.

1. `python preparar.py`. Gera `snapshot_inmet_agosto2026.jsonl` e `manifesto.json` nesta pasta.
   O serviço recusa leitura de estação ou de snapshot que não esteja no manifesto, então o
   `manifesto.json` publicado no Cloud Run tem que ser o mesmo que o produtor usa.
2. Publicar o serviço: `bash deploy.sh`. Ele roda o
   `gcloud run deploy pipeline-ons-streaming --source . --region us-central1 --max-instances 1 --no-allow-unauthenticated --service-account pipeline-streaming@pdm-sistema-eletrico-2026.iam.gserviceaccount.com`
   com as demais configurações do serviço publicado.
   Fica com uma instância só porque a checagem de duplicata guarda os hashes em memória.
3. Criar o tópico `inmet-horario-stream` e a assinatura push `inmet-horario-processamento`
   apontando para `URL_DO_SERVICO/inmet/pubsub`, com token OIDC da conta
   `pubsub-push-pipeline` (a única com permissão de chamar o serviço).
4. `bash 03_fila_de_erro.sh`.
5. Rodar `02_views_pessoa3.sql` no BigQuery.
6. `python produtor.py --run-id demo_AAAAMMDD_NN`. A execução oficial é `demo_20261018_01`.
   Para uma nova, usar outro nome: o mesmo nome continua do checkpoint.
7. `python validar_pipeline.py`. Manda casos de propósito (republicação, conflito, valor com
   vírgula, tudo nulo, JSON quebrado) e confere onde cada um foi parar.
8. `python pessoa3.py --run-id demo_AAAAMMDD_NN --final`.

## Regras que valem para quem lê os dados

**Duplicatas.** O Pub/Sub pode entregar a mesma mensagem mais de uma vez. A tabela limpa guarda
todas; a view `v_inmet_stream_horario` deixa uma por `replay_run_id` + `event_id`. Se a mesma
leitura chegar com valores diferentes, ela sai da view e vai para os rejeitados com
`DUPLICATE_CONFLICT`: nenhuma das duas versões é escolhida no chute.

**Execuções.** Cada rodada do produtor tem um `replay_run_id`. A view de clima + energia tem
uma cópia das 3.705 linhas de energia para cada execução, então qualquer soma precisa filtrar
a execução. As execuções `validacao_*` são testes e ficam fora dessa view desde 25/10/2026;
antes, uma soma sem filtro saía 5 vezes maior que a Gold.

**Leitura atrasada.** As views não guardam resultado: cada consulta recalcula a partir da
tabela limpa. Uma leitura que chega depois entra na próxima consulta e muda o total daquele
dia sem aviso. O campo `atualizado_em_utc` diz quando chegou a última leitura usada no dia.
Quem precisa de um número fixo (um relatório, por exemplo) deve anotar o `atualizado_em_utc`
junto. A API guarda o clima em memória por até 10 minutos, então pode levar esse tempo para
mostrar uma leitura nova. No replay de agosto, o produtor terminou em 18/10/2026 e nada chegou
depois, então os totais estão fechados.

**Clima incompleto.** O `status_contexto` diz se o clima do dia serve: `APTO_PARA_CONTEXTO`
quando a eólica tem pelo menos 80% das horas com vento, ou a solar tem pelo menos 80% das
horas de radiação entre 8 h e 16 h e 80% das horas com temperatura; `PARCIAL` quando não;
`SEM_VINCULO` quando a usina não tem estação; `AGUARDANDO_STREAM` quando o clima ainda não
chegou. Na execução oficial: 3.549 aptos e 156 parciais.

**Fila de erro.** Mensagem que o serviço recusa com erro 5xx cinco vezes vai para o tópico
`inmet-horario-stream-dlq` e fica guardada 7 dias na assinatura
`inmet-horario-stream-dlq-guarda`. Mensagem com dado errado não é erro 5xx: ela é gravada nos
rejeitados com o motivo e confirmada.

## Rota do ONS

As leituras do ONS no tópico `aula-pdm-sistema-eletrico` chegavam por dois caminhos: a
assinatura push `pipeline-ons-push` (Cloud Run, com limpeza e enriquecimento, grava em
`restricao_coff_stream`) e a assinatura BigQuery `aula-pdm-sistema-eletrico-bq` (gravação
direta, sem limpeza, em `restricao_coff_pubsub`). A segunda foi apagada em 25/10/2026. Nenhuma
view usava `restricao_coff_pubsub`; a tabela continua lá com as 85 linhas que recebeu.
## Replay nacional (Brasil)

A tabela `usina_estacao_brasil_v1` cruza as coordenadas por vigência de cada usina com
o catálogo nacional de estações automáticas do INMET. Entre as estações em operação
na data segundo o cadastro, vence a menor distância geodésica. A UF não restringe
o cruzamento. O código da estação resolve empates. Dados ausentes ou parciais
conservam a estação escolhida e aparecem na qualidade do contexto do dia.

O vínculo espacial cobre toda a Gold existente. O replay nacional é parametrizado
por `--run-id`; a janela vem de `replay.dia_local_inicio`/`dia_local_fim_inclusivo`
em `config_projeto.json`. O replay atual, `brasil_20260301_20260819_v1`, cobre de
1º de março a 19 de agosto de 2026 (período de teste do modelo) para todos os estados
com usinas na Gold. O anterior, `brasil_202608_v1` (1 a 19/08), continua válido.
A agregação continua em horário de Brasília, igual ao contrato do ONS. O modelo e o
contrato da API de inferência continuam os mesmos.

Cada run gera seus próprios arquivos e sua view de contexto:
`snapshot_inmet_<run>.jsonl`, `manifesto_<run>.json` e
`v_energia_inmet_<run com - virando _>`. O `05_contexto_brasil.sql` é um molde
(`@@VIEW@@`, `@@RUN@@`, `@@DIA_INI@@`, `@@DIA_FIM@@`) preenchido pelo
`preparar_brasil.py`; não rode esse arquivo direto no BigQuery.

No Cloud Shell, com acesso ao projeto `pdm-sistema-eletrico-2026`, execute de dentro
de `entrega2/streaming` com Python e as dependências de `requirements.txt`:

O servidor do INMET recusa o curl sem User-Agent de navegador (conexão resetada,
0 bytes) e costuma derrubar a conexão no meio do download (erro 56 do curl). O laço abaixo retoma do ponto em que parou (`-C -`) e repete até completar;
no fim, o `zipfile -t` confere o CRC de todos os arquivos do ZIP.

```bash
RUN=brasil_20260301_20260819_v1
ZIP=/tmp/inmet-2026.zip
URL=https://portal.inmet.gov.br/uploads/dadoshistoricos/2026.zip
for tentativa in $(seq 1 20); do
  curl --fail -L --http1.1 \
    -A "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36" \
    -H "Referer: https://portal.inmet.gov.br/dadoshistoricos" \
    --retry 8 --retry-all-errors --retry-delay 5 -C - -o "$ZIP" "$URL" && break
  echo "download interrompido (tentativa $tentativa); retomando..." >&2; sleep 5
done
# Alternativa ao laço com curl (também precisa de User-Agent e Referer):
# wget -c -t 0 --user-agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36" \
#   --header="Referer: https://portal.inmet.gov.br/dadoshistoricos" -O "$ZIP" "$URL"
python -m zipfile -t "$ZIP" && echo "ZIP íntegro"

# Cobertura: usa o mesmo critério do preparar_brasil.py (última edição de cada estação).
# Precisa começar até 01/03/2026 e ir até 20/08/2026, pois a leitura das 03:00Z do dia 20
# fecha os acumulados do dia 19. Sai com erro se não cobrir.
python - "$ZIP" <<'PY'
import datetime as dt, re, sys, zipfile
padrao = re.compile(r'^INMET_[A-Z]+_[A-Z]{2}_([A-Z]\d{3})_.+_(\d{2}-\d{2}-\d{4})_A_(\d{2}-\d{2}-\d{4})\.CSV$', re.I)
data = lambda s: dt.datetime.strptime(s, '%d-%m-%Y').date()
series = {}
for nome in zipfile.ZipFile(sys.argv[1]).namelist():
    m = padrao.fullmatch(nome.rsplit('/', 1)[-1])
    if m and (m[1] not in series or data(m[3]) > series[m[1]][1]):
        series[m[1]] = data(m[2]), data(m[3])
ini, fim = dt.date(2026, 3, 1), dt.date(2026, 8, 20)
print(f'{len(series)} estações; menor início {min(a for a, _ in series.values())}; '
      f'maior fim {max(b for _, b in series.values())}')
curtas = sorted(c for c, (a, b) in series.items() if a > ini or b < fim)
print(f'{len(curtas)} estações não cobrem {ini} a {fim} inteiro: {curtas[:20]}')
ok = max(b for _, b in series.values()) >= fim and min(a for a, _ in series.values()) <= ini
print('COBERTURA OK' if ok else 'COBERTURA INSUFICIENTE: não rode o preparar_brasil.py')
sys.exit(0 if ok else 1)
PY

# Amplia só a view de clima diário. Não rode o 02 inteiro: ele recria a view servida à API.
bq query --use_legacy_sql=false < 06_ampliar_clima_diario.sql
python preparar_brasil.py "$ZIP" --run-id "$RUN"
# Todos os manifesto_*.json vão no consumidor; o deploy leva também o config com a janela nova.
./deploy.sh
python produtor.py --manifesto "manifesto_$RUN.json" --run-id "$RUN" --rate 20
# Só aponte a API para a expansão após o aceite. O push é assíncrono.
python validar_brasil.py "manifesto_$RUN.json" --promover
```

O aceite compara o total de mensagens com o manifesto, valida um único vínculo
por usina/dia e confere se a soma de perdas permanece igual à Gold, tudo na janela
gravada no manifesto. Ele também lista os vínculos interestaduais. A promoção
acumula: a view publicada guarda numa linha de comentário (`-- replays_promovidos:`)
o mapa run → view, mantém os replays já promovidos e substitui só o run atual.
Rodar de novo com o mesmo manifesto não altera nada. Depois da promoção, consulte a
API com `replay_run_id: "brasil_20260301_20260819_v1"` e confira o contexto em uma
usina fora do Nordeste e em um dia de março. Para torná-lo o replay padrão, atualize
somente a variável `RUN_OFICIAL`:

```bash
gcloud run services update api-anomalia-perda --project pdm-sistema-eletrico-2026 \
  --region us-central1 --update-env-vars RUN_OFICIAL=brasil_20260301_20260819_v1
```

Os replays antigos continuam disponíveis pelos IDs `demo_20261018_01` e
`brasil_202608_v1`. Para reverter apenas o padrão, use o mesmo comando com um desses
IDs. O consumidor carrega todos os `manifesto_*.json` da pasta, então mantenha os
manifestos antigos ao fazer novo deploy.
Preserve o ZIP, o snapshot e seu hash para retomadas: outro conteúdo exige novo
ID de replay, nunca a reutilização do mesmo checkpoint.

"""Gera o workflow do n8n da entrega 3 (Trabalho PDM - Entrega 3).

Uso: python -I montar_workflow.py  ->  escreve workflow.json ao lado deste arquivo.
O arquivo gerado nao tem chaves: so a referencia (id e nome) da credencial do n8n.

A busca dos eventos usa o eventos.sql da entrega3 (modelo_clima), trocando apenas o
filtro fixo de 01 a 19/08 pelos parametros @dias e @usina.
"""
import json
import os
import uuid
from pathlib import Path

AQUI = Path(__file__).resolve().parent
# No repositorio: entrega3/n8n/ -> entrega3/modelo_clima/eventos.sql
EVENTOS_SQL = next(p for p in (AQUI.parent / "modelo_clima" / "eventos.sql",
                               AQUI.parent / "entrega3_api_src" / "eventos.sql") if p.exists())

PROJETO = "pdm-sistema-eletrico-2026"
TABELA = f"`{PROJETO}.sistema_eletrico_gold.alertas_tempo_real`"
VIEW = f"`{PROJETO}.sistema_eletrico_gold.v_alertas_tempo_real`"
TOPICO = f"projects/{PROJETO}/topics/usina-dia"
API = "https://api-anomalia-perda-ag2ve5rgla-uc.a.run.app"
CRED = {"id": "n0jYGSCsa26FBtnX", "name": "GCP n8n PDM"}
# Bot do Discord (credencial "PDM Trab"): servidor "PDM | ONS", canal #reports.
DISCORD_CRED = {"id": "yQTkrkYuT6o81nZh", "name": "PDM Trab"}
DISCORD_SERVIDOR = "1577779984506814646"
DISCORD_CANAL = "1577779985068990526"
N8N_URL = "https://n8n.srv953873.hstgr.cloud"
WORKFLOW_ID = "pdmEntrega3Kyber01"
P = "$('Início da execução').first().json"

# Valores do no "Parametros". Na apresentacao, edite-os no n8n antes de executar.
# Para testes: PDM_PARAMS='{"simular": true}' python montar_workflow.py
PARAMETROS = {"dias": "2026-08-01", "usina": "", "espera_s": 40,
              "simular": False, "so_conferir": False, "janela_min": 30}
PARAMETROS.update(json.loads(os.environ.get("PDM_PARAMS", "{}")))


def nid(nome):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "pdm-entrega3/" + nome))


def no(nome, tipo, versao, pos, params, **extra):
    n = {"parameters": params, "type": tipo, "typeVersion": versao,
         "position": pos, "id": nid(nome), "name": nome}
    n.update(extra)
    return n


def campo(nome, valor, tipo="string"):
    return {"id": nid("campo/" + nome), "name": nome, "value": valor, "type": tipo}


def set_node(nome, pos, campos, manter=False):
    p = {"assignments": {"assignments": campos}, "options": {}}
    if manter:
        p["includeOtherFields"] = True
    return no(nome, "n8n-nodes-base.set", 3.4, pos, p)


def if_node(nome, pos, expressao):
    return no(nome, "n8n-nodes-base.if", 2.2, pos, {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
            "conditions": [{"id": nid("cond/" + nome), "leftValue": expressao, "rightValue": "",
                            "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
            "combinator": "and"},
        "looseTypeValidation": True, "options": {}})


def code(nome, pos, js):
    return no(nome, "n8n-nodes-base.code", 2, pos, {"jsCode": js.strip()})


RESPOSTA_COMPLETA = {"response": {"response": {"fullResponse": True, "neverError": True}}}


def bigquery(nome, pos, sql, parametros, timeout_ms=60000):
    return no(nome, "n8n-nodes-base.googleBigQuery", 2.1, pos, {
        "authentication": "serviceAccount",
        "projectId": {"__rl": True, "mode": "id", "value": PROJETO},
        "sqlQuery": sql,
        "options": {
            "location": "US", "returnAsNumbers": True, "timeoutMs": timeout_ms,
            "queryParameters": {"namedParameters": [
                {"name": k, "value": v} for k, v in parametros.items()]}}},
        credentials={"googleApi": CRED}, executeOnce=True, alwaysOutputData=True)


def sql_eventos():
    sql = EVENTOS_SQL.read_text(encoding="utf-8")
    fixo = "WHERE g.dia BETWEEN '2026-08-01' AND '2026-08-19'"
    assert sql.count(fixo) == 1, "eventos.sql mudou: filtro de datas nao encontrado"
    filtro = ("WHERE g.dia IN UNNEST(ARRAY(SELECT DATE(TRIM(d)) FROM UNNEST(SPLIT(@dias, ',')) AS d))\n"
              "    AND (@usina = '' OR g.id_ons = @usina)")
    return ("-- eventos.sql da entrega3 (modelo_clima), com o filtro de datas trocado por @dias e @usina.\n"
            + sql.replace(fixo, filtro).strip().rstrip(";"))


nodes = [
    no("Executar manualmente", "n8n-nodes-base.manualTrigger", 1, [0, 300], {}),

    # So dispara com o workflow publicado. Para desligar o horario, despublique o workflow.
    no("Horário automático", "n8n-nodes-base.scheduleTrigger", 1.2, [0, 500], {
        "rule": {"interval": [{"field": "minutes", "minutesInterval": 30}]}}),

    set_node("Parâmetros", [220, 400], [
        # Um ou mais dias, separados por virgula. Ex.: "2026-08-08,2026-08-16".
        campo("dias", PARAMETROS["dias"]),
        # id_ons de uma usina (ex.: CJU_BACAN). Vazio = todas.
        campo("usina", PARAMETROS["usina"]),
        campo("espera_s", PARAMETROS["espera_s"], "number"),
        campo("simular", PARAMETROS["simular"], "boolean"),
        campo("so_conferir", PARAMETROS["so_conferir"], "boolean"),
        campo("janela_min", PARAMETROS["janela_min"], "number"),
    ]),

    set_node("Início da execução", [440, 400], [
        campo("dias", "={{ String($json.dias).replace(/\\s/g, '') }}"),
        campo("usina", "={{ String($json.usina ?? '').trim() }}"),
        # Inicio da janela de conferencia, em UTC. No modo so_conferir, volta janela_min minutos.
        campo("inicio", "={{ ($json.so_conferir ? $now.minus({ minutes: Number($json.janela_min) }) : $now)"
              ".toUTC().toFormat('yyyy-MM-dd HH:mm:ss') }}"),
    ], manter=True),

    if_node("Só conferir?", [660, 400], "={{ $json.so_conferir }}"),
    if_node("Só simular?", [880, 500], "={{ $json.simular }}"),

    # ---------- Verificacoes ----------
    no("Verifica a API", "n8n-nodes-base.httpRequest", 4.2, [880, 640], {
        "method": "GET", "url": API + "/health",
        "options": {**RESPOSTA_COMPLETA, "timeout": 60000}},
        retryOnFail=True, maxTries=2, waitBetweenTries=3000, onError="continueRegularOutput"),

    no("Verifica o Dataflow", "n8n-nodes-base.httpRequest", 4.2, [1100, 640], {
        "method": "GET",
        "url": f"https://dataflow.googleapis.com/v1b3/projects/{PROJETO}/locations/us-central1/jobs?filter=ACTIVE",
        "authentication": "predefinedCredentialType", "nodeCredentialType": "googleApi",
        "options": {**RESPOSTA_COMPLETA, "timeout": 30000}},
        credentials={"googleApi": CRED}, onError="continueRegularOutput"),

    code("Avalia verificações", [1320, 640], r"""
const api = $('Verifica a API').first().json;
const df = $('Verifica o Dataflow').first().json;

const api_ok = api.statusCode === 200 && api.body?.status === 'ok';
const api_detalhe = api_ok ? 'API respondeu 200'
  : `API falhou: ${api.statusCode ?? ''} ${api.error?.message ?? JSON.stringify(api.body ?? '').slice(0, 120)}`;

// Sem job ativo, o Dataflow devolve {} (sem a lista "jobs").
const jobs = (df.statusCode === 200 && df.body?.jobs) || [];
const job = jobs.find(j => j.name === 'alertas-usinas');
const dataflow_ok = !!job && job.currentState === 'JOB_STATE_RUNNING';
let dataflow_detalhe;
if (df.statusCode !== 200) dataflow_detalhe = `Consulta ao Dataflow falhou: ${df.statusCode ?? ''} ${df.error?.message ?? ''}`;
else if (!job) dataflow_detalhe = 'Nenhum job alertas-usinas ativo (Dataflow desligado)';
else dataflow_detalhe = `Job alertas-usinas em ${job.currentState}`;

return [{ json: { ok: api_ok && dataflow_ok, api_ok, dataflow_ok, api_detalhe, dataflow_detalhe,
                  job_id: job?.id ?? null } }];
"""),

    if_node("API e Dataflow ok?", [1540, 640], "={{ $json.ok }}"),

    set_node("AVISO: falha nas verificações", [1760, 780], [
        campo("resultado", "FALHA"),
        campo("aviso", "={{ 'Eventos NÃO publicados. ' + $json.api_detalhe + '. ' + $json.dataflow_detalhe + '.' }}"),
    ], manter=True),

    # ---------- Busca e publicacao ----------
    bigquery("Busca os eventos", [1980, 520], sql_eventos(),
             {"dias": "={{ " + P + ".dias }}", "usina": "={{ " + P + ".usina }}"}, timeout_ms=120000),

    code("Converte para base64", [2200, 520], r"""
// Cada linha do eventos.sql ja e o evento em JSON. O Pub/Sub recebe o texto em base64.
// Ate 500 mensagens por chamada (o limite do Pub/Sub e 1.000).
const p = $('Início da execução').first().json;
const eventos = $input.all().map(i => i.json.evento).filter(Boolean);
if (eventos.length === 0) return [{ json: { total: 0, dias: p.dias, usina: p.usina } }];

const LOTE = 500;
const saida = [];
for (let i = 0; i < eventos.length; i += LOTE) {
  const parte = eventos.slice(i, i + LOTE);
  saida.push({ json: {
    total: eventos.length, lote: saida.length + 1, mensagens_no_lote: parte.length,
    corpo: { messages: parte.map(e => ({ data: Buffer.from(e, 'utf8').toString('base64') })) },
  } });
}
if (p.simular) saida[0].json.eventos = eventos;
return saida;
"""),

    if_node("Há eventos?", [2420, 520], "={{ $json.total > 0 }}"),

    set_node("AVISO: nenhum evento", [2640, 680], [
        campo("resultado", "FALHA"),
        campo("aviso", "={{ 'Nenhum evento encontrado para dia=' + $json.dias + (($json.usina) ? ' e usina=' + $json.usina : '') + '. Nada foi publicado.' }}"),
    ], manter=True),

    if_node("Simulação?", [2640, 440], "={{ " + P + ".simular }}"),

    no("Fim: simulação (nada publicado)", "n8n-nodes-base.set", 3.4, [2860, 300], {
        "assignments": {"assignments": [
            campo("resultado", "SIMULACAO"),
            campo("aviso", "={{ 'Simulação: ' + $json.total + ' eventos prontos para o Pub/Sub. Nada foi publicado.' }}"),
            campo("total", "={{ $json.total }}", "number"),
            campo("eventos", "={{ $json.eventos }}", "array"),
        ]}, "options": {}}, executeOnce=True),

    no("Publica no Pub/Sub", "n8n-nodes-base.httpRequest", 4.2, [2860, 520], {
        "method": "POST", "url": f"https://pubsub.googleapis.com/v1/{TOPICO}:publish",
        "authentication": "predefinedCredentialType", "nodeCredentialType": "googleApi",
        "sendBody": True, "specifyBody": "json", "jsonBody": "={{ JSON.stringify($json.corpo) }}",
        "options": {**RESPOSTA_COMPLETA, "timeout": 60000}},
        credentials={"googleApi": CRED}, onError="continueRegularOutput"),

    code("Registra publicação", [3080, 520], r"""
const respostas = $input.all().map(i => i.json);
const publicados = respostas.reduce((s, r) => s + (r.body?.messageIds?.length ?? 0), 0);
const falhas = respostas.filter(r => r.statusCode !== 200)
  .map(r => `${r.statusCode ?? ''} ${r.error?.message ?? JSON.stringify(r.body ?? '').slice(0, 200)}`);
const total = $('Converte para base64').first().json.total;
return [{ json: { publicados, total, ok: publicados === total && falhas.length === 0, falhas } }];
"""),

    if_node("Publicou tudo?", [3300, 520], "={{ $json.ok }}"),

    set_node("AVISO: falha ao publicar", [3520, 680], [
        campo("resultado", "FALHA"),
        campo("aviso", "={{ 'Pub/Sub aceitou ' + $json.publicados + ' de ' + $json.total + ' eventos. Erros: ' + $json.falhas.join(' | ') }}"),
    ], manter=True),

    no("Espera o processamento", "n8n-nodes-base.wait", 1.1, [3520, 440], {
        "resume": "timeInterval", "amount": "={{ " + P + ".espera_s }}", "unit": "seconds"},
        webhookId=nid("wait")),

    # ---------- Conferencia no BigQuery ----------
    bigquery("Conta eventos", [3740, 200],
             "SELECT COUNT(*) AS eventos, COUNTIF(erro IS NOT NULL) AS erros,\n"
             "       COUNTIF(geracao_alerta) AS alertas_geracao,\n"
             "       COUNTIF(kmeans_anomalia) AS anomalias_kmeans\n"
             f"FROM {TABELA}\nWHERE processado_em >= TIMESTAMP(@inicio)",
             {"inicio": "={{ " + P + ".inicio }}"}),

    bigquery("Lista usinas marcadas", [3960, 200],
             "SELECT nom_usina, id_estado, CAST(dia AS STRING) AS dia, geracao_alerta, kmeans_anomalia,\n"
             "       IF(geracao_alerta, apoio_ons, NULL) AS apoio_ons,\n"
             "       aproveitamento_real_pct AS real_pct, aproveitamento_esperado_pct AS modelo_pct\n"
             f"FROM {VIEW}\n"
             "WHERE processado_em >= TIMESTAMP(@inicio) AND (geracao_alerta OR kmeans_anomalia)\n"
             "ORDER BY geracao_alerta DESC, apoio_ons DESC\nLIMIT 50",
             {"inicio": "={{ " + P + ".inicio }}"}),

    bigquery("Lista erros", [4180, 200],
             "SELECT SUBSTR(evento, 1, 200) AS evento, erro,\n"
             "       CAST(DATETIME(processado_em, 'America/Sao_Paulo') AS STRING) AS processado_em\n"
             f"FROM {TABELA}\n"
             "WHERE erro IS NOT NULL AND processado_em >= TIMESTAMP(@inicio)\n"
             "ORDER BY processado_em DESC\nLIMIT 10",
             {"inicio": "={{ " + P + ".inicio }}"}),

    code("Monta resumo", [4400, 200], r"""
const p = $('Início da execução').first().json;
const t = $('Conta eventos').first().json;
// O BigQuery devolve BOOL como texto ("true"/"false").
const b = v => v === true || v === 'true';
const usinas = $('Lista usinas marcadas').all().map(i => i.json).filter(j => j.nom_usina)
  .map(j => ({ ...j, geracao_alerta: b(j.geracao_alerta), kmeans_anomalia: b(j.kmeans_anomalia),
               apoio_ons: j.apoio_ons == null ? null : b(j.apoio_ons) }));
const erros = $('Lista erros').all().map(i => i.json).filter(j => j.erro);

// No modo so_conferir nada foi publicado nesta execucao.
let publicados = null;
try { publicados = $('Registra publicação').first().json.publicados; } catch (e) {}

const n = v => Number(v ?? 0);
const resumo = {
  conferido_desde_utc: p.inicio,
  modo: p.so_conferir ? 'só conferência' : 'envio completo',
  dias: p.so_conferir ? null : p.dias, usina: p.usina || null,
  publicados,
  eventos: n(t.eventos), erros: n(t.erros),
  alertas_geracao: n(t.alertas_geracao), anomalias_kmeans: n(t.anomalias_kmeans),
};
resumo.incompleto = publicados != null && resumo.eventos < publicados;
resumo.tem_erro_ou_alerta = resumo.incompleto || resumo.erros > 0 ||
                            resumo.alertas_geracao > 0 || resumo.anomalias_kmeans > 0;
const qtd = (v, um, varios) => `${v} ${v === 1 ? um : varios}`;
resumo.texto = (publicados != null ? `${resumo.eventos} de ${publicados} eventos publicados chegaram ao BigQuery` :
                                     qtd(resumo.eventos, 'evento', 'eventos')) +
  `, ${qtd(resumo.erros, 'erro', 'erros')}, ${qtd(resumo.alertas_geracao, 'alerta', 'alertas')} de geração, ` +
  `${qtd(resumo.anomalias_kmeans, 'anomalia', 'anomalias')} do K-Means` +
  (resumo.incompleto ? '. Ainda faltam eventos: aumente espera_s ou rode só conferir' : '');
resumo.usinas_marcadas = usinas;
resumo.mensagens_erro = erros;
return [{ json: resumo }];
"""),

    if_node("Erro ou alerta?", [4620, 200], "={{ $json.tem_erro_ou_alerta }}"),

    set_node("AVISO: erro ou alerta", [4840, 100], [
        campo("resultado", "AVISO"),
        campo("aviso", "={{ 'Conferência: ' + $json.texto + '. Veja usinas_marcadas e mensagens_erro.' }}"),
    ], manter=True),

    set_node("Fim: tudo normal", [4840, 300], [
        campo("resultado", "OK"),
        campo("aviso", "={{ 'Conferência sem erros nem alertas: ' + $json.texto + '.' }}"),
    ], manter=True),

    # ---------- Aviso no Discord (so FALHA e AVISO; "tudo normal" nao manda mensagem) ----------
    code("Monta mensagem do Discord", [5060, 500],
         f"const LINK_EXECUCOES = '{N8N_URL}/workflow/{WORKFLOW_ID}/executions/';" + r"""
const j = $input.first().json;
const p = $('Início da execução').first().json;
const pct = v => v == null ? '?' : Number(v).toFixed(1).replace('.', ',') + '%';
const data = d => d ? String(d).slice(8, 10) + '/' + String(d).slice(5, 7) : '';

// O que esta execucao fez: envio de quais dias e usinas, ou so conferencia.
const min = Number(p.janela_min);
const janela = min % 60 === 0 ? `${min / 60} h` : `${min} min`;
const escopo = p.so_conferir ? `Só conferência das últimas ${janela}, sem envio`
  : `${p.simular ? 'Simulação' : 'Envio'} de ${String(p.dias).split(',').map(data).join(', ').replace(/, ([^,]*)$/, ' e $1')}, ` +
    (p.usina ? `usina ${p.usina}` : 'todas as usinas');

const linhas = [`${j.resultado === 'FALHA' ? '🔴 **FALHA**' : '⚠️ **AVISO**'} · Trabalho PDM - Entrega 3`, escopo, ''];
// No AVISO, o texto da conferencia; na FALHA, o motivo.
linhas.push(j.resultado === 'AVISO' ? j.texto.charAt(0).toUpperCase() + j.texto.slice(1) + '.' : j.aviso);

const usinas = j.usinas_marcadas ?? [];
const alertas = usinas.filter(u => u.geracao_alerta);
if (alertas.length) {
  linhas.push('', `**Alertas de geração (${j.alertas_geracao}):**`);
  for (const u of alertas.slice(0, 12)) {
    linhas.push(`• ${u.nom_usina} (${u.id_estado}) ${data(u.dia)}: aproveitamento ${pct(u.real_pct)}, ` +
                `esperado ${pct(u.modelo_pct)}` + (u.apoio_ons ? ', com apoio do ONS' : '') +
                (u.kmeans_anomalia ? ', também anomalia do K-Means' : ''));
  }
  if (j.alertas_geracao > Math.min(alertas.length, 12)) linhas.push(`• e mais ${j.alertas_geracao - Math.min(alertas.length, 12)}`);
}
// Anomalias do K-Means sem alerta de geracao: uma linha so, porque pesam menos.
const so_kmeans = usinas.filter(u => u.kmeans_anomalia && !u.geracao_alerta);
if (so_kmeans.length) {
  const um_dia = new Set(so_kmeans.map(u => u.dia)).size === 1;
  const nomes = so_kmeans.map(u => u.nom_usina.replace(/^CONJ\. /, '') + (um_dia ? '' : ' ' + data(u.dia)));
  linhas.push('', `**Só anomalia do K-Means (${so_kmeans.length}${um_dia ? ', ' + data(so_kmeans[0].dia) : ''}):** ` +
              nomes.join(', '));
}
const erros = j.mensagens_erro ?? [];
if (erros.length) {
  linhas.push('', '**Erros:**');
  for (const e of erros.slice(0, 3)) linhas.push('• ' + String(e.erro).slice(0, 200));
}
linhas.push('', 'Execução: ' + LINK_EXECUCOES + $execution.id);

let mensagem = linhas.join('\n');
if (mensagem.length > 1900) mensagem = mensagem.slice(0, 1900) + '\n…';
return [{ json: { mensagem } }];
"""),

    no("Envia ao Discord", "n8n-nodes-base.discord", 2, [5280, 500], {
        "authentication": "botToken", "resource": "message", "operation": "send",
        "guildId": {"__rl": True, "mode": "id", "value": DISCORD_SERVIDOR},
        "sendTo": "channel",
        "channelId": {"__rl": True, "mode": "id", "value": DISCORD_CANAL},
        "content": "={{ $json.mensagem }}", "options": {}},
        credentials={"discordBotApi": DISCORD_CRED}, onError="continueRegularOutput"),
]

ligacoes = [
    ("Executar manualmente", "Parâmetros", 0),
    ("Horário automático", "Parâmetros", 0),
    ("Parâmetros", "Início da execução", 0),
    ("Início da execução", "Só conferir?", 0),
    ("Só conferir?", "Conta eventos", 0),
    ("Só conferir?", "Só simular?", 1),
    ("Só simular?", "Busca os eventos", 0),
    ("Só simular?", "Verifica a API", 1),
    ("Verifica a API", "Verifica o Dataflow", 0),
    ("Verifica o Dataflow", "Avalia verificações", 0),
    ("Avalia verificações", "API e Dataflow ok?", 0),
    ("API e Dataflow ok?", "Busca os eventos", 0),
    ("API e Dataflow ok?", "AVISO: falha nas verificações", 1),
    ("Busca os eventos", "Converte para base64", 0),
    ("Converte para base64", "Há eventos?", 0),
    ("Há eventos?", "Simulação?", 0),
    ("Há eventos?", "AVISO: nenhum evento", 1),
    ("Simulação?", "Fim: simulação (nada publicado)", 0),
    ("Simulação?", "Publica no Pub/Sub", 1),
    ("Publica no Pub/Sub", "Registra publicação", 0),
    ("Registra publicação", "Publicou tudo?", 0),
    ("Publicou tudo?", "Espera o processamento", 0),
    ("Publicou tudo?", "AVISO: falha ao publicar", 1),
    ("Espera o processamento", "Conta eventos", 0),
    ("Conta eventos", "Lista usinas marcadas", 0),
    ("Lista usinas marcadas", "Lista erros", 0),
    ("Lista erros", "Monta resumo", 0),
    ("Monta resumo", "Erro ou alerta?", 0),
    ("Erro ou alerta?", "AVISO: erro ou alerta", 0),
    ("Erro ou alerta?", "Fim: tudo normal", 1),
    ("AVISO: falha nas verificações", "Monta mensagem do Discord", 0),
    ("AVISO: nenhum evento", "Monta mensagem do Discord", 0),
    ("AVISO: falha ao publicar", "Monta mensagem do Discord", 0),
    ("AVISO: erro ou alerta", "Monta mensagem do Discord", 0),
    ("Monta mensagem do Discord", "Envia ao Discord", 0),
]

nomes = {n["name"] for n in nodes}
connections = {}
for origem, destino, saida in ligacoes:
    assert origem in nomes and destino in nomes, (origem, destino)
    main = connections.setdefault(origem, {"main": []})["main"]
    while len(main) <= saida:
        main.append([])
    main[saida].append({"node": destino, "type": "main", "index": 0})

workflow = {
    "id": WORKFLOW_ID,
    "name": "Trabalho PDM - Entrega 3",
    "nodes": nodes,
    "connections": connections,
    "settings": {"executionOrder": "v1", "timezone": "America/Sao_Paulo"},
    "active": False,
    "pinData": {},
}

saida = AQUI / "workflow.json"
saida.write_text(json.dumps(workflow, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"workflow.json: {len(nodes)} nós")

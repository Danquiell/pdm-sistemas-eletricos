"""Aceite nacional no BigQuery e promoção explícita da view usada pela API."""
import argparse
import datetime as dt
import json
import pathlib
import re

from google.cloud import bigquery

from preparar_brasil import P, nome_view, validar_run

GOLD = f'{P}.sistema_eletrico_gold'
SILVER = f'{P}.sistema_eletrico_silver'
BASE = f'{GOLD}.perda_diaria_usina'
PUBLICA = f'{GOLD}.v_energia_inmet_stream_diario'
LEGADO = f'{GOLD}.v_energia_inmet_stream_diario_legado_br_v1'
VINCULOS = f'{SILVER}.usina_estacao_brasil_v1'
MARCA = '-- replays_promovidos: '


def recorte(manifesto):
    """Run, view e janela do replay, sempre derivados do manifesto."""
    run = validar_run(manifesto['replay_run_id'])
    ini = manifesto.get('dia_local_inicio')
    fim = manifesto.get('dia_local_fim_inclusivo')
    if not (ini and fim):
        # Manifestos antigos não gravavam os dias locais: 03:00Z é a meia-noite BRT do
        # primeiro dia; o fim exclusivo cai no dia seguinte ao último dia do recorte.
        ini = manifesto['inicio_inclusivo'][:10]
        fim = (dt.date.fromisoformat(manifesto['fim_exclusivo'][:10]) - dt.timedelta(days=1)).isoformat()
    dt.date.fromisoformat(ini), dt.date.fromisoformat(fim)
    return {
        'run': run, 'view': f'{GOLD}.{nome_view(run)}', 'dia_ini': ini, 'dia_fim': fim,
        'inicio_utc': manifesto['inicio_inclusivo'], 'fim_utc': manifesto['fim_exclusivo'],
    }


def consultar(client, sql):
    config = bigquery.QueryJobConfig(maximum_bytes_billed=1_000_000_000)
    return [dict(r.items()) for r in client.query(sql, job_config=config, location='US').result()]


def verificar(client, manifesto, r):
    run, br = r['run'], r['view']
    janela = f"dia BETWEEN DATE '{r['dia_ini']}' AND DATE '{r['dia_fim']}'"
    auditoria = consultar(client, f"""
    WITH chaves AS (
      SELECT g.id_ons,g.dia,COUNTIF(v.codigo_estacao IS NOT NULL) AS n
      FROM `{BASE}` g
      LEFT JOIN `{VINCULOS}` v ON g.id_ons=v.id_ons AND g.dia BETWEEN v.inicio AND v.fim
      GROUP BY 1,2
    ),
    ordem AS (
      SELECT COUNT(*) AS n FROM `{VINCULOS}` v
      JOIN `{SILVER}.dim_estacao_inmet_v2` e
        ON v.inicio>=e.inicio_operacao AND (e.fim_operacao IS NULL OR v.inicio<=e.fim_operacao)
      WHERE REGEXP_CONTAINS(e.codigo_estacao,r'^[A-Z][0-9]{{3}}$')
        AND e.latitude BETWEEN -90 AND 90 AND e.longitude BETWEEN -180 AND 180
        AND (ST_DISTANCE(ST_GEOGPOINT(v.longitude,v.latitude),ST_GEOGPOINT(e.longitude,e.latitude))/1000
             < v.distancia_km OR
             (ST_DISTANCE(ST_GEOGPOINT(v.longitude,v.latitude),ST_GEOGPOINT(e.longitude,e.latitude))/1000
              = v.distancia_km AND e.codigo_estacao < v.codigo_estacao))
    )
    SELECT (SELECT COUNT(*) FROM chaves) AS dias_usina_historicos,
           (SELECT COUNT(DISTINCT id_ons) FROM chaves) AS usinas_historicas,
           (SELECT COUNTIF(n!=1) FROM chaves) AS vinculos_faltantes_ou_duplicados,
           (SELECT n FROM ordem) AS candidatos_melhores,
           (SELECT COUNT(*) FROM `{BASE}` WHERE {janela}) AS linhas_ons,
           (SELECT COUNT(*) FROM `{br}`) AS linhas_contexto,
           (SELECT COUNT(DISTINCT TO_JSON_STRING(STRUCT(id_ons,dia))) FROM `{br}`) AS pares_contexto,
           (SELECT ABS(SUM(mwh_perdido)-(SELECT SUM(mwh_perdido) FROM `{br}`))
              FROM `{BASE}` WHERE {janela}) AS delta_mwh,
           (SELECT COUNT(DISTINCT id_ons) FROM `{br}`) AS usinas_replay,
           (SELECT COUNT(*) FROM `{GOLD}.v_inmet_stream_horario`
              WHERE replay_run_id='{run}'
                AND instante_utc >= TIMESTAMP '{r['inicio_utc']}'
                AND instante_utc < TIMESTAMP '{r['fim_utc']}') AS eventos_canonicos,
           (SELECT COUNT(*) FROM `{SILVER}.inmet_stream_rejeitados`
              WHERE replay_run_id='{run}') AS rejeitados
    """)[0]
    por_uf = consultar(client, f"""
        SELECT id_estado, COUNT(*) AS dias_usina, COUNT(DISTINCT id_ons) AS usinas,
               COUNTIF(status_contexto='APTO_PARA_CONTEXTO') AS aptos,
               COUNTIF(status_contexto='PARCIAL') AS parciais,
               COUNTIF(status_contexto='AGUARDANDO_STREAM') AS aguardando,
               COUNTIF(status_contexto='SEM_VINCULO') AS sem_vinculo
        FROM `{br}` GROUP BY 1 ORDER BY 1
    """)
    cruzamentos = consultar(client, f"""
        SELECT DISTINCT id_ons, uf_usina, codigo_estacao, uf_estacao,
                        ROUND(distancia_km,3) AS distancia_km
        FROM `{VINCULOS}`
        WHERE uf_usina!=uf_estacao AND inicio<=DATE '{r['dia_fim']}' AND fim>=DATE '{r['dia_ini']}'
        ORDER BY id_ons, codigo_estacao
    """)
    auditoria['replay_run_id'] = run
    auditoria['view_contexto'] = br
    auditoria['janela'] = [r['dia_ini'], r['dia_fim']]
    auditoria['por_uf'] = por_uf
    auditoria['cruzamentos'] = cruzamentos
    auditoria['eventos_esperados'] = manifesto['n_eventos']
    auditoria['aprovado'] = (
        auditoria['vinculos_faltantes_ou_duplicados'] == auditoria['candidatos_melhores'] == 0
        and auditoria['linhas_ons'] == auditoria['linhas_contexto'] == auditoria['pares_contexto'] > 0
        and abs(auditoria['delta_mwh']) < 1e-4
        and auditoria['eventos_canonicos'] == manifesto['n_eventos'] > 0
        and auditoria['rejeitados'] == 0
    )
    return auditoria


def promovidos(view_query):
    """Lê da definição publicada os replays já promovidos ({run: view})."""
    for linha in view_query.splitlines():
        if linha.startswith(MARCA):
            return json.loads(linha[len(MARCA):])
    # Formato anterior: um único run excluído do legado e uma única view nacional.
    runs = re.findall(r"replay_run_id\s*!=\s*'([a-z0-9][a-z0-9_-]*)'", view_query)
    views = [v for v in re.findall(rf"`({re.escape(GOLD)}\.v_energia_inmet_[a-z0-9_]+)`", view_query)
             if v != LEGADO]
    if len(runs) != 1 or len(views) != 1:
        raise RuntimeError('Não reconheci os replays promovidos na view publicada; revise antes de promover.')
    return {runs[0]: views[0]}


def montar(mapa):
    """Consulta determinística: legado sem os runs nacionais + uma view por run."""
    for run, view in mapa.items():
        validar_run(run)
        if not re.fullmatch(rf"{re.escape(GOLD)}\.v_energia_inmet_[a-z0-9_]+", view) or view == LEGADO:
            raise RuntimeError(f'View inesperada para {run}: {view}')
    runs = sorted(mapa)
    lista = ', '.join(f"'{run}'" for run in runs)
    partes = [f"SELECT * FROM `{LEGADO}` WHERE replay_run_id NOT IN ({lista})"]
    partes += [f"SELECT * FROM `{mapa[run]}`" for run in runs]
    return MARCA + json.dumps(dict(sorted(mapa.items())), separators=(',', ':')) + '\n' + \
        '\nUNION ALL BY NAME\n'.join(partes)


def promover(client, r):
    """Acumula: preserva os replays já promovidos e substitui só o run atual."""
    atual = client.get_table(PUBLICA)
    if LEGADO in atual.view_query:
        mapa = promovidos(atual.view_query)
    else:
        # Primeira promoção: guarda a definição publicada (só Nordeste) como legado.
        backup = bigquery.Table(LEGADO)
        backup.view_query = atual.view_query
        legado = client.create_table(backup, exists_ok=True)
        if legado.view_query != atual.view_query:
            raise RuntimeError(f'A definição publicada diverge da cópia em {LEGADO}')
        mapa = {}
    mapa[r['run']] = r['view']
    consulta = montar(mapa)
    if consulta == atual.view_query.strip():
        print(f"{r['run']} já está promovido; nada a alterar.")
        return
    client.query(consulta, location='US', job_config=bigquery.QueryJobConfig(dry_run=True))
    # O objeto servido preserva IAM/descrição. O etag protege contra alterações concorrentes.
    atual.view_query = consulta
    client.update_table(atual, ['view_query'])
    print(f"Promovidos: {', '.join(sorted(mapa))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifesto', type=pathlib.Path)
    parser.add_argument('--promover', action='store_true')
    args = parser.parse_args()
    manifesto = json.loads(args.manifesto.read_text(encoding='utf-8'))
    if manifesto.get('project_id') != P:
        parser.error('O manifesto não é deste projeto')
    try:
        r = recorte(manifesto)
    except (KeyError, ValueError) as erro:
        parser.error(f'Manifesto incompleto ou inválido: {erro}')
    client = bigquery.Client(project=P)
    auditoria = verificar(client, manifesto, r)
    print(json.dumps(auditoria, indent=2, ensure_ascii=False, default=str), flush=True)
    if not auditoria['aprovado']:
        raise SystemExit('Aceite nacional pendente: confira as contagens antes de publicar.')
    if args.promover:
        promover(client, r)


if __name__ == '__main__':
    main()

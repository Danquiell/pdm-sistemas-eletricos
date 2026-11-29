"""Aceite nacional no BigQuery e promoção explícita da view usada pela API."""
import argparse
import json
import pathlib

from google.cloud import bigquery

from preparar_brasil import P, RUN

GOLD = f'{P}.sistema_eletrico_gold'
SILVER = f'{P}.sistema_eletrico_silver'
BASE = f'{GOLD}.perda_diaria_usina'
PUBLICA = f'{GOLD}.v_energia_inmet_stream_diario'
LEGADO = f'{GOLD}.v_energia_inmet_stream_diario_legado_br_v1'
BR = f'{GOLD}.v_energia_inmet_brasil_v1'
VINCULOS = f'{SILVER}.usina_estacao_brasil_v1'
JANELA = "dia BETWEEN DATE '2026-08-01' AND DATE '2026-08-19'"


def consultar(client, sql):
    config = bigquery.QueryJobConfig(maximum_bytes_billed=1_000_000_000)
    return [dict(r.items()) for r in client.query(sql, job_config=config, location='US').result()]


def verificar(client, manifesto):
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
           (SELECT COUNT(*) FROM `{BASE}` WHERE {JANELA}) AS linhas_ons,
           (SELECT COUNT(*) FROM `{BR}`) AS linhas_contexto,
           (SELECT COUNT(DISTINCT TO_JSON_STRING(STRUCT(id_ons,dia))) FROM `{BR}`) AS pares_contexto,
           (SELECT ABS(SUM(mwh_perdido)-(SELECT SUM(mwh_perdido) FROM `{BR}`))
              FROM `{BASE}` WHERE {JANELA}) AS delta_mwh,
           (SELECT COUNT(DISTINCT id_ons) FROM `{BR}`) AS usinas_replay,
           (SELECT COUNT(*) FROM `{GOLD}.v_inmet_stream_horario`
              WHERE replay_run_id='{RUN}' AND DATE(instante_utc) BETWEEN '2026-08-01' AND '2026-08-20') AS eventos_canonicos,
           (SELECT COUNT(*) FROM `{SILVER}.inmet_stream_rejeitados`
              WHERE replay_run_id='{RUN}') AS rejeitados
    """)[0]
    por_uf = consultar(client, f"""
        SELECT id_estado, COUNT(*) AS dias_usina, COUNT(DISTINCT id_ons) AS usinas,
               COUNTIF(status_contexto='APTO_PARA_CONTEXTO') AS aptos,
               COUNTIF(status_contexto='PARCIAL') AS parciais,
               COUNTIF(status_contexto='AGUARDANDO_STREAM') AS aguardando,
               COUNTIF(status_contexto='SEM_VINCULO') AS sem_vinculo
        FROM `{BR}` GROUP BY 1 ORDER BY 1
    """)
    cruzamentos = consultar(client, f"""
        SELECT DISTINCT id_ons, uf_usina, codigo_estacao, uf_estacao,
                        ROUND(distancia_km,3) AS distancia_km
        FROM `{VINCULOS}`
        WHERE uf_usina!=uf_estacao AND inicio<=DATE '2026-08-19' AND fim>=DATE '2026-08-01'
        ORDER BY id_ons, codigo_estacao
    """)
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


def promover(client):
    # Guarda a definição que está publicada e mantém todos os replays antigos.
    atual = client.get_table(PUBLICA)
    if BR in atual.view_query and LEGADO in atual.view_query:
        return
    backup = bigquery.Table(LEGADO)
    backup.view_query = atual.view_query
    legado = client.create_table(backup, exists_ok=True)
    if legado.view_query != atual.view_query:
        raise RuntimeError(f'A definição publicada diverge da cópia em {LEGADO}')
    consulta = f"""
      SELECT * FROM `{LEGADO}` WHERE replay_run_id != '{RUN}'
      UNION ALL BY NAME
      SELECT * FROM `{BR}`
    """.strip()
    client.query(consulta, location='US', job_config=bigquery.QueryJobConfig(dry_run=True))
    # O objeto servido preserva IAM/descrição. O etag protege contra alterações concorrentes.
    atual.view_query = consulta
    client.update_table(atual, ['view_query'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifesto', type=pathlib.Path)
    parser.add_argument('--promover', action='store_true')
    args = parser.parse_args()
    manifesto = json.loads(args.manifesto.read_text(encoding='utf-8'))
    if manifesto['replay_run_id'] != RUN or manifesto['project_id'] != P:
        parser.error('O manifesto não corresponde ao replay nacional')
    client = bigquery.Client(project=P)
    auditoria = verificar(client, manifesto)
    print(json.dumps(auditoria, indent=2, ensure_ascii=False, default=str), flush=True)
    if not auditoria['aprovado']:
        raise SystemExit('Aceite nacional pendente: confira as contagens antes de publicar.')
    if args.promover:
        promover(client)


if __name__ == '__main__':
    main()

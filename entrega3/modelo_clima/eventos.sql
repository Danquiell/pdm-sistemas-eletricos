-- Gera os eventos da demonstração: energia e clima de cada usina, de 01 a 19/08/2026.
-- Só lê as tabelas. Cada linha do resultado é um evento em JSON, no formato que a API recebe.
-- O clima é a média das 8 estações mais próximas com pelo menos 80% das leituras do dia.
-- Quanto mais perto a estação, maior o peso (1 / distância²).
CREATE TEMP AGGREGATE FUNCTION media(valor FLOAT64, peso FLOAT64) AS (
  SUM(valor * peso) / SUM(IF(valor IS NULL, NULL, peso))
);

WITH horario AS (
  SELECT codigo_estacao, DATE(instante_utc, 'America/Sao_Paulo') AS dia,
         CBRT(AVG(POW(vento_velocidade_ms, 3))) AS vento_cubico,
         MAX(vento_velocidade_ms) AS vento_max,
         AVG(IF(EXTRACT(HOUR FROM DATETIME(instante_utc, 'America/Sao_Paulo')) BETWEEN 8 AND 16,
                vento_velocidade_ms, NULL)) AS vento_8h_16h,
         MAX(temperatura_c) AS temperatura_max
  FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.v_inmet_stream_horario`
  WHERE replay_run_id = 'brasil_202608_v1'
  GROUP BY codigo_estacao, dia
),
estacoes AS (
  SELECT d.*, h.* EXCEPT (codigo_estacao, dia), ST_GEOGPOINT(e.longitude, e.latitude) AS ponto
  FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.v_inmet_stream_diario` d
  JOIN horario h USING (codigo_estacao, dia)
  JOIN `pdm-sistema-eletrico-2026.sistema_eletrico_silver.dim_estacao_inmet_v2` e
    USING (codigo_estacao)
  WHERE d.replay_run_id = 'brasil_202608_v1'
),
usinas AS (
  SELECT g.*, ST_GEOGPOINT(l.longitude, l.latitude) AS ponto
  FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.perda_diaria_usina` g
  JOIN `pdm-sistema-eletrico-2026.sistema_eletrico_silver.dim_localizacao_usina_inmet_v2` l
    ON l.id_ons = g.id_ons AND g.dia BETWEEN l.inicio AND l.fim
  WHERE g.dia BETWEEN '2026-08-01' AND '2026-08-19'
),
proximas AS (
  SELECT u.id_ons, u.dia, e.* EXCEPT (dia, ponto),
         1 / POW(GREATEST(ST_DISTANCE(u.ponto, e.ponto) / 1000, 1), 2) AS peso
  FROM usinas u
  JOIN estacoes e ON e.dia = u.dia
  WHERE IF(u.tipo_usina = 'EOLIELETRICA',
           e.fracao_validas_vento >= 0.8,
           e.fracao_validas_radiacao_08_16 >= 0.8 AND e.fracao_validas_temperatura >= 0.8)
  QUALIFY ROW_NUMBER() OVER (PARTITION BY u.id_ons, u.dia
                             ORDER BY ST_DISTANCE(u.ponto, e.ponto), e.codigo_estacao) <= 8
),
clima AS (
  SELECT id_ons, dia, STRUCT(
    media(temperatura_media_c, peso) AS temperatura_c,
    media(vento_medio_ms, peso) AS vento_ms,
    media(radiacao_soma_observada_kj_m2, peso) AS radiacao_kj_m2,
    media(precipitacao_soma_observada_mm, peso) AS chuva_mm,
    media(vento_cubico, peso) AS vento_cubico_ms,
    media(vento_max, peso) AS vento_max_ms,
    media(vento_8h_16h, peso) AS vento_8h_16h_ms,
    media(temperatura_max, peso) AS temperatura_max_c
  ) AS medidas
  FROM proximas
  GROUP BY id_ons, dia
)
SELECT TO_JSON_STRING(STRUCT(
  u.id_ons, u.dia,
  STRUCT(u.tipo_usina, u.mwh_gerado, u.mwh_perdido, u.pct_perda, u.pct_horas_restricao,
         u.fator_capacidade, u.mw_disponibilidade_media) AS features,
  c.medidas AS clima
)) AS evento
FROM usinas u
LEFT JOIN clima c USING (id_ons, dia)
ORDER BY u.id_ons, u.dia;

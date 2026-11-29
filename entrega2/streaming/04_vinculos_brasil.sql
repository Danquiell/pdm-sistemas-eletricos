-- Distância geodésica esférica (mesma métrica da Silver v2), em toda a rede automática.
-- As datas de operação definem se a estação já existia naquele dia.
-- UF, pane e qualidade das medições não entram na ordenação.
CREATE TABLE IF NOT EXISTS `pdm-sistema-eletrico-2026.sistema_eletrico_silver.usina_estacao_brasil_v1`
CLUSTER BY id_ons, codigo_estacao AS
WITH estacoes AS (
  SELECT codigo_estacao, uf_estacao, inicio_operacao, fim_operacao,
         ST_GEOGPOINT(longitude, latitude) AS ponto
  FROM `pdm-sistema-eletrico-2026.sistema_eletrico_silver.dim_estacao_inmet_v2`
  WHERE REGEXP_CONTAINS(codigo_estacao, r'^[A-Z][0-9]{3}$')
    AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180
    AND inicio_operacao IS NOT NULL
),
mudancas AS (
  SELECT inicio_operacao AS dia FROM estacoes
  UNION DISTINCT
  SELECT DATE_ADD(fim_operacao, INTERVAL 1 DAY) FROM estacoes WHERE fim_operacao IS NOT NULL
),
localizacoes AS (
  SELECT localizacao_id,id_ons,uf_usina,tipo_usina,latitude,longitude,metodo_localizacao,fim,inicio
  FROM `pdm-sistema-eletrico-2026.sistema_eletrico_silver.dim_localizacao_usina_inmet_v2`
),
cortes AS (
  SELECT * FROM localizacoes
  UNION ALL
  SELECT l.* EXCEPT(inicio), m.dia AS inicio
  FROM localizacoes l JOIN mudancas m ON m.dia > l.inicio AND m.dia <= l.fim
),
segmentos AS (
  SELECT * EXCEPT(fim), COALESCE(
    DATE_SUB(LEAD(inicio) OVER(PARTITION BY localizacao_id ORDER BY inicio), INTERVAL 1 DAY),
    fim
  ) AS fim
  FROM cortes
),
distancias AS (
  SELECT l.*, e.codigo_estacao, e.uf_estacao,
         IF(e.codigo_estacao IS NOT NULL,
            ST_DISTANCE(ST_GEOGPOINT(l.longitude, l.latitude), e.ponto) / 1000, NULL) AS distancia_km
  FROM segmentos l
  LEFT JOIN estacoes e
    ON l.latitude BETWEEN -90 AND 90 AND l.longitude BETWEEN -180 AND 180
   AND l.inicio >= e.inicio_operacao AND (e.fim_operacao IS NULL OR l.inicio <= e.fim_operacao)
)
SELECT *, CURRENT_TIMESTAMP() AS congelado_em_utc
FROM distancias
QUALIFY ROW_NUMBER() OVER(
  PARTITION BY localizacao_id,inicio ORDER BY distancia_km IS NULL,distancia_km,codigo_estacao
) = 1;

-- Consultas da apresentação. Só leem dados. Rode um bloco por vez no BigQuery Studio.

-- [1] Mesma usina e aproveitamento parecido, com climas diferentes
SELECT dia, ROUND(vento_ms, 1) AS vento_ms, aproveitamento_real_pct AS real_pct,
       aproveitamento_esperado_pct AS modelo_pct, referencia_ons_pct AS ons_pct,
       geracao_alerta, kmeans_anomalia,
       DATETIME(processado_em, 'America/Sao_Paulo') AS processado_em
FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.v_alertas_tempo_real`
WHERE id_ons = 'CJU_BACAN' AND dia IN ('2026-08-08', '2026-08-16')
ORDER BY dia;

-- [2] Usinas marcadas em 01/08 por um dos dois modelos
-- O apoio do ONS só vale para o alerta de geração
SELECT nom_usina, id_estado, geracao_alerta, kmeans_anomalia,
       IF(geracao_alerta, apoio_ons, NULL) AS apoio_ons,
       aproveitamento_real_pct AS real_pct, aproveitamento_esperado_pct AS modelo_pct,
       referencia_ons_pct AS ons_pct,
       DATETIME(processado_em, 'America/Sao_Paulo') AS processado_em
FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.v_alertas_tempo_real`
WHERE dia = '2026-08-01' AND (geracao_alerta OR kmeans_anomalia)
ORDER BY geracao_alerta DESC, apoio_ons DESC;

-- [3] Eventos, erros e tempos dos últimos 30 minutos
SELECT COUNT(*) AS eventos, COUNTIF(erro IS NOT NULL) AS erros,
       ROUND(APPROX_QUANTILES(tempo_api_ms, 100)[OFFSET(50)], 1) AS api_mediana_ms,
       ROUND(APPROX_QUANTILES(tempo_api_ms, 100)[OFFSET(95)], 1) AS api_p95_ms,
       ROUND(APPROX_QUANTILES(TIMESTAMP_DIFF(processado_em, publicado_em, MILLISECOND),
                              100)[OFFSET(50)] / 1000, 2) AS fluxo_mediana_s
FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.alertas_tempo_real`
WHERE processado_em > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 MINUTE);

-- [4] Mensagens que a API não avaliou
SELECT evento, erro, DATETIME(processado_em, 'America/Sao_Paulo') AS processado_em
FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.alertas_tempo_real`
WHERE erro IS NOT NULL
ORDER BY processado_em DESC
LIMIT 5;

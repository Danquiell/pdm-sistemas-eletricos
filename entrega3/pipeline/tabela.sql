-- Resultado do pipeline em tempo real (camada Gold). Pode rodar mais de uma vez.
CREATE TABLE IF NOT EXISTS `pdm-sistema-eletrico-2026.sistema_eletrico_gold.alertas_tempo_real` (
  id_ons STRING,
  dia DATE,
  vento_ms FLOAT64,
  kmeans_anomalia BOOL,
  kmeans_distancia FLOAT64,
  geracao_status STRING,
  geracao_alerta BOOL,
  aproveitamento_real_pct FLOAT64,
  aproveitamento_esperado_pct FLOAT64,
  pontuacao FLOAT64,
  evento STRING OPTIONS (description = 'Evento recebido do Pub/Sub, sem alteração'),
  erro STRING OPTIONS (description = 'Preenchido quando a API não avaliou o evento'),
  tempo_api_ms FLOAT64,
  publicado_em TIMESTAMP,
  processado_em TIMESTAMP
)
PARTITION BY DATE(processado_em);

-- Última resposta de cada usina e dia, com os dados da Gold e a geração de referência do ONS.
-- Assim, um evento enviado duas vezes aparece uma vez só. O apoio do ONS aparece quando a
-- energia gerada mais a perdida fica pelo menos 20% abaixo da referência (valor arbitrário).
CREATE OR REPLACE VIEW `pdm-sistema-eletrico-2026.sistema_eletrico_gold.v_alertas_tempo_real` AS
WITH referencia AS (
  SELECT id_ons, DATE(din_instante) AS dia, SUM(val_geracaoreferencia) / 2 AS mwh_referencia
  FROM `pdm-sistema-eletrico-2026.sistema_eletrico_silver.restricao_coff`
  GROUP BY id_ons, dia
)
SELECT a.* EXCEPT (evento, erro), g.nom_usina, g.id_estado, g.tipo_usina,
       g.mwh_gerado, g.mwh_perdido, g.razao_dominante,
       ROUND(100 * SAFE_DIVIDE(r.mwh_referencia, 24 * g.mw_disponibilidade_media), 1) AS referencia_ons_pct,
       r.mwh_referencia > 0 AND g.mwh_gerado + g.mwh_perdido <= 0.8 * r.mwh_referencia AS apoio_ons
FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.alertas_tempo_real` a
JOIN `pdm-sistema-eletrico-2026.sistema_eletrico_gold.perda_diaria_usina` g USING (id_ons, dia)
LEFT JOIN referencia r USING (id_ons, dia)
WHERE a.erro IS NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY id_ons, dia ORDER BY a.processado_em DESC) = 1;

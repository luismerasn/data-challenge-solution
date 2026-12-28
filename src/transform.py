"""
Transformaciones SQL para la arquitectura Medallón:
Bronze -> Silver (Deduplicación, SCD2, Normalización)
Silver -> Gold (Modelo en estrella + V_SALES_LINES)
"""
from src.snowflake_client import get_connection

def run_transformations():
    """Ejecuta los MERGEs e inserciones de Bronze a Silver y de Silver a Gold."""
    conn = get_connection()
    try:
        cursor = conn.cursor()
        print("Transformando datos: BRONZE -> SILVER...")

        # 1. Transformación SILVER.STORES_HIST (SCD Tipo 2)
        sql_stores_scd2 = """
        MERGE INTO SILVER.STORES_HIST target
        USING (
            WITH distinct_stores AS (
                SELECT
                    raw_data:store_code::string AS store_code,
                    raw_data:name::string AS name,
                    raw_data:country_code::string AS country_code,
                    raw_data:city::string AS city,
                    raw_data:currency::string AS currency,
                    raw_data:timezone::string AS timezone,
                    raw_data:pos_system::string AS pos_system,
                    raw_data:region::string AS region,
                    raw_data:format::string AS format,
                    raw_data:opened_on::date AS opened_on,
                    MIN(snapshot_date) AS valid_from
                FROM BRONZE.STORES_SNAPSHOT
                WHERE raw_data:store_code IS NOT NULL
                GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
            ),
            scd2 AS (
                SELECT
                    store_code, name, country_code, city, currency, timezone, pos_system, region, format, opened_on,
                    valid_from,
                    DATEADD(day, -1, LEAD(valid_from) OVER (PARTITION BY store_code ORDER BY valid_from)) AS valid_to,
                    CASE WHEN LEAD(valid_from) OVER (PARTITION BY store_code ORDER BY valid_from) IS NULL THEN TRUE ELSE FALSE END AS is_current
                FROM distinct_stores
            )
            SELECT * FROM scd2
        ) src
        ON target.store_code = src.store_code AND target.valid_from = src.valid_from
        WHEN MATCHED THEN UPDATE SET
            target.name = src.name,
            target.country_code = src.country_code,
            target.city = src.city,
            target.currency = src.currency,
            target.timezone = src.timezone,
            target.pos_system = src.pos_system,
            target.region = src.region,
            target.format = src.format,
            target.opened_on = src.opened_on,
            target.valid_to = src.valid_to,
            target.is_current = src.is_current
        WHEN NOT MATCHED THEN INSERT (
            store_code, name, country_code, city, currency, timezone, pos_system, region, format, opened_on, valid_from, valid_to, is_current
        ) VALUES (
            src.store_code, src.name, src.country_code, src.city, src.currency, src.timezone, src.pos_system, src.region, src.format, src.opened_on, src.valid_from, src.valid_to, src.is_current
        );
        """
        cursor.execute(sql_stores_scd2)

        # 2. Transformación SILVER.PRODUCTS_HIST (SCD Tipo 2)
        sql_products_scd2 = """
        MERGE INTO SILVER.PRODUCTS_HIST target
        USING (
            WITH raw_products AS (
                SELECT
                    COALESCE(raw_data:sku::string, raw_data:after:sku::string) AS sku,
                    COALESCE(raw_data:model_code::string, raw_data:after:model_code::string) AS model_code,
                    COALESCE(raw_data:model_name::string, raw_data:after:model_name::string) AS model_name,
                    COALESCE(raw_data:family::string, raw_data:after:family::string) AS family,
                    COALESCE(raw_data:color_name::string, raw_data:after:color_name::string) AS color,
                    COALESCE(raw_data:size::string, raw_data:after:size::string) AS size,
                    COALESCE(raw_data:list_price_eur::number(18, 4), raw_data:after:list_price_eur::number(18, 4)) AS list_price_eur,
                    COALESCE(raw_data:changed_at::timestamp_ntz, raw_data:updated_at::timestamp_ntz, CURRENT_TIMESTAMP()) AS updated_at,
                    TO_DATE(COALESCE(raw_data:changed_at::timestamp_ntz, raw_data:updated_at::timestamp_ntz, CURRENT_TIMESTAMP())) AS valid_from
                FROM BRONZE.KAFKA_CATALOG_PRODUCTS
                WHERE COALESCE(raw_data:sku::string, raw_data:after:sku::string) IS NOT NULL
            ),
            distinct_products AS (
                SELECT
                    sku, model_code, model_name, family, color, size, list_price_eur, valid_from, MAX(updated_at) AS updated_at
                FROM raw_products
                GROUP BY 1, 2, 3, 4, 5, 6, 7, 8
            ),
            scd2 AS (
                SELECT
                    sku, model_code, model_name, family, color, size, list_price_eur, updated_at,
                    valid_from,
                    DATEADD(day, -1, LEAD(valid_from) OVER (PARTITION BY sku ORDER BY valid_from)) AS valid_to,
                    CASE WHEN LEAD(valid_from) OVER (PARTITION BY sku ORDER BY valid_from) IS NULL THEN TRUE ELSE FALSE END AS is_current
                FROM distinct_products
            )
            SELECT * FROM scd2
        ) src
        ON target.sku = src.sku AND target.valid_from = src.valid_from
        WHEN MATCHED THEN UPDATE SET
            target.model_code = src.model_code,
            target.model_name = src.model_name,
            target.family = src.family,
            target.color = src.color,
            target.size = src.size,
            target.list_price_eur = src.list_price_eur,
            target.updated_at = src.updated_at,
            target.valid_to = src.valid_to,
            target.is_current = src.is_current
        WHEN NOT MATCHED THEN INSERT (
            sku, model_code, model_name, family, color, size, list_price_eur, updated_at, valid_from, valid_to, is_current
        ) VALUES (
            src.sku, src.model_code, src.model_name, src.family, src.color, src.size, src.list_price_eur, src.updated_at, src.valid_from, src.valid_to, src.is_current
        );
        """
        cursor.execute(sql_products_scd2)

        # 3. Transformación SILVER.FX_RATES
        sql_fx = """
        MERGE INTO SILVER.FX_RATES target
        USING (
            WITH fx_flattened AS (
                SELECT
                    raw_data:date::date AS rate_date,
                    f.key::string AS currency,
                    f.value::number(18, 6) AS rate_to_eur
                FROM BRONZE.FX_RATES,
                     LATERAL FLATTEN(input => raw_data:rates) f

                UNION ALL

                SELECT DISTINCT
                    raw_data:date::date AS rate_date,
                    'EUR' AS currency,
                    1.0::number(18, 6) AS rate_to_eur
                FROM BRONZE.FX_RATES
            )
            SELECT rate_date, currency, rate_to_eur
            FROM fx_flattened
            WHERE rate_date IS NOT NULL AND currency IS NOT NULL
            QUALIFY ROW_NUMBER() OVER (PARTITION BY rate_date, currency ORDER BY rate_date) = 1
        ) src
        ON target.rate_date = src.rate_date AND target.currency = src.currency
        WHEN MATCHED THEN UPDATE SET target.rate_to_eur = src.rate_to_eur
        WHEN NOT MATCHED THEN INSERT (rate_date, currency, rate_to_eur) VALUES (src.rate_date, src.currency, src.rate_to_eur);
        """
        cursor.execute(sql_fx)

        # 4. Transformación SILVER.TICKETS (Deduplicación & Limpieza)
        sql_tickets = """
        MERGE INTO SILVER.TICKETS target
        USING (
            WITH raw_all AS (
                SELECT
                    raw_data:ticket_id::string AS ticket_id,
                    line.value:line_no::int AS line_no,
                    COALESCE(raw_data:version::int, 1) AS ticket_version,
                    UPPER(COALESCE(raw_data:ticket_type::string, 'SALE')) AS raw_line_type,
                    raw_data:ts::timestamp_ntz AS event_ts,
                    raw_data:store_code::string AS store_code,
                    line.value:sku::string AS sku,
                    line.value:qty::int AS raw_qty,
                    line.value:net_amount::number(18, 4) AS raw_net_amount,
                    raw_data:currency::string AS currency,
                    COALESCE(UPPER(raw_data:channel::string), 'STORE') AS channel,
                    'pos-a' AS source_system
                FROM BRONZE.KAFKA_POS_A_TICKETS,
                     LATERAL FLATTEN(input => raw_data:lines) line
                WHERE raw_data:ticket_id IS NOT NULL
                  AND COALESCE(line.value:qty::int, 0) != 0

                UNION ALL

                SELECT
                    raw_data:ticket_id::string AS ticket_id,
                    raw_data:line_no::int AS line_no,
                    1 AS ticket_version,
                    CASE WHEN raw_data:qty::int < 0 OR raw_data:net_amount::number(18,4) < 0 THEN 'RETURN' ELSE 'SALE' END AS raw_line_type,
                    TO_TIMESTAMP_NTZ(raw_data:local_datetime::string) AS event_ts,
                    raw_data:store_code::string AS store_code,
                    raw_data:sku::string AS sku,
                    raw_data:qty::int AS raw_qty,
                    LEAST(
                        ABS(raw_data:net_amount::number(18, 4)),
                        COALESCE(ABS(raw_data:gross_amount::number(18, 4)), ABS(raw_data:net_amount::number(18, 4)))
                    ) AS raw_net_amount,
                    raw_data:currency::string AS currency,
                    'STORE' AS channel,
                    'pos-b' AS source_system
                FROM BRONZE.POS_B_EXPORTS
                WHERE raw_data:ticket_id IS NOT NULL
                  AND COALESCE(raw_data:qty::int, 0) != 0
            ),
            deduped AS (
                SELECT
                    r.ticket_id,
                    r.line_no,
                    CASE WHEN r.raw_qty < 0 OR r.raw_line_type = 'RETURN' THEN 'RETURN' ELSE 'SALE' END AS line_type,
                    r.event_ts,
                    CASE
                        WHEN r.source_system = 'pos-b' THEN TO_DATE(r.event_ts)
                        ELSE COALESCE(
                            TO_DATE(CONVERT_TIMEZONE('UTC', COALESCE(s.timezone, 'Europe/Madrid'), r.event_ts)),
                            TO_DATE(r.event_ts)
                        )
                    END AS business_date,
                    r.store_code,
                    r.sku,
                    ABS(r.raw_qty) AS quantity,
                    ABS(r.raw_net_amount) AS net_amount_local,
                    r.currency,
                    r.channel,
                    r.source_system
                FROM raw_all r
                INNER JOIN SILVER.STORES_HIST s
                    ON r.store_code = s.store_code AND s.is_current = TRUE
                QUALIFY ROW_NUMBER() OVER (
                    PARTITION BY r.ticket_id, r.line_no
                    ORDER BY r.ticket_version DESC, r.event_ts DESC
                ) = 1
            )
            SELECT * FROM deduped
        ) src
        ON target.ticket_id = src.ticket_id AND target.line_no = src.line_no
        WHEN MATCHED THEN UPDATE SET
            target.line_type = src.line_type,
            target.event_ts = src.event_ts,
            target.business_date = src.business_date,
            target.store_code = src.store_code,
            target.sku = src.sku,
            target.quantity = src.quantity,
            target.net_amount_local = src.net_amount_local,
            target.currency = src.currency,
            target.channel = src.channel,
            target.source_system = src.source_system
        WHEN NOT MATCHED THEN INSERT (
            ticket_id, line_no, line_type, event_ts, business_date, store_code, sku, quantity, net_amount_local, currency, channel, source_system
        ) VALUES (
            src.ticket_id, src.line_no, src.line_type, src.event_ts, src.business_date, src.store_code, src.sku, src.quantity, src.net_amount_local, src.currency, src.channel, src.source_system
        );
        """
        cursor.execute(sql_tickets)

        print("Transformando datos: SILVER -> GOLD...")

        # 5. Transformación GOLD.DIM_STORE
        sql_dim_store = """
        MERGE INTO GOLD.DIM_STORE target
        USING (
            SELECT store_code, name, country_code, city, currency, timezone, pos_system, region, format, opened_on
            FROM SILVER.STORES_HIST
            WHERE is_current = TRUE
        ) src
        ON target.store_code = src.store_code
        WHEN MATCHED THEN UPDATE SET
            target.name = src.name,
            target.country_code = src.country_code,
            target.city = src.city,
            target.currency = src.currency,
            target.timezone = src.timezone,
            target.pos_system = src.pos_system,
            target.region = src.region,
            target.format = src.format,
            target.opened_on = src.opened_on
        WHEN NOT MATCHED THEN INSERT (
            store_code, name, country_code, city, currency, timezone, pos_system, region, format, opened_on
        ) VALUES (
            src.store_code, src.name, src.country_code, src.city, src.currency, src.timezone, src.pos_system, src.region, src.format, src.opened_on
        );
        """
        cursor.execute(sql_dim_store)

        # 6. Transformación GOLD.DIM_PRODUCT
        sql_dim_product = """
        MERGE INTO GOLD.DIM_PRODUCT target
        USING (
            SELECT sku, model_code, model_name, family, color, size, list_price_eur
            FROM SILVER.PRODUCTS_HIST
            WHERE is_current = TRUE
        ) src
        ON target.sku = src.sku
        WHEN MATCHED THEN UPDATE SET
            target.model_code = src.model_code,
            target.model_name = src.model_name,
            target.family = src.family,
            target.color = src.color,
            target.size = src.size,
            target.list_price_eur = src.list_price_eur
        WHEN NOT MATCHED THEN INSERT (
            sku, model_code, model_name, family, color, size, list_price_eur
        ) VALUES (
            src.sku, src.model_code, src.model_name, src.family, src.color, src.size, src.list_price_eur
        );
        """
        cursor.execute(sql_dim_product)

        # 7. Transformación GOLD.DIM_FX_RATE
        sql_dim_fx = """
        MERGE INTO GOLD.DIM_FX_RATE target
        USING (
            SELECT rate_date, currency, rate_to_eur
            FROM SILVER.FX_RATES
        ) src
        ON target.rate_date = src.rate_date AND target.currency = src.currency
        WHEN MATCHED THEN UPDATE SET target.rate_to_eur = src.rate_to_eur
        WHEN NOT MATCHED THEN INSERT (rate_date, currency, rate_to_eur) VALUES (src.rate_date, src.currency, src.rate_to_eur);
        """
        cursor.execute(sql_dim_fx)

        # 8. Transformación GOLD.FACT_SALES_LINES
        sql_fact_sales = """
        MERGE INTO GOLD.FACT_SALES_LINES target
        USING (
            SELECT
                t.ticket_id,
                t.line_no,
                t.line_type,
                t.business_date,
                t.store_code,
                COALESCE(s.region, ds.region, 'UNKNOWN') AS region,
                t.sku,
                COALESCE(p.family, dp.family, 'UNKNOWN') AS family,
                COALESCE(p.list_price_eur, dp.list_price_eur, 0) AS list_price_eur,
                t.channel,
                t.quantity,
                t.net_amount_local,
                t.currency,
                ROUND(
                    CASE
                        WHEN t.currency = 'EUR' THEN t.net_amount_local
                        WHEN fx.rate_to_eur IS NOT NULL AND fx.rate_to_eur > 0 THEN t.net_amount_local / fx.rate_to_eur
                        ELSE t.net_amount_local
                    END, 4
                ) AS net_amount_eur
            FROM SILVER.TICKETS t
            LEFT JOIN SILVER.STORES_HIST s
                ON t.store_code = s.store_code
               AND t.business_date >= s.valid_from
               AND (s.valid_to IS NULL OR t.business_date <= s.valid_to)
            LEFT JOIN GOLD.DIM_STORE ds
                ON t.store_code = ds.store_code
            LEFT JOIN SILVER.PRODUCTS_HIST p
                ON t.sku = p.sku
               AND t.business_date >= p.valid_from
               AND (p.valid_to IS NULL OR t.business_date <= p.valid_to)
            LEFT JOIN GOLD.DIM_PRODUCT dp
                ON t.sku = dp.sku
            LEFT JOIN SILVER.FX_RATES fx
                ON t.currency = fx.currency
               AND fx.rate_date <= t.business_date
            QUALIFY ROW_NUMBER() OVER (
                PARTITION BY t.ticket_id, t.line_no
                ORDER BY t.event_ts DESC, fx.rate_date DESC NULLS LAST
            ) = 1
        ) src
        ON target.ticket_id = src.ticket_id AND target.line_no = src.line_no
        WHEN MATCHED THEN UPDATE SET
            target.line_type = src.line_type,
            target.business_date = src.business_date,
            target.store_code = src.store_code,
            target.region = src.region,
            target.sku = src.sku,
            target.family = src.family,
            target.list_price_eur = src.list_price_eur,
            target.channel = src.channel,
            target.quantity = src.quantity,
            target.net_amount_local = src.net_amount_local,
            target.currency = src.currency,
            target.net_amount_eur = src.net_amount_eur
        WHEN NOT MATCHED THEN INSERT (
            ticket_id, line_no, line_type, business_date, store_code, region, sku, family, list_price_eur, channel, quantity, net_amount_local, currency, net_amount_eur
        ) VALUES (
            src.ticket_id, src.line_no, src.line_type, src.business_date, src.store_code, src.region, src.sku, src.family, src.list_price_eur, src.channel, src.quantity, src.net_amount_local, src.currency, src.net_amount_eur
        );
        """
        cursor.execute(sql_fact_sales)

        print("Transformacion completada con exito.")
    finally:
        conn.close()

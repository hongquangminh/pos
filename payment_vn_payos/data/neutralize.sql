-- disable PayOS payment provider
UPDATE payment_provider
   SET payos_client_id = NULL,
       payos_api_key = NULL,
       payos_checksum_key = NULL;

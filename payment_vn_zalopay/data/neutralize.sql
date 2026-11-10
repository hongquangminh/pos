-- disable ZaloPay payment provider
UPDATE payment_provider
   SET zalopay_app_id = NULL,
       zalopay_key1 = NULL,
       zalopay_key2 = NULL,
       zalopay_api_url = NULL;

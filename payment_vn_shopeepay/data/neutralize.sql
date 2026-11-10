-- disable ShopeePay payment provider
UPDATE payment_provider
   SET shopeepay_client_id = NULL,
       shopeepay_secret_key = NULL,
       shopeepay_merchant_ext_id = NULL,
       shopeepay_store_ext_id = NULL,
       shopeepay_api_url = NULL;

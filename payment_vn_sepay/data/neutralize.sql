-- disable SePay payment provider
UPDATE payment_provider
   SET sepay_webhook_key = NULL,
       sepay_api_token = NULL;

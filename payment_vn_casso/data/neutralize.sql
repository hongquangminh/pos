-- disable Casso payment provider
UPDATE payment_provider
   SET casso_webhook_secret = NULL,
       casso_api_key = NULL;

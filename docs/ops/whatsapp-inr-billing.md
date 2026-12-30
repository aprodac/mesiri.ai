# Move WhatsApp billing to INR (INF-10)

**By 31 Dec 2026.** Meta says WhatsApp accounts billed in India that are not on INR stop delivering from 1 Jan 2027.
Someone with admin access to Mesiri's Meta business does this; no code or deploy is part of it. Steps are from Meta's page, read
30 Dec 2026: https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing/change-billing-currency

## First: is it needed?

Open Meta Business Manager, then Billing, and look at the WhatsApp account's currency. If it says **INR**, stop: mark
INF-10 done.

## If it is not INR

You need a token with `whatsapp_business_management` and `whatsapp_business_messaging`. Accounts on Coexistence are
not eligible for this route: ask Meta support.

1. `POST /<WABA_ID>/set_payment_method_migration_intent` with `{"currency": "INR"}`. Keep the `migration_id` it returns.
2. `GET /<MIGRATION_ID>` until it says `READY_TO_COMPLETE`.
3. On the **new** account in Business Manager: check the templates, flows, apps and people came over, then **add the
   credit card by hand**. It cannot be completed without one.
4. `POST /<MIGRATION_ID>/resume_migration`. Read `status`: it must say `COMPLETED`. A 200 answer can still say
   `FAILED_TO_COMPLETE`.
5. `POST /<NEW_WABA_ID>/subscribed_apps` so Mesiri keeps getting messages, then send the bot a message and check it answers.

## What changes

- **Same:** the phone number and its phone number ID.
- **New:** the WhatsApp account ID and every template ID. A search of the repository on 30 Dec found the account ID only
  in test data and one smoke script, not in running code. The production environment's own settings were not checked.

# Cloud Run Deployment

## Build and push

```bash
gcloud builds submit --tag gcr.io/<PROJECT_ID>/applicationbot-api ./backend
```

## Deploy

```bash
gcloud run deploy applicationbot-api \
  --image gcr.io/<PROJECT_ID>/applicationbot-api \
  --platform managed \
  --region europe-west1 \
  --allow-unauthenticated \
  --set-env-vars APP_ENV=production,FIREBASE_PROJECT_ID=<PROJECT_ID>
```

## Secret for API key

Use Secret Manager and inject `BACKEND_API_KEY` as env var.

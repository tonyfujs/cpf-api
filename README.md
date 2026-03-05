# Set up API and run locally
## 1. Create and activate the uv venv
`uv venv .venv`
`.venv\Scripts\activate`

## 2. Install dependencies
`uv pip install -r requirements.txt`

## 3. Run locally
`uvicorn main:app --reload`  

→ [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)  (interactive Swagger UI)

# Deploy to PositConnect
```
uv pip install rsconnect-python

rsconnect deploy fastapi \
  --server https://<your-connect-url> \
  --api-key <your-api-key> \
  --entrypoint main:app \
  .
```
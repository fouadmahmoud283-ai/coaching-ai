FastAPI backend for Online Coaching

Endpoints:
- `GET /v1/health` - health check
- `POST /v1/chat` - accepts JSON { message, profile } and returns { response }

Environment variables:
- `OPENAI_API_KEY` - API key for LLM provider (Gemini/OpenAI compatible)
- `MODEL_NAME` - model to use (defaults to `gemini-2.5-flash`)

Gemini / LangChain integration:
- To use Google Gemini (recommended), set `USE_GEMINI=true` and provide `GEMINI_API_KEY` (or configure `GOOGLE_APPLICATION_CREDENTIALS` as appropriate). The backend will attempt to use the `google.generativeai` client when available.
- Alternatively you can provide a `GEMINI_ENDPOINT` and `GEMINI_API_KEY` for an HTTP endpoint.

Run locally:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Configure the frontend `VITE_API_URL` to `http://localhost:8000`.

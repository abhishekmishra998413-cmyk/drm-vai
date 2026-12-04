# DRM VAI — Working MVP foundation

This repository is the first runnable milestone of DRM VAI: a responsive academic AI workspace with Supabase authentication, per-user chat persistence, and a FastAPI AI gateway supporting OpenAI, Gemini, and Anthropic.

## What works in this milestone
- Email/password sign-up, sign-in, sign-out, and session restoration through Supabase Auth.
- User-isolated conversations and messages through PostgreSQL Row Level Security (RLS).
- Create/open conversations and save user/assistant messages.
- AI chat through a Python FastAPI backend (`POST /api/chat`) and dynamic configured-model discovery (`GET /api/models`).
- Provider/model selection (OpenAI, Gemini, Anthropic), configured server-side.
- Responsive dark interface.

## What is not implemented yet
Syllabus parsing, YouTube lecture discovery, notes generation, PYQ ingestion/statistical analysis, and practice-paper generation are later milestones. This MVP does not pretend those features are already working.

## Requirements
- Node.js 20+
- Python 3.11+ (tested with Python 3.14)
- A Supabase project
- At least one AI provider API key (never put it in frontend code)

## 1. Configure Supabase
1. Create a hosted Supabase project.
2. In **Authentication → Providers**, enable **Email**.
3. In **Authentication → URL Configuration**, set **Site URL** to your live Vercel URL (e.g. `https://your-app.vercel.app`) and add any local/preview redirect URLs if needed.
4. In **SQL Editor**, run `supabase/migrations/001_initial_schema.sql`.
5. Copy the Project URL and anon/publishable key from **Project Settings → API**.

## 2. Cloud Deployment Architecture (Live Website)

### Backend (FastAPI on Render, Railway, or Docker host)
Deploy `backend/` as a web service (via `render.yaml`, `backend/Dockerfile`, or `backend/Procfile`) and configure these environment variables in your host's secret settings:
- `SUPABASE_URL` — your hosted Supabase project URL
- `SUPABASE_ANON_KEY` — your hosted Supabase anon key
- `CORS_ORIGINS` — exact Vercel frontend origin(s), comma-separated (e.g. `https://your-app.vercel.app`)
- At least one provider key:
  - `OPENAI_API_KEY`
  - `GEMINI_API_KEY`
  - `ANTHROPIC_API_KEY`

Health check endpoint: `GET /health`

### Frontend (Next.js on Vercel)
1. Import the repository in Vercel with **Root Directory** set to `frontend`.
2. Set these Environment Variables in Vercel Project Settings:
   - `NEXT_PUBLIC_SUPABASE_URL` — your hosted Supabase project URL
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY` — your hosted Supabase anon key
   - `NEXT_PUBLIC_API_BASE_URL` — your live backend URL (e.g. `https://drm-vai-api.onrender.com`)
3. Deploy.

## 3. Local Development & Testing

### Frontend
```bash
cd frontend
cp .env.example .env.local
npm install
npm run lint
npm run build
npm run dev
```

### Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
pytest -v
uvicorn app.main:app --reload --port 8000
```

## 4. Model names & Security
- The backend accepts only models in `backend/app/config.py` (`MODEL_CATALOG`) whose provider key is configured in backend environment variables.
- Keep provider API keys only in backend secret settings or `backend/.env` (never in frontend code or git).
- The backend validates the Supabase access token via Supabase Auth's `/auth/v1/user` endpoint before listing models or processing chat.
- Database RLS policies restrict profiles, conversations, and messages to their owner.

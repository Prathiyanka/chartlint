# Deploying ChartLint

The web app is a static site, and the API is a small Docker service. This guide puts the
web app on **Vercel** and the API on **Render**, both on free plans. It takes about 15
minutes. Nothing here is automated, and no accounts are created for you.

```
Browser ──► Vercel (static web app, VITE_API_URL baked in)
   └──────► Render (Docker: FastAPI + uvicorn) ── CORS allows only the Vercel URL
```

## Why these hosts

| Need | Choice | Why |
|---|---|---|
| Web app | **Vercel** | It's a static Vite build, so any static host works. Vercel detects Vite, builds on every push, and gives each pull request a preview URL. |
| API | **Render** | It builds straight from `api/Dockerfile`, reads the `render.yaml` blueprint in this repo, has a free plan, and gives you HTTPS automatically. |

**The trade-off with Render's free plan is cold starts.** A free web service sleeps after
a period without traffic (15 minutes at the time of writing). The next request waits while
it starts again, which can take up to a minute. ChartLint softens this in two ways:

* The web app pings `/health` as soon as the page loads, so the server is usually awake
  by the time someone clicks a chart.
* If a request still takes more than 4 seconds, the app says *"Waking up the server…"*
  instead of spinning silently.

The API itself starts in about a second (imports plus rule discovery), so nearly all of
the wait is the host starting the container.

**Alternatives, if the cold start bothers you:**
* **Google Cloud Run** also scales to zero, but restarts in a few seconds rather than up
  to a minute, and its free monthly allowance easily covers a portfolio demo. It needs a
  Google Cloud billing account with a card on file. The same Dockerfile works there
  unchanged (`gcloud run deploy --source .` with `--set-env-vars`).
* **Hugging Face Spaces** (Docker Spaces) is free and runs this Dockerfile, but it's aimed
  at ML demos, and its sleep and wake behavior is slower than Render's.

Free-plan terms change, so check each host's pricing page before you rely on them.

## 0. Before you start

* Push `main` to GitHub, and check that CI is green.
* Optional, but a good idea: test the API image locally (you need Docker):

  ```bash
  docker build -f api/Dockerfile -t chartlint-api .
  docker run --rm -p 8000:8000 -e CHARTLINT_CORS_ORIGINS=http://localhost:5173 chartlint-api
  curl http://localhost:8000/health     # {"status":"ok","version":"0.1.0"}
  ```

## 1. Deploy the API to Render

> **Live instance:** the API runs at `https://chartlint-api.onrender.com` and the web app
> at `https://chartlint.vercel.app`. Both deploy automatically on every push to `main`.
> Each host's GitHub app is installed with access to **only** the chartlint repository
> (GitHub → Settings → Applications → Installed GitHub Apps). Vercel was set up with the
> CLI from the repo root (`vercel project create chartlint`, `vercel link`, `vercel project
> update chartlint --root-directory web --framework vite`, `vercel env add VITE_API_URL
> production`, `vercel deploy --prod`, then `vercel git connect`); `.vercelignore` keeps
> the Python side out of CLI uploads. On Render, if you change the service's source in
> **Settings → Source**, choose the **Docker** runtime: the dialog defaults to Python and
> would replace the Dockerfile build.

1. Sign in at [render.com](https://render.com) with GitHub, and allow it to read the
   `chartlint` repository.
2. Choose **New → Blueprint**, pick the repository, and Render finds `render.yaml`. It
   describes one free Docker web service, `chartlint-api`, built from `api/Dockerfile`
   with the repository root as the build context. Its health check is `/health`.
3. Render asks for `CHARTLINT_CORS_ORIGINS`, because the blueprint marks it
   `sync: false`. You don't know the Vercel URL yet, so enter
   `http://localhost:5173` for now. You'll change it in step 3.
4. Click **Apply**. The first build takes a few minutes. When it's live, copy the
   service URL, e.g. `https://chartlint-api.onrender.com`.
5. Check it: `curl https://chartlint-api.onrender.com/health` should return
   `{"status":"ok",...}`.

**API settings** (environment variables, read at startup; bad values stop the service
from starting, with a clear error in the logs):

| Variable | Default | Meaning |
|---|---|---|
| `CHARTLINT_CORS_ORIGINS` | `http://localhost:5173` | Comma-separated origins allowed to call the API from a browser. Full origins only (`https://…`), never `*`. |
| `CHARTLINT_MAX_BODY_BYTES` | `5000000` | Largest request body. Bigger requests get a `413` before any JSON is parsed. |
| `CHARTLINT_DOCS` | `true` (`false` in the Docker image) | Whether `/docs`, `/redoc` and `/openapi.json` are served. |
| `PORT` | `8000` | Set by the host. |

## 2. Deploy the web app to Vercel

1. Sign in at [vercel.com](https://vercel.com) with GitHub, then choose **Add New →
   Project** and import `chartlint`.
2. Set **Root Directory** to `web`. Vercel reads `web/vercel.json`, which installs the
   npm workspace from the repository root (`cd .. && npm ci`), runs `npm run build`, and
   serves `dist/`. Keep the setting **Include files outside the root directory** on (the
   default), because the install uses the root lockfile.
3. Under **Environment Variables**, add `VITE_API_URL` = your Render URL from step 1,
   without a trailing slash. Vite bakes it into the bundle **at build time**, so if you
   change it later, redeploy.
4. Click **Deploy**, and copy the production URL, e.g. `https://chartlint.vercel.app`.

## 3. Let the web app call the API

1. In Render, open `chartlint-api` → **Environment**, and set `CHARTLINT_CORS_ORIGINS`
   to the Vercel production URL, e.g. `https://chartlint.vercel.app`. To also allow a
   custom domain, comma-separate the two.
2. Save. Render restarts the service with the new setting.

Preview deployments get their own URLs, which aren't in the list, so their API calls are
blocked by CORS. That's deliberate. Add a specific preview URL if you need to test one.

## 4. Check it end to end

1. Open the Vercel URL in a private window, and wait until the Render service has been
   idle long enough to sleep (or check it right after a fresh deploy).
2. Click **Revenue grew 7%** in the gallery. If the server was asleep, you'll see
   *"Waking up the server…"*, and then the analysis.
3. Drag the slider, click the issue to highlight it, and move **Y-axis starts at**.
4. If something fails, open the browser console:
   * **CORS error:** `CHARTLINT_CORS_ORIGINS` doesn't exactly match the site's origin
     (scheme, host, no trailing path).
   * **Requests going to `/api/...` on Vercel:** `VITE_API_URL` wasn't set when the site
     was built. Set it, then redeploy.
   * **`413`:** the pasted spec is over `CHARTLINT_MAX_BODY_BYTES`.

## 5. Finish up

* Put the live URL in the README's **Live demo** section (it has a placeholder).
* Both hosts redeploy on every push to `main`. Render redeploys the API (`autoDeploy:
  true` in `render.yaml`), and Vercel redeploys the web app.

<p align="center">
  <img src=".github/assets/logo.png" alt="OpenNotebookLM logo" width="112" height="112">
</p>

<h1 align="center">OpenNotebookLM</h1>

<p align="center">
  <b>A self-hosted alternative to Google NotebookLM.</b><br>
  Ask questions about your sources, check the cited passages, and turn your findings<br>
  into notes, reports, mind maps, audio overviews, or slides.
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-orange.svg" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/backend-FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI backend">
  <img src="https://img.shields.io/badge/frontend-Next.js-000000?logo=nextdotjs&logoColor=white" alt="Next.js frontend">
  <img src="https://img.shields.io/badge/storage-SQLite-003B57?logo=sqlite&logoColor=white" alt="SQLite storage">
  <img src="https://img.shields.io/badge/deploy-Docker_Compose-2496ED?logo=docker&logoColor=white" alt="Docker Compose deployment">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#demo">Demo</a> ·
  <a href="#features">Features</a> ·
  <a href="#supported-sources">Sources</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#troubleshooting">Troubleshooting</a> ·
  <a href="#development">Development</a>
</p>

<p align="center">
  <img src=".github/assets/screenshot-workspace.png" alt="Understanding Transformers project with a PDF source, a generated answer with inline citations, and Studio tools and saved notes" width="1100">
</p>

[Watch the 29-second demo](.github/assets/demo.mp4) or [try a question without an API key](#quick-start).

## Quick start

You'll need Git, Docker Engine 25+, Docker Compose 2.20.2+, and several GB of
RAM and disk space. The first run needs internet access to download models,
even if you skip the LLM.

### 1. Prepare the project

```bash
git clone https://github.com/tom1030507/OpenNotebookLM.git
cd OpenNotebookLM
cp .env.example .env
```

In the new `.env`, set `JWT_SECRET_KEY` to a unique random value. If you have
Python installed, generate one with this command and paste the output after
`JWT_SECRET_KEY=`.

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Choose how you want to answer questions. Edit the existing settings in `.env`.

| Goal | Setting | What to expect |
| --- | --- | --- |
| Try retrieval without an API key | `LLM_MODE=none` | Chat shows relevant passages from your sources. |
| Generate answers locally | `LLM_MODE=local` | Follow the [Ollama setup](#llm-providers) for the server URL, startup command, and model download. |
| Generate answers with a hosted model | `LLM_MODE=openai` or `LLM_MODE=claude` | Set your [provider key and model ID](#llm-providers). The provider receives prompts and selected excerpts. |

> [!IMPORTANT]
> The default demo login is public, so the app answers only on the computer it
> runs on. Before you [open it to other devices](#reaching-it-from-other-devices),
> set `SEED_DEMO_USER=false` and [create your own account](#accounts-and-sharing).

### 2. Start the services

```bash
docker compose up -d --build
docker compose ps
```

Wait for the backend to become healthy, then open [the workspace](http://localhost:3000).
For a private local trial, sign in with **demo** and password **demo1234**.
If you see **Offline demo**, you're viewing a [read-only preview](#preview-without-a-backend).
[Check the backend](#troubleshooting) before importing anything.

### 3. Check your first answer

1. Create a project and choose **Add Source**. Paste the following text with
   the title **Field notes**.

   > The team counted 42 nesting pairs on Pine Island in May. In June, the
   > team counted 57 nesting pairs on the same island.

2. Wait for **Ready**, select **Field notes**, and ask **How many nesting pairs
   did the team count in June?**
3. Check the answer against the source. Look for **57** in the June passage.
   With a configured LLM, you can also [inspect the citation](#check-the-evidence-behind-an-answer)
   and save the answer to a note.

Stop the stack with `docker compose down`. Its named volumes retain your data.
**`docker compose down --volumes` deletes those volumes.**

## Where your data goes

- **On your server** — Documents, extracted text, embeddings, conversations, and
  notes stay in local storage. Extraction, OCR, embeddings, speech recognition,
  and Kokoro audio synthesis run locally.
- **Text generation** — A local model keeps generation on your infrastructure.
  A remote LLM receives the prompt and source excerpts used for generation.
- **Other network access** — Model downloads and web imports need a connection.
  Slide narration and the browser speech fallback use browser or operating
  system voices that may contact a remote speech service.

## Demo

<p align="center">
  <a href=".github/assets/demo.mp4"><img src=".github/assets/demo.gif" alt="Recorded walkthrough of source-grounded chat, citation previews, saved notes, and Studio outputs in the original three-column workspace" width="1000"></a>
</p>

[Watch the 29-second walkthrough (MP4, silent)](.github/assets/demo.mp4).

<!--
Media restored 2026-10-26 from the original recording of revision 08c63ac,
with only its project-cover emoji updated to 🤖. The recording uses
an isolated database and the public Attention Is All You Need PDF. Generation used
qwen/qwen3.8-27b through the configured OpenAI-compatible provider; local
embeddings used BAAI/bge-small-en-v1.5, an override for this English-only capture.
Responses and Studio outputs are generated by the application; no API responses
or interface content are mocked. The GIF is a sped-up preview of the recorded
browser walkthrough, which opens previously generated Studio results.
Only the project-cover emoji has been replaced in the original media.
Retake the media when the workspace or the demonstrated behavior changes.
-->

## Features

| Workflow | What you can do |
| --- | --- |
| **Collect sources** | Upload documents, images, or audio; import web pages, PDF URLs, YouTube videos or playlists, Markdown folders, Obsidian vaults, and Git repositories; paste text directly into a project. |
| **Ask and verify** | Stream answers, ask follow-up questions, choose sources, and open inline citations at their supporting passage. Potentially unsupported citations are flagged for review. Math expressions render in chat and Markdown. |
| **Explore a project** | Get an overview, suggested questions, and guides for individual sources. Set the chat role, custom instructions, answer length, and output language. |
| **Take notes** | Write and edit notes, save cited answers and Studio outputs, and convert notes into searchable sources. |
| **Create with Studio** | Generate cited reports in briefing, study guide, FAQ, timeline, or custom formats; mind maps; two-host audio; narrated slides; and tables with cited cells. Customize focus, audience, and length. |
| **Practice what you read** | Generate flashcards and quizzes from selected sources. Mark cards for review, resume saved progress, and run timed quiz rounds with score history. |
| **Manage projects** | Tag projects, group sources, choose a cover, duplicate or merge projects, inspect usage analytics, and grant viewer or editor access. Restore deleted projects, sources, and notes from Trash during the retention period. |
| **Find and refresh material** | Search source passages across accessible projects, including notes converted into sources. Re-sync URL and YouTube sources, watch a server folder, or discover web sources through an optional search provider. |
| **Choose your model** | Use Claude, OpenAI, another OpenAI-compatible provider, or a local server such as Ollama. Select configured models per project or question. An extractive fallback works without a responding LLM. |
| **Automate and administer** | Create personal API keys for scripts. Configured administrators can inspect server-wide usage and estimated costs. |
| **Work across devices** | Use light or dark mode, collapse workspace panels, and open sources and Studio in drawers on smaller screens. |

### Export formats

| Content | Formats |
| --- | --- |
| Notes, individually or in bulk | Markdown, PDF, DOCX |
| Conversations | Markdown, JSON, plain text |
| Projects | Markdown, JSON |
| Mind maps | Markdown, SVG, PNG |
| Slides | PowerPoint, Markdown script |
| Tables | CSV |
| Flashcards | CSV, Anki-compatible text |
| Quizzes | CSV, Markdown |

The server stores synthesized audio as MP3.

### Supported sources

| Source | Formats and behavior |
| --- | --- |
| Documents | `.pdf`, `.docx`, `.pptx`, `.xlsx`, `.epub`, `.txt`, `.md` |
| Images | `.png`, `.jpg`, `.jpeg`, `.webp`; local OCR also handles scanned PDF pages |
| Audio | `.mp3`, `.m4a`, `.wav`, `.ogg`, `.webm`, `.flac`; transcribed locally with Whisper |
| Web | Web pages and direct PDF links; imports are subject to download and redirect limits |
| YouTube | Single videos, playlists, or batches of URLs; transcripts first, with local Whisper fallback when captions are unavailable |
| Pasted text | Add a title and text directly from the Add Source dialog |
| Local folders | Markdown folders and Obsidian vaults through the watched server-folder workflow; vault import records frontmatter and wiki-link metadata |
| Git repositories | Bounded imports of supported repository files, with repository and revision metadata |
| Watched folders | Periodic imports from an administrator-approved server directory; originals stay in place |

Uploads are limited to **50 MB per file** by default. URL downloads default to
**10 MB**, and audio uploads and YouTube transcription default to **30 minutes**.
Limits and enabled formats are configurable. Source processing runs in a durable
background queue, with progress and failures shown in the workspace.

## Screenshots

### Preview without a backend

Sign in with **demo / demo1234** while the backend is unavailable to explore
bundled sample sources, a cited answer, and a reading note. The **Offline demo**
notice identifies the preview. Uploads, edits, exports, and generation require a
running backend.

![Offline demo showing bundled sources, a cited answer, a sample note, and the persistent demo notice](.github/assets/screenshot-offline-demo.png)

The screenshots below and the recorded walkthrough use an imported copy of
[*Attention Is All You Need*](https://arxiv.org/abs/1706.03762), with answers and
derived materials generated by the application.

### Add sources in one place

Upload files, import links or YouTube videos, and paste text without leaving the
project. Select sources in the sidebar to control the evidence used by chat and
Studio.

![Add Source dialog showing file upload and other import options](.github/assets/screenshot-sources.png)

### Check the evidence behind an answer

Hover over a numbered citation to inspect the passage and its page. Save an
answer to a note to keep the response and its source references together.

![Inline citation preview showing the source document, page, and supporting passage](.github/assets/screenshot-citation-hover.png)

### Turn an idea into a mind map

Expand or collapse branches, pan and zoom, inspect concepts, and prepare a
question with **Ask in chat**. Download the map as Markdown or save it to notes.

![Generated Transformer mind map with expandable concept branches and map controls](.github/assets/screenshot-mindmap.png)

### Listen to a two-host overview

Choose **Deep dive**, **Brief**, **Critique**, or **Debate**, set the length, and
optionally focus the hosts on a question. Audio generation runs in the background;
completed overviews retain their transcript and player.

![Audio summary dialog with generation options, a completed audio player, and the two-host transcript](.github/assets/screenshot-audio.png)

### Present the material as slides

Play a narrated walkthrough, move between scenes, and export the displayed
summary as `.pptx` or a Markdown script. Save it to notes to revisit the same
result later.

![Video summary player showing a source-based slide, scene navigation, and PowerPoint export](.github/assets/screenshot-slides.png)

### Keep results in the workspace

Save cited answers, generated reports, and other Studio outputs to Notes
alongside your own writing. Reopen saved results or turn notes into sources for
later questions. Switch between light and dark themes from the top bar.

![Dark workspace showing a saved cited answer and Studio notes](.github/assets/screenshot-workspace-dark.png)

### Share a project with clear permissions

Add an existing account by username or email. Viewers can read sources and notes,
ask questions, and use Studio; editors can also manage sources, notes, and chat
settings. The owner controls project settings and membership. Each person's
conversations remain private to that person.

![Project sharing dialog with a collaborator and viewer or editor role controls](.github/assets/screenshot-sharing.png)

## Configuration

[LLM providers](#llm-providers) · [Accounts and sharing](#accounts-and-sharing) ·
[Other devices](#reaching-it-from-other-devices) · [Administrators](#administrators) ·
[Rate limits](#rate-limits) · [Source discovery](#source-discovery-and-watched-folders) ·
[Storage and upgrades](#storage-and-upgrades) · [Embeddings](#embeddings) ·
[Redis](#optional-redis-cache)

The annotated [`.env.example`](.env.example) lists backend settings;
[`backend/app/config.py`](backend/app/config.py) defines their defaults and
validation. [`docker-compose.yml`](docker-compose.yml) shows which settings the
container receives. A setting used when running Python directly may need to be
added to the Compose service's `environment` block when running in Docker.

### LLM providers

Set one of the following in `.env`. Use a model ID available to your account or
local server. With `LLM_MODE=auto`, provider selection prefers Claude, then an
OpenAI-compatible provider, then a local server. Pin the mode when you want a
specific provider.

<details>
<summary><b>OpenAI or an OpenAI-compatible provider</b></summary>

```dotenv
LLM_MODE=openai
OPENAI_API_KEY=your-api-key
OPENAI_MODEL=your-model-id
OPENAI_BASE_URL=
```

Leave `OPENAI_BASE_URL` empty for OpenAI itself, or set it to the provider's
OpenAI-compatible base URL. The backend uses the chat-completions API. Request
parameter support varies by provider and model; compatibility with that API is
required.

`OPENAI_MIN_MAX_TOKENS` sets a floor for the output budget. Set
`LLM_MAX_OUTPUT_TOKENS` or `LLM_MAX_REQUEST_TOKENS` if your provider needs explicit
output or total-request limits. `OPENAI_REASONING_FORMAT` is a provider-specific
extension; leave it empty unless your provider supports it.

</details>

<details>
<summary><b>Claude</b></summary>

```dotenv
LLM_MODE=claude
CLAUDE_API_KEY=your-api-key
CLAUDE_MODEL=your-model-id
```

The Claude path uses Anthropic's Messages API. `CLAUDE_EFFORT` and the Claude
output-budget settings are available in the backend configuration; add them to
Compose's `environment` block if you need to override them there.

</details>

<details>
<summary><b>Local generation with Ollama</b></summary>

For the bundled Compose service:

```dotenv
LLM_MODE=local
OLLAMA_BASE_URL=http://ollama:11434/v1
OLLAMA_MODEL=llama3.2
```

```bash
docker compose --profile with-ollama up -d --build
docker compose exec ollama ollama pull llama3.2
```

The bundled Ollama service requests an NVIDIA GPU. On a CPU-only machine, remove
its GPU reservation in a local Compose override, or run Ollama separately and
point `OLLAMA_BASE_URL` at an address reachable from the backend container.
Inside a container, `localhost` refers to that container.

Other local OpenAI-compatible servers, including llama.cpp and vLLM, can use the
same settings. Include the `/v1` path and use the model name the server exposes.
After the required models are cached, local files and local generation can be
used without contacting a cloud LLM.

</details>

<details>
<summary><b>No LLM provider</b></summary>

```dotenv
LLM_MODE=none
```

Imports, embeddings, retrieval, and extractive chat answers still work. Mind maps
and slide summaries can derive fallback content from the sources. Output quality
and feature availability differ from a run with a configured model.

</details>

Apply environment changes with `docker compose up -d`. Rebuild the frontend after
changing `BACKEND_INTERNAL_URL` or `MAX_FILE_SIZE_MB`; its API rewrites and request
buffer limit are set at build time. Browser requests use the same-origin `/api`
path, which Next.js proxies to the backend.

### Accounts and sharing

Create an account without enabling public registration. The command prompts for
a password without echoing it:

```bash
docker compose exec backend python -m scripts.create_user \
  --username operator --email operator@example.com
```

To allow self-registration, set `ALLOW_PUBLIC_REGISTRATION=true`.

With `SEED_DEMO_USER=false`, no demo account is created or advertised, and at the
next start an existing one is closed if its password is still the configured or
the default one. Its projects are kept. To open it again with a private password,
or to replace a password somebody lost, run the command below. It also ends the
account's sessions and revokes its API keys.

```bash
docker compose exec backend python -m scripts.reset_password --username demo
```

A closed demo account stays closed if you turn `SEED_DEMO_USER` back on. Changing
`DEMO_PASSWORD` does not change the password of an account that already exists.

Create personal API keys in **Settings → API Keys** for scripts and automation.
Copy each key when it is shown; the server stores only its hash. Send it as
`Authorization: Bearer onlm_your_key`. Keys inherit the account's data access and
rate limits; creating or revoking keys requires a login session.

Changing a password signs the account out everywhere else. API keys keep working,
so your scripts do too, unless you tick **Also revoke all my API keys**. Tick it if
somebody else may have had access to the account.

Use the share button beside the project title to add existing users as viewers
or editors. Access is checked by the backend on every protected operation;
unavailable or inaccessible resources return `404`. Shared projects expose
sources and notes to their members, while conversations remain private. Removing
a member also ends their access to the conversations they started there, because
answers quote the project's sources.

### Reaching it from other devices

Compose publishes ports 3000 and 8000 on `127.0.0.1`, so only the computer running
the stack can open them. To use the app from other devices:

1. Set `SEED_DEMO_USER=false`, and leave public registration off unless anybody who
   can reach the server may have an account.
2. Either run an HTTPS reverse proxy on the same machine, which can keep using
   `127.0.0.1`, or set `BIND_ADDRESS` in `.env` to one of the machine's addresses.
   A VPN address such as a Tailscale one limits it to that network; `0.0.0.0`
   means every network the machine is on.
3. Apply it with `docker compose up -d`.

Without HTTPS, passwords and tokens cross the network readable, so use plain HTTP
only inside a VPN. If browsers on another origin call the backend directly, list
that origin in `CORS_ORIGINS`.

### Administrators

Set `ADMIN_EMAILS` to a comma-separated list of account email addresses to grant
access to the server usage overview. Create those accounts with
`scripts.create_user`: public registration refuses the listed addresses, because
it does not verify who owns one. If an account with the address already exists,
check whose it is before listing it; access is granted at the next start. Cost
totals are estimates controlled by `ESTIMATED_COST_PER_1K_TOKENS_USD`.

### Rate limits

Requests past these limits get `429` with a `Retry-After` header. The numbers are
fixed in code; `RATE_LIMIT_ENABLED=false` turns all of them off, which is meant
for local development only.

| Operation | Limit |
| --- | --- |
| Sign-in | 10 a minute per username, 100 a minute per address |
| Registration | 3 an hour per address |
| Password change | 10 a minute per account |
| Demo-account hint on the sign-in page | 120 a minute per address |
| Importing sources (files, URLs, text, notes as sources, Git repositories) | 10 a minute and 2 at a time per account |
| Questions | 30 a minute and 2 at a time per account |
| Reports and data tables | 10 a minute and 2 at a time each, per account |
| Flashcards and quizzes | 10 a minute and 2 at a time per account |
| Source discovery | 10 a minute per account |
| Audio voice previews | 20 a minute per account |

Behind the bundled frontend every browser reaches the API from the frontend's own
address, so per-address limits apply to the whole deployment there. Set
`TRUST_PROXY_HEADERS=true` only when a reverse proxy you control sets
`X-Forwarded-For`. If requests pass more than one of your proxies, set
`TRUSTED_PROXY_COUNT` to how many, so an address the client wrote itself is never
believed.

### Source discovery and watched folders

Source discovery is optional. Set `SEARCH_PROVIDER` to `searxng`, `brave`, or
`tavily` and supply the matching `SEARXNG_URL`, `BRAVE_SEARCH_API_KEY`, or
`TAVILY_API_KEY`. With the default `none`, ordinary imports and project search
still work; discovering new web sources is unavailable.

Compose mounts `./watched-folders` read-only at `/app/watched-folders`. Set
`WATCHED_FOLDER_HOST_PATH` in `.env` to use a different host directory, recreate
the backend, and open **Sources → Watch a server folder** in an owned project.
Enter a path inside the mounted root. The backend scans every minute, copies
supported files into its upload store, and removes deleted files from search
without deleting the originals. For a backend outside Docker, set
`WATCHED_FOLDER_ROOT` to the permitted local directory.

### Storage and upgrades

| Docker volume | Contents |
| --- | --- |
| `opennotebooklm-data` | SQLite database: projects, accounts, text, chunks, embeddings, conversations, notes, and job metadata |
| `opennotebooklm-uploads` | Uploaded files and generated audio |
| `opennotebooklm-models` | Downloaded embedding, OCR, transcription, and TTS models |
| `opennotebooklm-ollama-models` | Models used by the optional Ollama service |

Back up the database and uploads together before upgrading or reindexing. Stop
the backend while taking a filesystem copy of SQLite so the copy is consistent.
Model caches can be downloaded again.

Deleted projects, sources, and notes are retained in Trash for
`TRASH_RETENTION_DAYS` (30 days by default), where they can be restored or
permanently removed. Trash is a recovery window, not a backup.

<details>
<summary><b>Migrating older installations that used local bind mounts</b></summary>

Older releases used `./data`, `./uploads`, and `./models` on the host. Stop the
old stack and back up those directories first. Before starting the new stack
with empty named volumes, set `JWT_SECRET_KEY` and migrate the durable state:

```bash
docker compose build backend
docker compose create backend
docker cp data/opennotebook.db opennotebook-backend:/app/data/opennotebook.db
docker cp uploads/. opennotebook-backend:/app/uploads/
docker compose run --rm --no-deps --user root backend \
  sh -c 'chown -R 1000:1000 /app/data /app/uploads'
docker compose rm -f backend
docker compose up -d
```

Skip a copy command if its old path does not exist. Copy only the database and
uploads; `data/redis` and `models/ollama` are caches rather than backend user data.
Keep the old directories until you verify the migrated projects and sources.

</details>

Older databases may contain projects or documents without an owner. These rows
stay hidden until assigned to an account:

```bash
docker compose exec backend python -m scripts.assign_owner \
  --username operator --dry-run
```

Review the result, then remove `--dry-run` to assign the unowned rows. The script
does not transfer rows that already have an owner.

### Embeddings

The default embedding model is `intfloat/multilingual-e5-base` with 768 dimensions.
Retrieval combines a persistent sqlite-vec dense index with FTS5/BM25 keyword
search, including CJK bigrams, and fuses the candidates before building the prompt.

Changing `EMB_MODEL_NAME` requires regenerating stored embeddings. Back up first,
update `.env`, recreate the backend, and rebuild in place:

```bash
docker compose up -d backend
docker compose exec backend python -m scripts.reindex --dry-run
docker compose exec backend python -m scripts.reindex
```

Reindexing keeps document IDs and project associations. It re-extracts sources,
rebuilds chunks and embeddings, and reconciles the persistent indexes. A source
that can no longer be read is marked as an error. Use `--index-only` to repair
candidate indexes from existing chunks and embeddings; it does not regenerate
vectors after an embedding-model change.

### Optional Redis cache

```bash
docker compose --profile with-cache up -d
```

Without Redis, the backend uses a bounded per-process memory cache. The bundled
Redis service is internal to the Compose network, capped at 256 MB by default,
and disposable: restarting it clears the cache. `CACHE_MAX_ENTRIES` and
`REDIS_MAXMEMORY` control the respective limits.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Compose reports that `JWT_SECRET_KEY` is required | Set a nonempty value in the repository root's `.env`. Compose reads this file even when you have a separate `backend/.env`. |
| Another device cannot open the workspace | Compose publishes the ports on this computer only. See [Reaching it from other devices](#reaching-it-from-other-devices). |
| The workspace shows **Offline demo** | Run `docker compose ps` and `docker compose logs --tail=100 backend`. First startup can take several minutes while models download. Once the backend is healthy, sign in again. |
| Chat quotes passages and the API shows `model_used: "fallback"` | This is expected with `LLM_MODE=none`. For generated answers, overviews, and suggested questions, check the [provider settings](#llm-providers) and backend logs. |
| The backend cannot connect to Ollama | For the bundled service, use `http://ollama:11434/v1` and start the `with-ollama` profile. Inside the backend container, `localhost` points to the backend itself. |
| New API routes return 404 after a code update | Run `docker compose up -d --build` to rebuild the images from your checkout. Compose packages the backend code into the image. |

Check [API liveness](http://localhost:8000/healthz) and
[database readiness](http://localhost:8000/readyz) separately.
The running backend lists its routes in the [API docs](http://localhost:8000/docs).

## How it works

```mermaid
flowchart LR
    Sources[Documents, images, audio, web, YouTube, text] --> Extract[Local extraction, OCR, transcription]
    Extract --> Chunk[Heading-aware chunks and local embeddings]
    Chunk --> DB[(SQLite + sqlite-vec + FTS5)]
    Question[Question + selected sources] --> Retrieve[Hybrid retrieval]
    DB --> Retrieve
    Retrieve --> Model[Configured LLM or extractive fallback]
    Model --> Answer[Answer + citations]
    DB --> Studio[Studio generation]
    Studio --> Outputs[Reports, maps, audio, slides]
```

The Next.js frontend calls FastAPI through its `/api` proxy. Projects, membership,
sources, conversations, and notes share the same authenticated API. Ingestion
and audio overview jobs run in background workers and persist their state in
SQLite.

For API exploration, use [Swagger UI](http://localhost:8000/docs) or
[`/openapi.json`](http://localhost:8000/openapi.json) on your running instance.
Sign in at `POST /api/auth/token` and send the returned token as
`Authorization: Bearer <token>` for protected routes. The schema is the source of
truth for request bodies and endpoints.

## Development

The live application is under `backend/app/` and `frontend/`. See
[AGENTS.md](AGENTS.md) for repository conventions.

```text
backend/app/       FastAPI routes, services, importers, and database models
backend/scripts/   Account bootstrap, ownership backfill, reindexing, evaluation
backend/tests/     API, lifecycle, unit, and retrieval evaluation tests
frontend/app/      Next.js routes and global styles
frontend/components/, hooks/, lib/, store/
                   Workspace UI, browser behavior, API client, and state
e2e/               Playwright browser workflows
deploy/            Compatibility Compose entry point
.github/assets/    README screenshots and demo recordings
```

### Run locally

Use Python 3.11 and Node.js 24, the version the frontend image and CI run on.
The backend needs the ML dependencies in its requirements file and system tools
including `ffmpeg` and `espeak-ng` for the relevant audio features. Docker provides
these dependencies for you.

```bash
cd backend
python -m venv venv
source venv/bin/activate
# Windows PowerShell: .\venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp ../.env.example .env
# Configure .env for this backend process.
python -m uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

A local backend reads `backend/.env` and stores its database and uploads under
`backend/` by default. The root `.env` configures Compose. Local development uses
`http://localhost:8000` as the frontend's default backend destination.

### Checks

```bash
# Frontend
npm --prefix frontend test
npm --prefix frontend run lint
npm --prefix frontend run typecheck
npm --prefix frontend run build

# Backend, with the full dependency stack installed
cd backend
python -m pytest tests -q
```

The backend suite imports PyTorch and sentence-transformers during collection;
a minimal Python environment is insufficient. Use the backend image when those
dependencies are unavailable locally. Configuration tests also need the
repository's `.env.example` and Compose files available above `backend/`.

For isolated browser tests from the repository root:

```bash
python -m pip install -r backend/requirements-e2e.txt
npm --prefix frontend ci
npm --prefix e2e ci
npx --prefix e2e playwright install chromium
npm --prefix e2e test
```

The fast browser suite uses isolated services on ports 3100 and 8100, local test
data, and no LLM key. See [the E2E guide](e2e/README.md) for runtime isolation,
retained failure artifacts, `E2E_PYTHON`, and the optional production-embedding
suite.

Measure retrieval changes with the existing evaluation corpus:

```bash
cd backend
LLM_MODE=none python -m scripts.eval_retrieval \
  --tag baseline --out ../output/rag-eval
```

The evaluator uses its own database and reports Recall@k and MRR. Keep generated
evaluation artifacts under the gitignored `output/` directory.

## Current limits

- **Generated content needs review.** Citations and support checks help inspect
  evidence; they do not guarantee that an answer is correct. Cross-language
  retrieval can miss passages when the question and source share little vocabulary.
- **Video summary means a narrated slideshow.** Studio exports a Markdown script
  or PowerPoint deck, rather than a rendered MP4. Narration depends on the
  browser's speech support. The README's demo MP4 is a separate screen recording.
- **Audio overviews use English Kokoro voices.** Script quality depends on the
  selected LLM, and model loading can delay the first generation. If local TTS is
  disabled, Audio summary uses browser speech where supported.
- **YouTube imports depend on upstream availability.** Captions, metadata, and
  downloads can be blocked or rate-limited. Whisper fallback is bounded by the
  configured duration limit and can be slow on a CPU.
- **Studio operates on bounded source excerpts.** Large projects may be only
  partially represented in generated outputs; mind maps report their coverage.
- **Provider delays affect generation.** Rate-limit retries can outlast the
  frontend proxy's waiting period. Check backend logs if an output fails after
  a long wait.
- **Pictures hosted on other sites are not shown.** The browser is told to load
  images only from the workspace itself, so an answer or note cannot send your
  data out through an image address.
- **sqlite-vec uses exact vector search.** Persistent indexes reduce application
  overhead, but this is not an ANN index for arbitrarily large collections.
- **Some controls are still marked “coming soon.”** Those controls are disabled;
  they are not included as available features above.

## Contributing

Open an issue for a bug or feature proposal, or submit a focused pull request.
Include a reproducible example, the checks you actually ran, and screenshots for
visible UI changes. Keep credentials, databases, uploads, and model files out of
commits. Development conventions and test guidance are in [AGENTS.md](AGENTS.md).

When updating README media, capture the real application with public or synthetic
sources and an isolated database. Include the relevant workflow and controls,
avoid exposing personal data, and update the recording when the interface changes.
Store final media in `.github/assets/` and temporary captures in `output/`.

## License

[MIT](LICENSE). OpenNotebookLM is an independent project and is not affiliated
with Google.

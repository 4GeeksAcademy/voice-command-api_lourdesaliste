# Voice Command API at 4Geeks Academy

<!-- hide -->

By [@ehiber](https://github.com/ehiber) and [other contributors](https://github.com/4GeeksAcademy/voice-command-api/graphs/contributors) at [4Geeks Academy](https://4geeksacademy.com/)

[![build by developers](https://img.shields.io/badge/build_by-Developers-blue)](https://4geeks.com)
[![4Geeks Academy](https://img.shields.io/twitter/follow/4geeksacademy?style=social&logo=x)](https://x.com/4geeksacademy)

_Estas instrucciones tambien estan disponibles en [espanol](./README.es.md)._

**Before you start**: Read the [how to start a coding project](https://4geeks.com/lesson/how-to-start-a-project) guide before writing code.

> We need you! These exercises are built and maintained in collaboration with people like you. If you find any bug 🐞 or typo, please contribute and/or report it.

<!-- endhide -->

---

## 🎯 Your challenge

This repository is the starter template for the **Voice Command API** project.

The frontend is already built. It records up to **20 seconds** of audio in the browser, sends that audio to your backend, and shows:

- the transcription returned by the API
- the final task response returned by the API

Your job is to implement the backend so the full voice-to-action flow works end to end.

---

## How the project works

The frontend uses a single public entry point:

- `POST /transcribe`

The frontend does **not** resolve intents with the Web Speech API. It only captures audio (up to 20 seconds), sends the file to `POST /transcribe`, and shows the backend transcription to make debugging easier.

That endpoint must:

1. receive recorded audio from the frontend
2. transcribe it to text
3. reuse the same routing logic as `POST /instruction`
4. execute the corresponding task action in memory
5. return the transcription, the instruction payload, and the final result

Your backend must also expose:

- `POST /instruction`
- `GET /tasks`
- `POST /tasks`
- `PUT /tasks/{task_id}`
- `PATCH /tasks/{task_id}`
- `DELETE /tasks/{task_id}`

Important:

- Use **in-memory storage only**. No database and no files.
- The frontend is provided and should not be modified as part of the exercise.
- The backend included in this repository is only a template. You must implement the missing logic.

---

## Repository structure

```text
voice-command-api/
|-- .devcontainer/           # Codespaces setup
|-- frontend/                # Ready-made frontend
|   |-- public/
|   `-- src/
|-- src/
|   `-- app/
|       |-- api/routes/      # /transcribe, /instruction, /tasks
|       |-- core/            # Settings and config
|       |-- schemas/         # Request and response contracts
|       |-- services/        # Your implementation goes here
|       `-- utils/
|-- pyproject.toml
|-- README.md
`-- README.es.md
```

---

## 🧠 Implementation details

The complete solution integrates **Groq LLM** to interpret natural-language voice commands and convert them into CRUD operations on an in-memory task list.

### `POST /transcribe` flow

1. **Reception**: Accepts both audio (`multipart/form-data`) and direct text (`application/json`).
2. **Transcription** (audio only): Sends the audio to Groq Whisper (`whisper-large-v3-turbo`) and receives text.
3. **Interpretation**: Sends the text to Groq LLM (`openai/gpt-oss-20b`) with a system prompt instructing it to return structured JSON indicating endpoint, HTTP method, and parameters.
4. **Validation**: Checks the returned instruction is semantically valid (known endpoint, allowed method, correct types, no extra parameters).
5. **Execution**: Calls the corresponding CRUD function on the in-memory task service.
6. **Response**: Returns `{ transcription, instruction, result }`.

### `POST /instruction` (routing only)

Receives `{ "transcription": "..." }` and returns the routing JSON **without executing any action**. Useful for debugging or inspecting what the LLM interpreted.

### Structured Outputs (strict mode)

The Groq call uses `response_format={"type": "json_schema", "json_schema": {"strict": true, ...}}`. This forces the model to return **exactly** the `endpoint`, `method`, and `params` fields with the correct types, eliminating JSON structure hallucinations.

### Semantic validation (`_validate_instruction`)

Before executing any operation, the following checks are performed:

- The endpoint exists in `ALLOWED_OPERATIONS`.
- The HTTP method is allowed on that endpoint.
- If the endpoint requires `task_id`, it must be a positive integer (`bool` is explicitly rejected).
- No extra parameters beyond the allowed set for the endpoint+method combination.
- For `PATCH`, at least one of `title` or `done` must be present.
- Body parameters are validated against Pydantic schemas (`TaskCreate`, `TaskReplace`, `TaskUpdate`).

### Error handling

| Condition | HTTP Code | Exception |
|---|---|---|
| Groq unreachable / network error | 502 Bad Gateway | `GroqConnectionError` |
| Invalid instruction (bad params, unknown endpoint, etc.) | 422 Unprocessable Entity | `InstructionError` |
| Task ID not found | 404 Not Found | `HTTPException` (from `task_service`) |
| Unsupported Content-Type | 415 Unsupported Media Type | `HTTPException` |

### Available endpoints

| Method | Path | Description | Parameters |
|---|---|---|---|
| `POST` | `/instruction` | Interprets text and returns routing (no execution) | `{ "transcription": "..." }` |
| `POST` | `/instruction/execute` | Interprets text and executes the CRUD action | `{ "transcription": "..." }` |
| `POST` | `/transcribe` | Audio → text → routing → execution | `multipart: file, language` or `json: { transcription }` |
| `GET` | `/tasks` | Lists all tasks | — |
| `GET` | `/tasks/{task_id}` | Gets a task by ID | — |
| `POST` | `/tasks` | Creates a task | `{ "title": "...", "done": bool }` |
| `PUT` | `/tasks/{task_id}` | Fully replaces a task | `{ "title": "...", "done": bool }` |
| `PATCH` | `/tasks/{task_id}` | Partially updates a task | `{ "title"? , "done"? }` |
| `DELETE` | `/tasks/{task_id}` | Deletes a task | — |

### Data model (tasks)

```json
{
  "id": 1,
  "title": "Buy groceries",
  "done": false
}
```

Storage is **in-memory**: all data is lost when the server restarts.

### Configuration

Environment variables (`.env` file):

| Variable | Default | Description |
|---|---|---|
| `GROQ_API_KEY` | (required) | Groq API key |
| `GROQ_MODEL` | `openai/gpt-oss-20b` | LLM model for instruction routing |
| `GROQ_TRANSCRIPTION_MODEL` | `whisper-large-v3-turbo` | Audio transcription model |
| `REQUEST_TIMEOUT_SECONDS` | `45.0` | HTTP request timeout |
| `ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed CORS origins |

---

## 🌱 How to start the project

You can open this project in [GitHub Codespaces](https://codespaces.new/4GeeksAcademy/voice-command-api) or clone it locally.

If you use Codespaces, the repository already includes a `.devcontainer` prepared for Python, Node, FastAPI, and Vite.

### Option A: GitHub Codespaces

1. Open the repository in Codespaces.
2. Wait for the dev container to finish installing dependencies.
3. Create `.env` from `.env.example`.
4. Create `frontend/.env` from `frontend/.env.example`.
5. Run the backend and frontend from the terminal tabs.

### Option B: Local setup

```bash
git clone https://github.com/4GeeksAcademy/voice-command-api
cd voice-command-api
```

Create your own repository and update the remote:

```bash
git remote set-url origin https://github.com/YOUR_USERNAME/YOUR_REPOSITORY
```

### Backend setup

Create a `.env` file from `.env.example` and fill in your Groq credentials.

Install dependencies and run the API:

```bash
uv sync
uv run uvicorn src.main:app --reload
```

### Frontend setup

Create `frontend/.env` from `frontend/.env.example`.

Run the frontend:

```bash
cd frontend
npm install
npm run dev
```

---

## 💻 What was implemented

- [x] Module-level `tasks` list with `id`, `title`, and `done`, using unique incremental IDs.
- [x] `GET /tasks`, `GET /tasks/{task_id}`, `POST /tasks`, `PUT /tasks/{task_id}`, `PATCH /tasks/{task_id}`, and `DELETE /tasks/{task_id}` using in-memory state.
- [x] `POST /instruction` receives `{ "transcription": "..." }`, calls Groq with Structured Outputs, and returns **only** routing JSON (no task execution).
- [x] `POST /instruction/execute` interprets and executes the CRUD action in a single call.
- [x] `POST /transcribe` accepts `multipart/form-data` (audio) and `application/json` (text), transcribes with Whisper, reuses `/instruction` routing logic, executes the action, and returns `transcription`, `instruction`, and `result`.
- [x] Semantic instruction validation: correct types, allowed parameters, `task_id` as positive integer, no extra parameters.
- [x] No hardcoded intent matching: all routing is delegated to the LLM via system prompt and Structured Outputs.

⚠️ **IMPORTANT:** The frontend does not resolve intents with Web Speech API. It only captures audio (up to 20 seconds), sends it to `POST /transcribe`, and shows backend transcription to debug STT vs. routing issues.

```json
{
  "transcription": "add buy groceries to my list",
  "instruction": {
    "endpoint": "/tasks",
    "method": "POST",
    "params": {
      "title": "Buy groceries"
    }
  },
  "result": {
    "id": 1,
    "title": "Buy groceries",
    "done": false
  }
}
```

---

## Debugging tip

If the transcription shown in the frontend is already wrong, the problem is in the audio capture or speech-to-text step.

If the transcription is correct but the action is wrong, the problem is in `/instruction`.

---

## ✅ What we will evaluate

- [ ] `POST /transcribe` accepts audio, transcribes it, and reuses `/instruction` routing logic.
- [ ] `POST /instruction` receives plain text and returns only routing JSON (no action execution).
- [ ] `GET /tasks`, `POST /tasks`, `PUT /tasks/{task_id}`, `PATCH /tasks/{task_id}`, and `DELETE /tasks/{task_id}` work correctly with in-memory state.
- [ ] The frontend displays the transcription returned by the backend to help distinguish STT errors from routing errors.

---

## 📦 How to submit this project

1. Push your solution to your GitHub repository.
2. Make sure backend and frontend are included and runnable locally.
3. Share the repository URL and a short video/GIF showing:
   - audio recording (20 seconds max),
   - transcription visible in the frontend,
   - correct task action execution.

---

This and many other projects are built by students as part of the [Coding Bootcamps](https://4geeksacademy.com/) at 4Geeks Academy. Learn more about the [Full-Stack Software Developer](https://4geeksacademy.com/en/career-programs/full-stack), [Data Science & Machine Learning](https://4geeksacademy.com/en/career-programs/data-science-ml), [Cybersecurity](https://4geeksacademy.com/en/career-programs/cybersecurity), and [AI Engineering](https://4geeksacademy.com/en/career-programs/ai-engineering) programs.

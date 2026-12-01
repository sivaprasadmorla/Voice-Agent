# Claude and conversation sessions

## Enable your Claude API account

From the project root in PowerShell, install the optional SDK.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-claude.txt
```

Copy `.env.example` to `.env` if you have yet to create one. Open `.env` in VS Code, set `VOICEDESK_CLAUDE_ENABLED=1`, and put your key in `ANTHROPIC_API_KEY`. The model defaults to `claude-haiku-5-5`. Use `VOICEDESK_CLAUDE_MODEL` to select a model available to your account that supports structured outputs. Keep the populated file private. Claude requests use your account's API billing. [Claude Haiku 5.5](https://platform.claude.com/docs/en/models/haiku-5-5/overview) · [Structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs)

Start or restart Uvicorn after saving the settings.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, confirm the configuration and send a synthetic query that takes the Claude routing path.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/chat -Method Post -ContentType application/json -Body '{"text":"When do you shut the doors for the day?"}'
```

`claude_configured: true` means the client has been configured. For the sample question, `source: claude` confirms the backend accepted Claude's classification and rendered the configured hours. API timeouts, authentication or rate-limit errors, provider refusals, and invalid results use the local fallback. A response with `source: rules` can also come from an ordinary local match.

## Try a follow-up

Run the CLI with `.\.venv\Scripts\python.exe -m backend.app.cli`, then type `Dental cleaning` followed by `How long does it take?`. For the HTTP equivalent, create a session and send its token with each turn.

```powershell
$voiceDeskSession = Invoke-RestMethod http://127.0.0.1:8000/sessions -Method Post
$voiceDeskHeaders = @{ 'X-Session-ID' = $voiceDeskSession.session_id }
Invoke-RestMethod http://127.0.0.1:8000/chat -Method Post -Headers $voiceDeskHeaders -ContentType application/json -Body '{"text":"Dental cleaning"}'
Invoke-RestMethod http://127.0.0.1:8000/chat -Method Post -Headers $voiceDeskHeaders -ContentType application/json -Body '{"text":"How long does it take?"}'
```

Use the same header for `POST /voice`. Calls without a token are independent. An expired or unknown token returns HTTP 404 with `session_not_found`. The local API keeps up to 256 sessions in one process, expires them after 30 minutes of inactivity, and clears them when the server restarts. Keep each session token private.

## What goes to Claude

VoiceDesk handles explicit medical, emergency, and human-assistance phrases locally. It handles common business questions from JSON. On eligible ambiguous requests, the configured Claude client sends the current text, service and FAQ labels, and any previous hours, service, or FAQ route. Speech input and synthesized output stay local. The session stores a route and knowledge keys in memory, with no transcript history.

The backend validates Claude's intent and knowledge keys and renders a reply from known business information or fixed messages. An appointment intent can start a booking conversation. The backend checks the slot, previews the details, and waits for explicit confirmation before committing it. Common instruction overrides and recognizable email, phone, and API-key patterns stay local. Use synthetic customer data with the remote provider because free-text input can contain other identifying details. Run the test suite with `.\.venv\Scripts\python.exe -m pytest -q`. The provider tests exercise the Anthropic SDK with a simulated HTTP transport.

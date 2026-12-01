# Appointments and n8n

VoiceDesk is the source of truth for bookings. It checks the clinic calendar and commits an appointment and its notification job in one SQLite transaction. n8n handles the next step by generating a local confirmation message and returning a durable receipt. When n8n is unavailable, the SQLite booking remains valid and the queued notification can retry.

```mermaid
sequenceDiagram
    participant Customer
    participant VoiceDesk
    participant SQLite
    participant n8n
    Customer->>VoiceDesk: Request service and date
    VoiceDesk->>SQLite: Check available slots
    VoiceDesk-->>Customer: Preview date, time, and price
    Customer->>VoiceDesk: Confirm booking
    VoiceDesk->>SQLite: Commit appointment and notification job
    VoiceDesk-->>Customer: Return booking reference
    VoiceDesk->>n8n: Deliver event with a stable ID
    n8n->>VoiceDesk: Save the confirmation notification
    VoiceDesk->>SQLite: Store one receipt per event
    VoiceDesk-->>n8n: Return receipt
    n8n-->>VoiceDesk: Acknowledge delivery
```

## Run a booking

From PowerShell, update the backend dependencies and start the app.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m backend.app.cli
```

Enter these turns in the interactive CLI and use a future Monday through Saturday.

1. `I want to book a dental cleaning.`
2. A date in `YYYY-MM-DD` format. You can also say `today` or `tomorrow`.
3. An available time shown by the receptionist, such as `09:00`.
4. `My name is Alex Demo.`
5. Review the details, then enter `confirm booking` or `cancel`.

The same flow works over `POST /chat` and `POST /voice` with an [existing session token](claude-and-sessions.md#try-a-follow-up). For structured clients, use `GET /services`, then `GET /appointments/availability?service_id=dental-cleaning&date=YYYY-MM-DD`. Send the chosen time with its UTC offset to `POST /appointments/offers`, along with `service_id`, `customer_name`, and an optional `email`. Send the returned `offer_id` and `"confirm": true` to `POST /appointments/confirm` after the customer approves. Example request bodies and response schemas are in the [local API docs](http://127.0.0.1:8000/docs).

Offers expire after ten minutes. The confirmation transaction rechecks the slot because an offer is a preview. It rejects overlapping bookings and gives repeated confirmations of the same offer the original reference. The calendar uses a single shared appointment resource, 15-minute start increments, and each service's configured duration. SQLite stores times in UTC and the booking API displays clinic-local times. The optional email links appointments for the same demo customer.

Local staff tools include `GET /appointments` with optional date and status filters, `GET /customers`, and `POST /appointments/blocks` to reserve calendar time for a break or meeting. Use `DELETE /appointments/blocks/{id}` to release a block. `PATCH /appointments/{reference}/status` accepts `cancelled`, `completed`, or `no_show`. Completion and no-show follow the scheduled end. Cancelling frees the slot and suppresses its notification if no receipt exists. Use these endpoints on localhost with synthetic data. The database is stored under the ignored `data/` folder by default.

## Enable local n8n notifications

Use Node.js 24 with n8n Community Edition 2.49.8. Apply these settings in a separate PowerShell terminal. [n8n npm installation](https://docs.n8n.io/deploy/host-n8n/install-options/install-with-npm.md)

```powershell
$env:N8N_LISTEN_ADDRESS = '127.0.0.1'
$env:N8N_HOST = '127.0.0.1'
$env:N8N_DIAGNOSTICS_ENABLED = 'false'
```

This workspace has a portable Node and n8n installation under `.voicedesk-tools`. Start it from the project root.

```powershell
$voiceDeskNode = (Get-ChildItem -LiteralPath .\.voicedesk-tools -Directory -Filter 'node-v24*-win-x64' | Select-Object -First 1).FullName
$env:Path = $voiceDeskNode + ';' + $env:Path
& (Join-Path $voiceDeskNode 'node.exe') .\.voicedesk-tools\n8n\node_modules\n8n\bin\n8n start
```

For a fresh checkout, start it with `npx.cmd --yes n8n@2.49.8 start` from a terminal with Node.js 24.

1. Open the n8n editor at `http://127.0.0.1:5678` and complete local owner setup.
2. Use **Import from File** to open [appointment-notification.json](../workflows/appointment-notification.json). [n8n workflow import](https://docs.n8n.io/build/manage-workflows/export-and-import.md)
3. Generate a shared credential with `.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"`. Store it in your private `.env` as `VOICEDESK_N8N_SECRET`.
4. Create a **Header Auth** credential in n8n with header name `X-VoiceDesk-Secret` and the same value. Select it in both **Booking webhook** and **Save idempotent notification**.
5. Publish the workflow. Set `VOICEDESK_N8N_WEBHOOK_URL=http://127.0.0.1:5678/webhook/voicedesk-booking` in `.env`. If VoiceDesk uses a port other than 8000, change the URL in **Save idempotent notification**.
6. Restart the VoiceDesk API and confirm a synthetic booking.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

`GET /automation/jobs` shows the queue and delivery state. `GET /automation/executions` lists attempts and outcomes. `GET /automation/notifications` shows the generated local confirmations. The worker retries failed deliveries with backoff. After five failed attempts, restart a job with `POST /automation/jobs/{event_id}/retry`. A stable event ID and one receipt per event prevent duplicate notifications when a delivery is retried.

The workflow uses a local in-app notification for demonstration. The webhook payload contains the booking reference, service, clinic name, and times. Names and email addresses stay in the VoiceDesk database. Review n8n's fair-code terms before using the workflow in a commercial offering. [n8n license overview](https://docs.n8n.io/)

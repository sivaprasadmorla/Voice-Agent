# VoiceDesk AI project plan

VoiceDesk AI is a Windows-first, local voice receptionist for small businesses. The demonstration uses BrightSmile Dental Clinic and synthetic customer data. The five-day target assumes four to six hours a day, a zero-service budget, and a review after Day 1. Telephone integration is outside V1.

## Architecture

```mermaid
flowchart LR
    Mic[Microphone or WAV] --> Validate[Validate and check silence]
    Validate --> STT[faster-whisper CPU INT8]
    STT --> Agent[Receptionist]
    Text[Text fallback] --> Agent
    KB[Business and service JSON] --> Agent
    Agent --> TTS[Piper]
    TTS --> Playback[WAV playback]
    Agent --> Reply[Text response]
    Agent -- "Explicit confirmation" --> Booking[Validated booking service]
    Booking --> SQLite[SQLite]
    SQLite -- "Committed notification job" --> N8N[n8n local demo notification]
```

Day 1 shares the same pipeline between FastAPI and a CLI. Audio stays in memory by default. CPU inference is synchronous inside worker threads for HTTP requests. Models load lazily and are reused. Text and health work without the optional speech packages or model files.

## Milestones

| Day | Outcome | Acceptance |
| --- | --- | --- |
| 1 | Windows setup, local speech pipeline, rules and demo APIs | Sample and mocked tests cover success and failure. Verify model inference and hardware separately. |
| 2 | Claude API agent and guarded intent routing | Session memory, trusted knowledge, escalation, fallback, and at least 20 conversation scenarios. Use LangGraph only if the flow warrants it. |
| 3 | Appointments and automation | Transactional collision controls, confirmed bookings, timezone handling, persistent workflow retries, and importable n8n workflow. |
| 4 | React, Vite and Tailwind interface | Responsive voice experience, appointment and business management, history, and measured dashboard metrics. |
| 5 | Reliability and portfolio material | End-to-end tests, performance and speech evaluation, security and privacy review, setup and demo material. |

## Compatibility, licensing and implementation risks

- The available Windows launcher reported Python 3.7.6 x64. Use Python 3.13 x64 for the project. The environment reports an Intel AMD64 CPU and eight logical processors. RAM and audio device inventory could not be read through WMI in the sandbox. Start with Whisper `tiny.en`, CPU INT8, and two threads.
- Prefer Windows wheels for CTranslate2, PyAV, ONNX Runtime, and sounddevice. Use optional speech dependencies so the text demo can run independently. If a Windows audio driver blocks recording, submit a PCM WAV. If native speech-wheel support is unavailable on the hardware, consider whisper.cpp for recognition and the offline text fallback.
- faster-whisper is MIT. The converted Whisper model derives from OpenAI Whisper. Piper's maintained engine is GPL-3.0-or-later. Keep it optional, review the engine's distribution obligations, and review each model card before redistribution or client use. The default voice uses Hi-Fi TTS reader 92, for which upstream documents CC BY 4.0 and attribution. [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [Whisper](https://github.com/openai/whisper) · [Piper licensing](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md)
- Cap WAV uploads and duration, reject unsupported PCM formats, avoid transcript logging, and bind to localhost. The HTTP demo has no authentication and is for local use. Physical input/output requires a Windows session with device permission.
- Deterministic responses come from configured hours, services and FAQs. Medical questions are referred to qualified staff. Claude may suggest a booking intent. The backend creates appointments through a validated transaction after explicit confirmation.

## Day 2 implementation

The CLI and API route common questions locally and optionally send eligible ambiguous requests to Claude for structured intent detection. Backend validation limits Claude to known intents and knowledge keys. Short timeouts and no automatic retry limit delays and repeated requests. One in-memory route per session supports service follow-ups. A direct routing flow serves the milestone with Python and Pydantic. See the [Claude setup and conversation API guide](docs/claude-and-sessions.md).

## Day 3 implementation

The appointment service and conversation guide share the same validation and confirmation transaction. Appointments and notification jobs are committed together. n8n turns a confirmed event into a durable local notification. See the [appointment and automation guide](docs/booking-and-automation.md) for configuration, status management, and retry commands.

## Day 4 implementation

React serves the assistant and staff views locally. The browser sends PCM WAV or text to FastAPI and plays the returned audio. SQLite records conversation outcomes and measured processing times. Knowledge edits validate and replace individual JSON files and take effect on subsequent requests. The built frontend can be served directly by FastAPI. See the [web app guide](docs/web-app.md).

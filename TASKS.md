# VoiceDesk AI development checklist

## Day 1

- [x] Inspect workspace, tools and CPU architecture. Identify compatibility and licensing risks.
- [x] Define architecture, requirements, milestones and review gate.
- [x] Set up a compatible Windows Python environment and install dependencies. Python 3.13.12 x64 and `pip check` passed.
- [x] Add JSON business knowledge and a rule-based receptionist.
- [x] Implement microphone detection, PCM WAV validation and playback.
- [x] Implement faster-whisper CPU INT8, Piper downloads and synthesis.
- [x] Connect voice and text paths in the CLI and FastAPI.
- [x] Verify with unit tests, sample WAV and live localhost API smoke tests. All 22 Pytest cases passed.
- [x] Verify local inference with downloaded models. The synthetic Sunday question produced the correct transcript, reply and synthesized WAV.
- [x] Document Windows setup and manual microphone and speaker verification.
- [ ] Review Day 1 and verify a spoken turn and audible reply at the computer. The default input stream opened and the output accepted silent PCM.

## Day 2

- [x] Configure an opt-in Claude Messages API adapter, model ID, system prompt and token limits.
- [x] Add structured intent detection, bounded session memory, and validated service and FAQ lookup.
- [x] Evaluate orchestration. The current routing fits a direct Python flow.
- [x] Add fallback, prompt injection defenses and configurable human escalation instructions.
- [x] Verify 26 conversation scenarios, session isolation, a live localhost text-to-voice follow-up, and Claude SDK request/error handling using a simulated provider. All 74 tests passed.
- [x] Run a live Claude smoke test with the locally configured API key. Claude routed a Telugu opening-hours paraphrase and VoiceDesk replied with the configured clinic hours.

## Day 3

- [x] Implement SQLAlchemy models, customers, availability, calendar blocks, status and booking APIs.
- [x] Validate operating hours, duration, timezone, past dates and explicit confirmation.
- [x] Add transactional duplicate and overlap protection and unique references.
- [x] Add durable webhook delivery, retries, idempotent receipts, execution logs and importable n8n workflow.
- [x] Verify 89 tests and a live localhost booking while n8n was offline. Run the workflow's input validation and message formatter in Node.
- [x] Import, publish, and verify delivery on native n8n 2.49.8 on Windows. Confirm one receipt on replay, malformed event rejection, and webhook authentication.

## Day 4

- [x] Build the local React, Vite and Tailwind application with light and dark modes and accessible navigation.
- [x] Implement microphone controls, status, waveform, transcript, AI disclosure, WAV upload and text fallback.
- [x] Add dashboard metrics backed by measured turns and booking records, an appointment calendar, customer records and conversation history.
- [x] Add live business knowledge and price management, browser preferences, service status and automation logs.
- [x] Verify the build, frontend DOM interactions, live Vite-to-FastAPI routing, production static delivery and backend tests.
- [ ] Complete a desktop and mobile visual pass and a physical browser microphone check. In-app browser access was unavailable and Chrome automation was denied.

## Day 5

- [ ] Verify end-to-end flows, appointment collisions and error recovery.
- [ ] Review security and privacy, benchmark performance and evaluate recognition.
- [ ] Finish API, architecture and Windows documentation, README and optional Docker.
- [ ] Prepare demo script, screenshots, portfolio case study, gig description, proposal and announcement.

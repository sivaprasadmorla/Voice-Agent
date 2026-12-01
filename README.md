# VoiceDesk AI

VoiceDesk AI answers incoming calls in English and Telugu from a configurable business knowledge base. The dashboard includes a browser test. Booking is available for profiles with a configured schedule and services.

## Open the web app

With the Python environment set up and Node.js 22.12 or later available, build the React app and run FastAPI from the project root.

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open [VoiceDesk AI](http://127.0.0.1:8000/app/). For live editing, start `npm.cmd --prefix frontend run dev` in a second terminal and use [the Vite preview](http://127.0.0.1:5173/app/). The [web app guide](docs/web-app.md) covers desktop and mobile layout checks, microphone permission, and transcript settings.

## Connect a phone number

1. Install the updated Python dependencies from the project root.

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
   ```

2. Route a public HTTPS origin to the phone listener on `127.0.0.1:8001` using a tunnel or reverse proxy. Keep the dashboard on local port `8000`. Set `VOICEDESK_PHONE_PUBLIC_URL` in `.env` to the HTTPS origin without a path and set `TWILIO_AUTH_TOKEN` to your Twilio account's primary Auth Token.
3. Start the phone listener in a second terminal. Restart the dashboard server to refresh the setup status.

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.app.phone:create_app --factory --host 127.0.0.1 --port 8001 --no-access-log
   ```

4. In the Voice configuration for your Twilio number, set **A call comes in** to a **Webhook** using **HTTP POST** at `https://your-public-host/twilio/calls/incoming`. Call the number and check **Conversations** for the phone session. [Twilio incoming call setup](https://www.twilio.com/docs/voice/twiml)

With `VOICEDESK_PHONE_LANGUAGES=en,te` and `VOICEDESK_PHONE_LANGUAGE_SELECTION=auto`, callers can start speaking after the greeting. Twilio transcribes with Deepgram Nova-3 multilingual recognition. VoiceDesk matches the reply language on each turn and keeps the same booking session. Set selection to `keypad` if your Twilio route needs fixed-language recognition. Setting the phone languages to `en` or `te` uses just that language. VoiceDesk stores transcript text according to `VOICEDESK_STORE_TRANSCRIPTS`. Run one phone listener worker so callbacks and playback reach the same in-memory call session. [Twilio multilingual speech input](https://www.twilio.com/docs/voice/twiml/gather#language)

For a test number, `cloudflared tunnel --url http://127.0.0.1:8001` prints a temporary HTTPS origin. Keep the process running while testing. After a tunnel restart, update the origin in `.env` and the webhook in Twilio. Use a stable hostname for a number that needs to stay connected. [Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)

### Tune the Telugu phone voice

Telugu calls use Telugu (India) recognition and the default `Google.te-IN-Chirp3-HD-Kore` voice. The replies use conversational Andhra Telugu wording. The speech text writes out prices, times and booking codes. To audition a different Telugu (India) voice, set `VOICEDESK_PHONE_TELUGU_VOICE` to another Twilio-supported voice such as `Google.te-IN-Chirp3-HD-Aoede` or `Google.te-IN-Standard-A` and restart the phone listener. [Twilio voice catalog](https://www.twilio.com/docs/voice/twiml/say/text-speech#available-voices-and-languages)

For an immediate check, open **Test receptionist → Telugu** and try the Sunday and cleaning-price starter questions. The browser plays the locally installed Piper Telugu voice, so review the final phone voice on a real call when possible.

### Local Telugu voice for the browser

Indic Tiny TTS runs on the CPU and offers male and female Telugu voices. It reads Telugu script, including English words written in Telugu. Install the ONNX runtime from the model package with the voice dependencies already installed:

```powershell
hf download sulabhkatiyar/indic-tiny-tts-telugu --revision fb552545f06d76d7b5d6365827b69c0bda465767 --local-dir models/indic-tiny-tts-telugu --include "config.json" "onnx/*" "indic_tiny_tts/*" "LICENSE.md" "README.md" "pyproject.toml"
python -m pip install --no-deps ./models/indic-tiny-tts-telugu
```

Set `VOICEDESK_TELUGU_INDIC_VOICE=male` or `female` in `.env` and restart the browser server. If local synthesis fails, VoiceDesk uses its configured Piper voice. Model by Sulabh Katiyar, trained on AI4Bharat Rasa, with weights under CC BY 4.0. [Model and license](https://huggingface.co/sulabhkatiyar/indic-tiny-tts-telugu/blob/fb552545f06d76d7b5d6365827b69c0bda465767/LICENSE.md)

### Speak Tenglish with Achernar

`VOICEDESK_REPLY_STYLE=tenglish` keeps English and Telugu question recognition and speaks replies in conversational Telugu with familiar English words. For custom knowledge answers, write a Telugu or mixed Telugu-English answer under the Telugu language. Use Telugu script for Telugu words and spell borrowed terms as they should sound if the voice struggles with them. `VOICEDESK_REPLY_STYLE=match` follows the caller's language instead.

VoiceDesk can generate every new spoken reply with `te-IN-Chirp3-HD-Achernar` directly through Google Cloud. Enable Cloud Text-to-Speech in your Google Cloud project, set up Application Default Credentials, and install `backend/requirements-google-tts.txt`. Set `VOICEDESK_GOOGLE_TTS_PROJECT` to your project ID and `VOICEDESK_GOOGLE_TTS_VOICE` to `te-IN-Chirp3-HD-Achernar`, then restart both services. Reply text goes to Google when this provider is configured. Phone playback falls back to the configured Twilio Telugu voice if the Google service is unavailable. [Google authentication](https://docs.cloud.google.com/text-to-speech/docs/authentication) · [Telugu voice catalog](https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types)

For a more conversational Telugu voice, set `SARVAM_API_KEY` in `.env` and restart the dashboard and phone listener. VoiceDesk uses the `kavitha_te_conversation` Telugu persona from Bulbul v4 Flash, with `VOICEDESK_SARVAM_TELUGU_SPEAKER` available to select a different Telugu persona. With the key set, the browser and caller both hear this voice. The spoken reply text goes to Sarvam for synthesis. Twilio handles phone audio, and embeddings stay local. The phone falls back to its Twilio voice if Sarvam is unavailable. [Sarvam voice catalog](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices) · [Sarvam speech API](https://docs.sarvam.ai/api-reference/text-to-speech/convert)

### Use a locally cloned Telugu voice in the browser

Build the CPU ZONOS3 server and speaker encoder and download the backbone, decoder and speaker encoder weights. Use a recording you have permission to clone. [ZONOS3 setup](https://github.com/Zyphra/ZONOS3-Mini/tree/main/servers/ggml)

```bash
./build/spk-encoder-cli gguf/spk-encoder.gguf --audio reference.wav speaker.npy --cpu
./build/zonos3-server gguf/backbone-ptq.gguf --host 127.0.0.1 --port 1919 --cpu --batch 2 --zac-threads 2
```

Set `ZONOS3_ACCESS_TOKEN` in the voice server's environment before starting it. Put the matching token in `VOICEDESK_ZONOS_TOKEN` and set `VOICEDESK_TELUGU_CLONE_EMBEDDING` to the path of `speaker.npy` in VoiceDesk's `.env`. Restart the dashboard and keep the voice server running. The browser's **Test receptionist** uses this voice for Telugu and Tenglish replies. If synthesis fails, the dashboard displays the text reply and an audio error.

For softer delivery, put the official `steer.gguf` next to the ZONOS3 backbone, restart the voice server, and set `VOICEDESK_ZONOS_WARM_DELIVERY=1` in VoiceDesk's `.env`. Restart VoiceDesk to apply it. [ZONOS3 steering controls](https://github.com/Zyphra/ZONOS3-Mini/blob/main/docs/guide.md#steering-controls)

### Use a locally cloned English receptionist voice

1. Install the local voice engine and download its model once from the project root. If you use `VOICEDESK_MODELS_DIR`, extract the archive into that directory.

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r backend/requirements-clone.txt
   curl.exe -fL -o "$env:TEMP/voicedesk-pocket-tts.tar.bz2" https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/sherpa-onnx-pocket-tts-int8-2026-01-26.tar.bz2
   New-Item -ItemType Directory -Force models | Out-Null
   tar.exe -xf "$env:TEMP/voicedesk-pocket-tts.tar.bz2" -C models
   ```

2. Save a clear sample of the authorized speaker as a 2–20 second, 16-bit PCM WAV. Add `VOICEDESK_PHONE_VOICE_SAMPLE=data/receptionist-voice.wav` to `.env` or use the sample's absolute path. The reference stays on this computer. Pocket TTS only needs the recording. [Pocket TTS model documentation](https://k2-fsa.github.io/sherpa/onnx/tts/pocket.html)
3. Generate a preview locally. Then restart the phone listener and the dashboard and call your Twilio number.

   ```powershell
   .\.venv\Scripts\python.exe -m backend.app.voice_clone --out data/voice-preview.wav
   ```

VoiceDesk generates the English greeting and replies with the same reference and serves the resulting WAV to Twilio through short-lived playback links. The receptionist listens after each reply. If local generation is busy, fails, or exceeds the response deadline, Twilio reads that reply in its standard voice so the call can continue. [Twilio audio playback](https://www.twilio.com/docs/voice/twiml/play)

## Run on Windows

Open the project root in the VS Code PowerShell terminal. The setup uses [64-bit Python 3.13](https://www.python.org/downloads/windows/). This workspace already has a project-local `.venv`. For a new checkout, install Python 3.13 x64 first, then run setup.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1
.\.venv\Scripts\python.exe -m backend.app.cli --text "How much is dental cleaning?"
.\.venv\Scripts\python.exe -m backend.app.cli --wav sample_data/sunday.wav --no-play --save-reply audio/reply.wav
.\.venv\Scripts\python.exe -m backend.app.cli --record 5
```

Setup installs Python wheels, downloads the speech models to `models/`, and runs the tests. Use `-TextOnly` for a lightweight setup, `-SkipModels` to defer model downloads, or `-PythonExe` to point to a specific Python 3.13 executable. The first voice setup needs internet access. The default English voice and recognition run locally after setup.

Start the local API in a dedicated terminal.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

Open [interactive API docs](http://127.0.0.1:8000/docs) or follow the [Windows setup and verification guide](docs/windows-setup.md). See the [project plan](PROJECT_PLAN.md) and [milestone checklist](TASKS.md).

## Your demo business

Edit `knowledge_base/business.json`, `services.json`, and `faq.json`, then restart the CLI or API. BrightSmile uses Asia/Kolkata time and opens Monday through Saturday from 9 AM to 6 PM. Sunday is closed.

| Service | Price | Duration |
| --- | ---: | ---: |
| General consultation | ₹500 | 30 minutes |
| Dental cleaning | ₹1,500 | 45 minutes |
| Dental checkup | ₹800 | 30 minutes |

The English-first demo answers business questions and takes appointments after explicit confirmation. It refers medical questions to clinic staff and directs emergencies to local emergency services. Raw recordings stay in memory. The CLI writes generated reply audio only when you pass `--save-reply`. Interactive CLI and API sessions can remember the service discussed on the previous turn, so a customer can ask “How long does it take?” Keep the API on localhost and use synthetic data in demonstrations.

## Answer calls from your knowledge base

Open **Business knowledge → Call answers**. Add one question and a short approved spoken answer. For questions you want answered in both languages, add an English entry and a Telugu entry. Use information any caller is allowed to hear. **Save and index answers** generates the embeddings and updates the browser and phone listener. In conversation details, a retrieved reply shows **Business knowledge**.

When callers ask a question that the clinic rules do not cover, VoiceDesk looks for a clear semantic match in the caller's language and reads the approved answer. The index stays on the machine. Clinic hours, service prices and bookings use their existing structured records. Keep those authoritative details in their dedicated sections. Ambiguous or unrelated questions follow the receptionist's normal fallback.

To set up the model on a new machine, run these commands from the project root. `--import-answers` replaces the current call answer index with the specified JSON file. The sample contains fictional clinic answers.

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-knowledge.txt
.\.venv\Scripts\python.exe -m backend.app.knowledge_index --download-model
.\.venv\Scripts\python.exe -m backend.app.knowledge_index --import-answers sample_data/call-answers.json
```

The index is stored alongside the booking database, for example `data/voicedesk-knowledge.npz`. Set `VOICEDESK_KNOWLEDGE_INDEX` to use another location. [Multilingual E5 embedding model](https://huggingface.co/intfloat/multilingual-e5-small)

The Apollo Nellore profile in `knowledge_base/apollo-nellore` contains bilingual public answers with official source links. Its appointment answers direct callers to Apollo's website or hospital contact number. Emergency department availability and routine visiting hours are handled separately. [Apollo Specialty Hospitals, Nellore](https://www.apollohospitals.com/hospitals/apollo-specialty-hospitals-nellore)

Public answer entries can define a stable `topic` and an optional `follow_up` with the topic to offer next and the question to speak. Each session remembers its recent topics and one pending offer. Common follow-ups use the index locally. When the connected Claude model resolves an ambiguous question, it selects an approved topic whose indexed answer is then spoken. To test this in one session, ask where the hospital is and respond “Yes, please” when the receptionist offers the phone number.

To activate that profile, set `VOICEDESK_KNOWLEDGE_DIR=knowledge_base/apollo-nellore` and `VOICEDESK_DATABASE=data/apollo-nellore.sqlite3` in `.env`. If a knowledge index override is configured, point it to `data/apollo-nellore-knowledge.npz`. Import the answers with `python -m backend.app.knowledge_index --import-answers knowledge_base/apollo-nellore/call-answers.json` and restart VoiceDesk.

The browser displays each answer as soon as retrieval finishes. ZONOS3 audio streams separately and another question can supersede pending playback. Other voice providers return a WAV once synthesis finishes. For a public-information profile, run `python -m backend.app.knowledge_index --warm-replies` with ZONOS3 running to pre-render the indexed Telugu answers. Re-run it after editing answers or changing voices.

`VOICEDESK_ZONOS_WARM_DELIVERY=1` plays Telugu replies at 80% of their generated speed while preserving pitch. With ZONOS3 configured and no cloud Telugu synthesizer, the phone listener plays prepared clips when available and uses the configured Twilio voice for other replies.

The browser submits a microphone recording after about a second of silence following speech. The Stop button also submits manually. When the multilingual Whisper Tiny model is available at `models/whisper/tiny`, the browser uses it for high-confidence language detection and loads it and the transcription models at startup. Less certain detections use the existing Whisper Small detector.

## Enable Claude

Follow the [Claude setup and conversation API guide](docs/claude-and-sessions.md) to use your API account. Claude helps classify requests the local rules cannot resolve. Replies come from the clinic's JSON knowledge base. The CLI and API also run with local rules alone.

## Bookings and notifications

Use the interactive CLI or the [appointment API instructions](docs/booking-and-automation.md) to check a time, review an offer, and confirm a booking. VoiceDesk commits confirmed appointments to SQLite and queues a notification in the same transaction. Optional self-hosted n8n turns that event into a local confirmation notification. Booking stays available while delivery is paused or retrying.

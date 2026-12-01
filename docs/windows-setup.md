# Windows setup and Day 1 verification

## Environment and model setup

1. Install [CPython 3.13 x64](https://www.python.org/downloads/windows/) if you have neither a suitable system Python nor the project-local `.venv`.
2. From a PowerShell terminal in the project root, run `powershell -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1`. The execution policy applies to that process.
3. In VS Code, use **Python: Select Interpreter** and select `.venv\Scripts\python.exe` if you use the Python extension.
4. Optional settings can be copied from `.env.example` to `.env`. The default recognition model is `tiny.en`. For another recognition language, configure both a compatible multilingual model and its language code. After changing models, run `.\.venv\Scripts\python.exe -m backend.app.download_models`.

The Windows x64 setup uses PyAV 18.1.1 because faster-whisper 1.2.1 calls a parameter removed in PyAV 19. Piper uses the 1.8.0 wheel and its CPU provider. If the machine cannot run the native speech libraries, use `-TextOnly`. If the input driver is the problem, try the sample WAV or a valid PCM WAV recorded on another device. [PyAV changelog](https://github.com/PyAV-Org/PyAV/blob/master/CHANGELOG.rst) · [Piper Python API](https://github.com/OHF-Voice/piper1-gpl/blob/v1.8.0/docs/API_PYTHON.md)

## Hardware check

```powershell
.\.venv\Scripts\python.exe -m backend.app.cli --devices
.\.venv\Scripts\python.exe -m backend.app.cli --record 5 --save-reply audio/microphone-reply.wav
```

Say “What are your opening hours on Sunday?” after the recording prompt. Check that the transcript mentions Sunday, the response indicates the clinic is closed on Sunday, and the response plays through the Windows default device. If needed, use `--device <input-index>` with an input device from the list. In Windows **Settings > Privacy & security > Microphone**, verify microphone access for desktop apps. Verify the default output in **Settings > System > Sound**. Try a quiet recording to confirm the CLI returns a no-speech message. Try the following command to isolate transcription and synthesis from both physical devices.

```powershell
.\.venv\Scripts\python.exe -m backend.app.cli --wav sample_data/sunday.wav --no-play --save-reply audio/sample-reply.wav
.\.venv\Scripts\python.exe -m pytest -q
```

The sample WAV was synthesized with Piper using `en_US-hifi_tts_92-medium`, based on Cori Samuel's readings in NVIDIA's Hi-Fi Multi-Speaker English TTS Dataset. The dataset is CC BY 4.0. Use the included sample for a reproducible smoke test. Recognition accuracy on live recordings requires separate evaluation. [Piper voice model card](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/hifi_tts_92/medium/MODEL_CARD) · [Hi-Fi TTS dataset](https://www.openslr.org/109/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

## API smoke test

Start Uvicorn with `.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`. Run the following in another PowerShell terminal.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/chat -Method Post -ContentType application/json -Body '{"text":"How much is dental cleaning?"}'
curl.exe -fsS -H "Content-Type: audio/wav" --data-binary "@sample_data/sunday.wav" http://127.0.0.1:8000/transcribe
curl.exe -fsS -H "Content-Type: audio/wav" --data-binary "@sample_data/sunday.wav" "http://127.0.0.1:8000/voice?speak=false"
```

| Route | Request | Response |
| --- | --- | --- |
| `GET /health` | — | Business name and whether required model files are present |
| `POST /sessions` | — | Session token for the `X-Session-ID` header |
| `POST /chat` | JSON `text`, optional Boolean `speak` | Reply and optional base64 WAV |
| `POST /transcribe` | Raw WAV body | Transcript JSON |
| `POST /synthesize` | JSON `text` | WAV bytes |
| `POST /voice` | Raw WAV body, optional `?speak=false` | Transcript, reply and base64 WAV by default |

Send raw WAV with `Content-Type: audio/wav` at up to 6 MiB and 30 seconds. Use 16-bit PCM, mono or stereo, at 8–48 kHz. Invalid audio and silence produce HTTP 422, oversized input produces 413, and unavailable standalone speech engines produce 503. When synthesis fails during a conversation, the JSON response still includes the text and an `audio_error` field. Keep the API bound to `127.0.0.1` while it has no authentication.

For follow-up questions and optional cloud intent routing, see the [Claude and conversation sessions guide](claude-and-sessions.md).

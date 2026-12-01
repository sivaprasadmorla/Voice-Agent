# VoiceDesk web app

The React application shares the same local FastAPI, SQLite, Whisper, Piper, and optional Claude and n8n integrations as the CLI. The dashboard links to the voice assistant, booking calendar, customer records, conversation history, business knowledge, automation, and settings.

## Start locally

Complete the [Windows setup](windows-setup.md) and use Node.js 22.12 or later. Start FastAPI from the project root in PowerShell.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start the frontend and open [the local Vite URL](http://127.0.0.1:5173/app/).

```powershell
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run dev
```

To run the built web app with one process, use `npm.cmd --prefix frontend run build` and then restart FastAPI. Open [the FastAPI-hosted UI](http://127.0.0.1:8000/app/). The React build uses Vite and Tailwind. [Vite setup](https://vite.dev/guide/) · [Tailwind Vite integration](https://tailwindcss.com/docs/installation/using-vite)

## Try the interface

1. Open **Test receptionist** and send a text question such as “What are your opening hours?” Check the transcript and look for the new conversation on **Overview**.
2. Select **Start recording** and allow microphone access for the local site. Ask a synthetic question, then select **Stop and send**. Use **Mute replies** to control playback. You can also upload `sample_data/sunday.wav` to exercise the voice path with a known sample.
3. Open **Appointments**, select a future clinic day, and use **New appointment**. Choose a service and available time. Enter a synthetic name, review the offer, and confirm it. Check the reference in the calendar and the notification job in **Automation**.
4. Open **Business knowledge** to edit business hours, services and prices, or FAQs. Save the section and ask the receptionist again to verify the update. Each section is validated and saved to its original JSON file.
5. Switch to dark mode from **Settings** or the top bar. At a narrow browser width, use **Open navigation** to reach the same pages.

## Dashboard data and privacy

Conversation totals count sessions with a successful response. Requests without a session token count as individual sessions. The latest turn determines whether a conversation is resolved, pending a booking or staff follow-up, or unresolved. Confirmed appointments count records with confirmed status. Performance cards average measured successful pipeline turns and feature-stage observations. End-to-end timing covers processing inside VoiceDesk, including speech work when requested. It excludes upload, playback, and transcript storage.

The backend stores text transcripts and replies in SQLite by default for conversation review. Set `VOICEDESK_STORE_TRANSCRIPTS=0` in `.env` to record metadata and timing only for new turns. The history API hides stored text in that mode. Existing records remain in SQLite. Raw microphone recordings stay in memory by default. Use synthetic data and keep the development backend bound to `127.0.0.1`. The local admin pages share the same application process.

Run `npm.cmd --prefix frontend test` for frontend interaction tests and `.\.venv\Scripts\python.exe -m pytest -q` for backend tests.

## Telugu browser voice test

When the English, Telugu, and multilingual Whisper `small` models are installed, **Auto** is selected in **Test receptionist**. Ask in English or Telugu, or switch languages between turns. VoiceDesk detects the language of the recording and uses its matching recognizer and voice. The English and Telugu controls are available for manual selection.

In **Test receptionist**, choose **Telugu**. Staff controls use English. If the Telugu models are missing, use the following settings to download them. These settings also make Telugu the browser test's default. The phone menu has its own `VOICEDESK_PHONE_LANGUAGES` setting.

```dotenv
VOICEDESK_WHISPER_MODEL=telugu-small
VOICEDESK_LANGUAGE=te
VOICEDESK_PIPER_VOICE=te_IN-padmavathi-medium
```

```powershell
.\.venv\Scripts\python.exe -m backend.app.download_models
```

Open [the assistant](http://127.0.0.1:8000/app/#assistant) and ask “ఆదివారం క్లినిక్ తెరిచి ఉంటుందా?” You can also upload `sample_data/telugu-sunday.wav`. The sample was synthesized with Piper Padmavathi, trained by PravalX using AI4Bharat IndicVoices-R (CC BY 4.0). Voice recognition uses a Telugu-tuned Whisper Small model from IIT Madras in CTranslate2 INT8 format. Voice recognition and speech synthesis run locally. When enabled, Claude classifies eligible questions that the local rules cannot resolve. [Piper model card](https://huggingface.co/rhasspy/piper-voices/resolve/main/te/te_IN/padmavathi/medium/MODEL_CARD) · [Telugu Whisper Small](https://huggingface.co/vasista22/whisper-telugu-small) · [CTranslate2 conversion](https://huggingface.co/ukta-app/whisper-telugu-ct2)

For a booking, start a conversation and ask “నాకు అపాయింట్‌మెంట్ బుక్ చేయాలి.” Say “ఈరోజు” or “రేపు,” or enter a date as `YYYY-MM-DD`. Use “నా పేరు” before a synthetic customer name and “బుకింగ్ నిర్ధారించండి” to confirm the preview. Write custom FAQ answers and contact instructions in Telugu if you want them read as authored.

# Telugu receptionist voice

## How a reply reaches the speaker

VoiceDesk routes Telugu script and common Romanized Telugu into the Telugu conversation. For the public-information profile, `Receptionist._public_turn` uses the caller’s latest question, recent topics and any pending follow-up. The local index supplies published business facts from `call-answers.json`. When Claude is configured, it writes the Telugu reply and can select a topic in the same request for an ambiguous follow-up. VoiceDesk checks the selected topic, any `required_values`, numeric values and the follow-up format. Published wording remains available when Claude is offline or the response fails validation. Clinical escalation and booking actions use application rules.

The display reply retains the configured details. `VoicePipeline.speech_text` then builds a separate audio input from Telugu numbers and pronunciation rules. The browser `/synthesize` and `/reply-audio` endpoints, the inline voice flow and the phone listener all use that audio input. A business can set `spoken_name_te` in `business.json` while retaining its written name. Add a word to `pronunciations.te.json` in the active knowledge directory after a listening test identifies a pronunciation problem. Keys are the written terms and values are the approved Telugu spellings. Restart the service and re-render prepared clips after an edit.

## Reply instructions

The editable [Telugu prompt](../backend/app/agents/prompts/telugu_receptionist.txt) is used by the connected Claude client. Use conversational Telugu in Telugu script, including when callers type Telugu in Latin letters. Address callers with “మీరు,” “చెప్పండి,” and “చేయగలరా?” Use familiar words such as “ఫోన్ నంబర్.” Keep one or two short thoughts and one question at a time. Preserve names, numbers and qualifiers from the configured facts. Offer the staff’s verified contact details when needed. The Apollo profile provides public information and can share the phone number. It cannot schedule a callback.

## Provider and controls

This workstation uses local ZONOS3-Mini with language `te` and Zyphra’s Telugu preset `Sravya_te_F_1`. The installed speaker embedding matched the published preset byte for byte. The local model weights are Apache 2.0 and synthesis runs without a cloud account. The initial WSL setup and model downloads require internet access. The optional Claude request uses its own configured API account. [ZONOS3 model and terms](https://huggingface.co/Zyphra/ZONOS3-Mini) · [Telugu Sravya preset](https://huggingface.co/Zyphra/ZONOS3-Mini/blob/main/web/voices/Telugu/Sravya_te_F_1.embedding.npy) · [CPU server setup](https://github.com/Zyphra/ZONOS3-Mini/tree/main/servers/ggml)

| Local setting | Effect |
| --- | --- |
| `VOICEDESK_TELUGU_CLONE_EMBEDDING` | Path to the desired Telugu speaker embedding. |
| `VOICEDESK_ZONOS_WARM_DELIVERY` | Enables soft and conversational steering on a server with the official steering bundle. |
| `VOICEDESK_TELUGU_SPEECH_RATE=1.0` | Starts at the voice’s own pace. `0.92` is an audition setting for a slightly slower local delivery. |
| `VOICEDESK_TELUGU_SENTENCE_PAUSE_MS=300` | Gap between prepared ZONOS3 answer and follow-up clips, and between Piper sentences. Live ZONOS3 speech follows punctuation. |
| `VOICEDESK_TELUGU_PIPER_VOICE=te_IN-padmavathi-medium` | Windows-only local option when ZONOS3 and other optional providers are disabled. The Telugu model and phonemizer are both checked. |

If configured ZONOS3 audio fails in the browser, the Telugu transcript stays available and VoiceDesk reports the audio error. Phone playback tries the configured local voice within its response budget and uses Google’s Telugu `Google.te-IN-Chirp3-HD-Kore` through Twilio when needed. These paths use punctuation and sentence gaps for pauses. [Padmavathi model card](https://huggingface.co/rhasspy/piper-voices/blob/main/te/te_IN/padmavathi/medium/MODEL_CARD) · [Twilio Telugu catalog](https://www.twilio.com/docs/voice/twiml/say/text-speech#available-voices-and-languages)

To download Padmavathi and the Telugu speech-recognition model during setup, run this in a separate PowerShell session from the project directory. The initial download requires internet access.

```powershell
$env:VOICEDESK_LANGUAGE = 'te'
$env:VOICEDESK_WHISPER_MODEL = 'telugu-small'
$env:VOICEDESK_TELUGU_PIPER_VOICE = 'te_IN-padmavathi-medium'
.\.venv\Scripts\python.exe -m backend.app.download_models
```

## Test and listen on Windows

From the project directory, with the configured ZONOS3 server running, run these PowerShell commands. The existing workstation uses its local WSL launcher in `.voicedesk-tools/start_zonos.py`. A fresh clone can use the linked CPU server setup or local Piper.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m backend.app.telugu_demo
$demo = Join-Path (Get-Location).Path 'audio\telugu-voice-review'
(New-Object System.Media.SoundPlayer (Join-Path $demo 'number-before.wav')).PlaySync()
(New-Object System.Media.SoundPlayer (Join-Path $demo 'number-after.wav')).PlaySync()
(New-Object System.Media.SoundPlayer (Join-Path $demo 'number-slower.wav')).PlaySync()
Get-Content (Join-Path $demo 'after.json') -Encoding UTF8
```

`before.json` and `after.json` list the same six display inputs, each clip’s exact audio input, voice ID, language and duration. The clarification clip is an additional after sample. `slower.json` records four copies slowed to 0.92× without changing pitch. The 9-to-6 hours, caller name, date, fee, sample callback script and leading-zero number are audition fixtures. Express an actual callback offer solely when the installed workflow can arrange it. Generated WAVs and manifests are local files.

## Listening checklist

- **Pronunciation**. Listen for “లావణ్య” and “నెల్లూరు అపోలో స్పెషాలిటీ హాస్పిటల్స్” as complete names. Ask a native Telugu speaker to review `name-after.wav` and `brand-after.wav`.
- **Phrase breaks and pace**. Listen for a short break after “నమస్కారం,” between complete thoughts, and before a follow-up. The words in “ఉదయం తొమ్మిది గంటల ముప్పై నిమిషాలకు” should flow together.
- **Grammar and word choice**. Check that “చెప్పండి” and “చేయగలరా?” sound courteous and that “ఫోన్ నంబర్” fits the surrounding sentence.
- **Number accuracy**. Ask a native Telugu listener to write down the digits in `number-after.wav`. The expected grouping is `01234 000 000`. In `name-after.wav`, check December 3, 2026, 9:30 a.m., and ₹1,250.

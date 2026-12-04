import argparse
import json
from dataclasses import replace
from pathlib import Path

from .agents.receptionist import Receptionist
from .agents.telugu import for_speech
from .config import Settings
from .services.audio import read_wave
from .services.text_to_speech import TextToSpeech
from .services.voice_pipeline import VoicePipeline
from .services.zonos_speech import ZonosTeluguSpeech


SAMPLES = {
    "greeting": "నమస్కారం! చెప్పండి, మీకు ఏం సహాయం కావాలి?",
    "hours": "మా కార్యాలయం ఉదయం 9 నుంచి సాయంత్రం 6 వరకు తెరిచి ఉంటుంది.",
    "callback": "సరే, మా సిబ్బంది మీకు తిరిగి ఫోన్ చేస్తారు. మీ ఫోన్ నంబర్ చెప్పగలరా?",
    "number": "మీ ఫోన్ నంబర్ 01234 000 000 కదా?",
    "name": "లావణ్య గారు, మీ అపాయింట్‌మెంట్ డిసెంబర్ 3, 2026న ఉదయం 9:30కి. ఫీజు 1,250 రూపాయలు.",
    "brand": "Apollo Specialty Hospitals, Nellore వెబ్‌సైట్‌లో వివరాలు చూడండి.",
    "clarification": "క్షమించండి, చివరి మాట సరిగ్గా వినిపించలేదు. ఇంకోసారి చెప్పగలరా?",
}


def main() -> None:
    parser = argparse.ArgumentParser(description="Render Telugu receptionist audition clips using a local voice.")
    parser.add_argument("--out", type=Path, default=Path("audio/telugu-voice-review"))
    parser.add_argument("--sample", action="append", choices=tuple(SAMPLES), help="Render only these samples")
    args = parser.parse_args()
    settings = replace(Settings.from_env(), language="te", whisper_model="telugu-small")
    voice = VoicePipeline.synthesizer(settings)
    if isinstance(voice, ZonosTeluguSpeech):
        voice_id, language = f"ZONOS3-Mini / {voice.voice_id}", "te"
    elif isinstance(voice, TextToSpeech):
        voice_id, language = f"Piper / {settings.piper_voice_id}", "te-IN"
    else:
        parser.error("The demo uses local ZONOS3 or Piper to avoid billable synthesis.")

    receptionist = Receptionist(settings.knowledge_dir, language="te")
    args.out.mkdir(parents=True, exist_ok=True)
    manifest_path = args.out / "after.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if args.sample and manifest_path.is_file() else {}
    for name in args.sample or SAMPLES:
        display = SAMPLES[name]
        spoken = for_speech(display, receptionist.pronunciations)
        audio = voice.synthesize(spoken)
        wav = read_wave(audio, check_silence=True)
        path = args.out / f"{name}-after.wav"
        path.write_bytes(audio)
        manifest[name] = {
            "input": display, "spoken_text": spoken, "voice": voice_id, "language": language,
            "speed": settings.telugu_speech_rate, "seconds": round(len(wav.pcm) / (wav.rate * wav.channels * 2), 2),
        }
        print(f"{path} ({manifest[name]['seconds']} s)", flush=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

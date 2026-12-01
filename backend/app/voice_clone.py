import argparse
from pathlib import Path

from .config import Settings
from .services.errors import VoiceDeskError
from .services.voice_clone import LocalVoiceClone


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a local preview using the configured voice sample.")
    parser.add_argument("--out", type=Path, required=True, help="Output WAV path")
    parser.add_argument("--text", default="Hello. Thank you for calling. I'm your AI receptionist. How can I help?")
    args = parser.parse_args()
    try:
        settings = Settings.from_env()
        if settings.phone_voice_sample and args.out.resolve() == settings.phone_voice_sample.resolve():
            parser.error("Choose an output path different from the reference recording.")
        audio = LocalVoiceClone(settings).synthesize(args.text)
        args.out.write_bytes(audio)
    except (OSError, ValueError, VoiceDeskError) as exc:
        parser.exit(1, f"Voice preview could not be generated: {exc}\n")
    print(f"Saved voice preview to {args.out}.")


if __name__ == "__main__":
    main()

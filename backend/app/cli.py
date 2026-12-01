import argparse
import logging
import sys
from pathlib import Path

from .config import MAX_AUDIO_BYTES, MAX_TEXT_LENGTH, Settings
from .services.errors import AudioTooLarge, VoiceDeskError
from .services.recorder import list_devices, play, record
from .services.voice_pipeline import Turn, VoicePipeline


def print_turn(turn: Turn, output: Path | None, *, playback: bool) -> None:
    print(f"You: {turn.transcript}")
    print(f"VoiceDesk AI: {turn.reply.message}")
    if turn.audio_error:
        print(turn.audio_error, file=sys.stderr)
    if turn.audio is not None:
        if output is not None:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(turn.audio)
            print(f"Saved reply to {output}")
        if playback:
            play(turn.audio)


def main() -> int:
    parser = argparse.ArgumentParser(description="Try the local VoiceDesk AI receptionist.")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--text", help="Send one text message.")
    inputs.add_argument("--wav", type=Path, help="Transcribe a local WAV and answer.")
    inputs.add_argument("--record", type=float, metavar="SECONDS", help="Capture one microphone turn.")
    inputs.add_argument("--devices", action="store_true", help="List Windows audio devices.")
    parser.add_argument("--device", type=int, help="Use this input device index with --record.")
    parser.add_argument("--speak", action="store_true", help="Read replies aloud in text mode.")
    parser.add_argument("--no-play", action="store_true", help="Skip speaker playback.")
    parser.add_argument("--save-reply", type=Path, metavar="WAV", help="Save synthesized audio to a WAV file.")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")

    try:
        if args.devices:
            print(list_devices() or "No audio devices found.")
            return 0
        pipeline = VoicePipeline.from_settings(Settings.from_env())
        print(pipeline.receptionist.greeting, flush=True)
        is_voice = args.wav is not None or args.record is not None
        speak = args.speak or args.save_reply is not None or (is_voice and not args.no_play)
        if args.wav is not None:
            with args.wav.open("rb") as stream:
                data = stream.read(MAX_AUDIO_BYTES + 1)
            if len(data) > MAX_AUDIO_BYTES:
                raise AudioTooLarge("WAV audio must be at most 6 MiB.")
            turn = pipeline.voice(data, speak=speak)
        elif args.record is not None:
            print(f"Recording for {args.record:g} seconds. Speak now.", flush=True)
            turn = pipeline.voice(record(args.record, args.device), speak=speak)
        elif args.text is not None:
            if not 1 <= len(args.text.strip()) <= MAX_TEXT_LENGTH:
                parser.error(f"Text must have 1–{MAX_TEXT_LENGTH} characters.")
            turn = pipeline.text(args.text.strip(), speak=speak)
        else:
            print("Type a question or press Enter to exit.")
            session_id = pipeline.receptionist.sessions.create()
            while text := input("> ").strip():
                if len(text) > MAX_TEXT_LENGTH:
                    print(f"Text must have at most {MAX_TEXT_LENGTH} characters.", file=sys.stderr)
                    continue
                turn = pipeline.text(text, speak=speak, session_id=session_id)
                print_turn(turn, args.save_reply, playback=not args.no_play)
            return 0
        print_turn(turn, args.save_reply, playback=not args.no_play)
    except (EOFError, KeyboardInterrupt):
        return 0
    except (OSError, ValueError, VoiceDeskError) as exc:
        print(f"VoiceDesk AI: {exc}", file=sys.stderr)
        return 1
    return int(args.save_reply is not None and turn.audio is None)


if __name__ == "__main__":
    raise SystemExit(main())

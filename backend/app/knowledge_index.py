import argparse
from dataclasses import replace
from pathlib import Path

from .config import Settings
from .schemas.knowledge import CallAnswers
from .services.knowledge_index import MODEL_FILES, MODEL_ID, MODEL_REVISION, Embeddings, KnowledgeIndex
from .services.errors import SpeechUnavailable


def main() -> None:
    parser = argparse.ArgumentParser(description="Set up the local semantic index for public business answers.")
    parser.add_argument("--download-model", action="store_true")
    parser.add_argument("--import-answers", type=Path, help="Replace the index with a CallAnswers JSON file")
    parser.add_argument("--warm-replies", action="store_true", help="Render and cache the approved Telugu replies")
    args = parser.parse_args()
    if not args.download_model and args.import_answers is None and not args.warm_replies:
        parser.error("Choose --download-model, --import-answers or --warm-replies.")
    settings = Settings.from_env()
    try:
        if args.download_model:
            from huggingface_hub import hf_hub_download

            for name in MODEL_FILES:
                hf_hub_download(MODEL_ID, name, revision=MODEL_REVISION, local_dir=settings.embedding_model_dir)
            print("Local embedding model ready.")
        index = KnowledgeIndex(settings.knowledge_index_path, Embeddings(settings.embedding_model_dir, settings.cpu_threads))
        if args.import_answers is not None:
            entries = CallAnswers.model_validate_json(args.import_answers.read_text(encoding="utf-8"))
            index.replace(entries)
            print(f"Indexed {len(entries.answers)} answers.")
        if args.warm_replies:
            from .agents.public_dialogue import ACKNOWLEDGEMENT, CLARIFICATION, answer_message
            from .agents.tenglish import format_reply
            from .services.voice_pipeline import VoicePipeline
            from .services.zonos_speech import ZonosTeluguSpeech

            pipeline = VoicePipeline.from_settings(replace(settings, language="te", whisper_model="telugu-small"))
            if not pipeline.receptionist.business.public_information_only or not isinstance(pipeline.tts, ZonosTeluguSpeech):
                raise ValueError("Warming replies requires a public-information profile using ZONOS3.")
            entries = [item for item in index.entries().answers if item.language == "te"]
            topics = index.topics("te")
            variants = {}
            for entry in entries:
                message, offered = answer_message(entry, topics)
                variants[(entry.answer, entry.question)] = None
                if offered:
                    variants[(message, entry.question)] = (entry.answer, entry.follow_up.question)
            variants.update({
                (pipeline.receptionist.phone_greeting, ""): None,
                (ACKNOWLEDGEMENT["te"], ""): None,
                (CLARIFICATION["te"], ""): None,
            })
            def prepare(message: str, question: str) -> str:
                reply = format_reply(message, question=question, browser_delivery=True) if settings.reply_style == "tenglish" else message
                return pipeline.speech_text(reply)

            for i, ((message, question), parts) in enumerate(variants.items(), start=1):
                clips = tuple(prepare(part, question) for part in parts) if parts is not None else None
                pipeline.tts.cache_wave(prepare(message, question), parts=clips)
                print(f"Ready {i}/{len(variants)} public replies.", flush=True)
    except (OSError, ValueError, RuntimeError, ImportError, SpeechUnavailable) as exc:
        parser.exit(1, f"Knowledge index setup failed: {exc}\n")


if __name__ == "__main__":
    main()

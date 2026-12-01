import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

from ..schemas.knowledge import CallAnswer, CallAnswers

MODEL_ID = "intfloat/multilingual-e5-small"
MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
MODEL_FILES = ("onnx/model_qint8_avx512_vnni.onnx", "onnx/tokenizer.json")
INDEX_FORMAT = f"{MODEL_ID}@{MODEL_REVISION}:e5-mean-v1"
logger = logging.getLogger(__name__)


class Embeddings:
    def __init__(self, directory: Path, cpu_threads: int):
        self.directory = directory
        self.cpu_threads = cpu_threads
        self._engine = None
        self._lock = Lock()

    @property
    def ready(self) -> bool:
        return all((self.directory / name).is_file() for name in MODEL_FILES)

    def encode(self, texts: list[str]):
        import numpy as np

        with self._lock:
            if self._engine is None:
                if not self.ready:
                    raise FileNotFoundError("Install the multilingual embedding model first.")
                import onnxruntime as ort
                from tokenizers import Tokenizer

                options = ort.SessionOptions()
                options.intra_op_num_threads = self.cpu_threads
                options.inter_op_num_threads = 1
                session = ort.InferenceSession(
                    str(self.directory / MODEL_FILES[0]), sess_options=options, providers=["CPUExecutionProvider"],
                )
                tokenizer = Tokenizer.from_file(str(self.directory / MODEL_FILES[1]))
                tokenizer.enable_truncation(max_length=512)
                tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
                self._engine = session, tokenizer
            session, tokenizer = self._engine
        encoded = tokenizer.encode_batch(texts)
        attention = np.asarray([item.attention_mask for item in encoded], dtype=np.int64)
        fields = {
            "input_ids": np.asarray([item.ids for item in encoded], dtype=np.int64),
            "attention_mask": attention,
            "token_type_ids": np.asarray([item.type_ids for item in encoded], dtype=np.int64),
        }
        output, = session.run(["last_hidden_state"], {item.name: fields[item.name] for item in session.get_inputs()})
        weighted = (output * attention[..., None]).sum(axis=1) / attention.sum(axis=1, keepdims=True)
        return (weighted / np.linalg.norm(weighted, axis=1, keepdims=True)).astype(np.float32)


class KnowledgeIndex:
    def __init__(self, path: Path, model: Embeddings):
        self.path = path
        self.model = model
        self._lock = Lock()
        self._stamp = None
        self._snapshot = CallAnswers(answers=[]), None

    def _read(self):
        with self._lock:
            try:
                stat = self.path.stat()
            except FileNotFoundError:
                self._stamp = None
                self._snapshot = CallAnswers(answers=[]), None
                return self._snapshot
            stamp = stat.st_mtime_ns, stat.st_size, stat.st_ino
            if self._stamp != stamp:
                import numpy as np

                with np.load(self.path, allow_pickle=False) as index:
                    if index["format"].item() != INDEX_FORMAT:
                        raise ValueError("Rebuild the knowledge index for the configured embedding model.")
                    entries = CallAnswers.model_validate_json(index["answers"].item())
                    vectors = index["vectors"]
                    if vectors.shape != (len(entries.answers), 384) or not np.isfinite(vectors).all():
                        raise ValueError("The knowledge index contains invalid vectors.")
                self._snapshot = entries, vectors
                self._stamp = stamp
            return self._snapshot

    def entries(self) -> CallAnswers:
        return self._read()[0]

    def topics(self, language: str) -> dict[str, CallAnswer]:
        try:
            return {item.topic: item for item in self.entries().answers if item.language == language and item.topic}
        except (OSError, ValueError, KeyError, ImportError) as exc:
            logger.warning("event=knowledge_topics_unavailable error=%s", type(exc).__name__)
            return {}

    def warm(self) -> None:
        try:
            if self.model.ready and self.entries().answers:
                self.model.encode(["query: hospital information"])
        except Exception as exc:
            logger.warning("event=knowledge_warmup_failed error=%s", type(exc).__name__)

    def replace(self, entries: CallAnswers) -> None:
        import numpy as np

        keys = {(item.language, " ".join(item.question.casefold().split())) for item in entries.answers}
        if len(keys) != len(entries.answers):
            raise ValueError("Each question must be unique within its language.")
        topics = [(item.language, item.topic) for item in entries.answers if item.topic]
        if len(set(topics)) != len(topics):
            raise ValueError("Each conversation topic must be unique within its language.")
        passages = [
            "passage: " + "\n".join((item.question, *item.aliases, item.answer)) for item in entries.answers
        ]
        batches = [self.model.encode(passages[i:i + 16]) for i in range(0, len(passages), 16)]
        vectors = np.vstack(batches) if batches else np.empty((0, 384), dtype=np.float32)
        if vectors.shape != (len(entries.answers), 384) or not np.isfinite(vectors).all():
            raise ValueError("The embedding model returned invalid vectors.")

        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = None
            try:
                with NamedTemporaryFile(dir=self.path.parent, suffix=".tmp", delete=False) as destination:
                    temporary = Path(destination.name)
                    np.savez_compressed(destination, format=INDEX_FORMAT, answers=entries.model_dump_json(), vectors=vectors)
                os.replace(temporary, self.path)
                self._stamp = None
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)

    def answer(self, query: str, language: str, *, exact_only: bool = False) -> CallAnswer | None:
        try:
            entries, vectors = self._read()
            choices = [i for i, entry in enumerate(entries.answers) if entry.language == language]
            def normalized(text: str) -> str:
                return " ".join(text.casefold().replace("\u200c", "").split()).rstrip(" .?!")

            text = normalized(query)
            for index in choices:
                entry = entries.answers[index]
                if any(normalized(phrase) == text for phrase in (entry.question, *entry.aliases)):
                    return entry
            if exact_only or not choices or not self.model.ready:
                return None
            query_vector, = self.model.encode([f"query: {query}"])
            scores = vectors[choices] @ query_vector
            ranked = sorted(zip(scores, choices), reverse=True)
            score, selected = ranked[0]
            answer = entries.answers[selected]
            next_score = next((rank for rank, position in ranked[1:] if entries.answers[position].answer != answer.answer), 0)
            if score >= 0.84 and score - next_score >= 0.025:
                return answer
        except Exception as exc:
            logger.warning("event=knowledge_search_unavailable error=%s", type(exc).__name__)
        return None

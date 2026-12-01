from collections.abc import Iterator
from fractions import Fraction


class SpeechTempo:
    """Slow PCM speech without lowering the speaker's pitch."""

    def __init__(self, rate: int, channels: int, sample_format: str, tempo: float):
        from av import AudioFrame
        from av.filter import Graph

        self._frame_type = AudioFrame
        self._rate = rate
        self._layout = "mono" if channels == 1 else "stereo"
        self._format = sample_format
        self._frame_bytes = channels * (2 if sample_format == "s16" else 4)
        self._pending = b""
        self._offset = 0
        graph = Graph()
        graph.link_nodes(
            graph.add_abuffer(sample_rate=rate, format=sample_format, layout=self._layout, time_base=Fraction(1, rate)),
            graph.add("atempo", str(tempo)),
            graph.add("abuffersink"),
        )
        graph.configure()
        self._graph = graph

    def feed(self, pcm: bytes) -> Iterator[bytes]:
        data = self._pending + pcm
        size = len(data) - len(data) % self._frame_bytes
        self._pending = data[size:]
        if size:
            frame = self._frame_type(format=self._format, layout=self._layout, samples=size // self._frame_bytes)
            frame.sample_rate = self._rate
            frame.pts = self._offset
            self._offset += frame.samples
            frame.planes[0].update(data[:size])
            self._graph.push(frame)
            yield from self._read_available()

    def finish(self) -> Iterator[bytes]:
        if self._pending:
            raise ValueError("Audio ended in the middle of a PCM frame.")
        self._graph.push(None)
        yield from self._read_available()

    def _read_available(self) -> Iterator[bytes]:
        while True:
            try:
                frame = self._graph.pull()
            except (BlockingIOError, EOFError):
                return
            yield bytes(frame.planes[0])[:frame.samples * self._frame_bytes]

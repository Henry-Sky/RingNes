"""Bounded PCM transport, optional PortAudio output, and stdlib WAV export.

The APU never imports a device library. The sounddevice callback is the
playback thread: it only copies precomputed samples, never clocks emulation.
"""

from array import array
import sys
import threading
import wave

from apu import SAMPLE_RATE


class PcmQueue:
    """Single PCM16 mono ring. Writes are all-or-nothing, reads pad silence."""

    def __init__(self, capacity_frames=4096):
        if not isinstance(capacity_frames, int) or capacity_frames < 1:
            raise ValueError('PCM queue capacity must be positive')
        self._data = bytearray(capacity_frames * 2)
        self._silence = bytes(len(self._data))
        self._read = self._write = self._used = 0
        self._lock = threading.Lock()

    @property
    def queued_frames(self):
        with self._lock:
            return self._used // 2

    def clear(self):
        with self._lock:
            self._read = self._write = self._used = 0

    def write(self, pcm):
        data = memoryview(pcm).cast('B')
        if len(data) % 2:
            raise ValueError('PCM16 data must contain complete samples')
        with self._lock:
            size = len(data)
            if size > len(self._data) - self._used:
                return False
            first = min(size, len(self._data) - self._write)
            self._data[self._write:self._write + first] = data[:first]
            self._data[:size - first] = data[first:]
            self._write = (self._write + size) % len(self._data)
            self._used += size
            return True

    def read_into(self, output, minimum_frames=0):
        target = memoryview(output).cast('B')
        if len(target) % 2:
            raise ValueError('PCM16 output must contain complete samples')
        for offset in range(0, len(target), len(self._silence)):
            count = min(len(self._silence), len(target) - offset)
            target[offset:offset + count] = self._silence[:count]
        # The device callback must not wait behind a producer or a reset.
        if not self._lock.acquire(False):
            return 0
        try:
            if self._used < minimum_frames * 2:
                return 0
            size = min(len(target), self._used)
            first = min(size, len(self._data) - self._read)
            target[:first] = self._data[self._read:self._read + first]
            target[first:size] = self._data[:size - first]
            self._read = (self._read + size) % len(self._data)
            self._used -= size
            return size // 2
        finally:
            self._lock.release()


class AudioPlayer:
    """Device owner in the core process; accepts precomputed little-endian PCM."""

    def __init__(self, sample_rate=SAMPLE_RATE, block_frames=480,
                 capacity_frames=4096, stream_factory=None):
        if not isinstance(block_frames, int) or block_frames < 1:
            raise ValueError('Audio block size must be positive')
        if capacity_frames < block_frames * 3:
            raise ValueError('Audio queue must hold at least three blocks')
        self.sample_rate = sample_rate
        self.block_frames = block_frames
        self.target_frames = block_frames * 2
        self.queue = PcmQueue(capacity_frames)
        self._factory = stream_factory
        self._stream = None
        self._paused = True
        self._primed = False
        self.underruns = 0
        self.error = None

    @property
    def queued_frames(self):
        return self.queue.queued_frames

    def _callback(self, output, frames, timing, status):
        try:
            minimum = self.target_frames if not self._primed else 0
            count = self.queue.read_into(output, minimum_frames=minimum)
            if self._primed and count < frames:
                self.underruns += 1
            self._primed = count == frames
            if status.output_underflow:
                self.underruns += 1
        except Exception as error:
            memoryview(output).cast('B')[:] = bytes(len(output))
            self.error = str(error)

    def start(self):
        if self._stream is not None:
            raise RuntimeError('Audio output has already been started')
        factory = self._factory
        if factory is None:
            try:
                import sounddevice
            except ImportError as error:
                raise RuntimeError(
                    'Audio playback requires uv sync; '
                    'use --no-audio for silent emulation') from error
            factory = sounddevice.RawOutputStream
        try:
            self._stream = factory(
                samplerate=self.sample_rate, channels=1, dtype='int16',
                blocksize=self.block_frames, latency='low',
                callback=self._callback)
            self._stream.start()
            self._paused = False
        except Exception as error:
            self.close()
            raise RuntimeError(f'Cannot start audio output: {error}') from error

    def submit(self, pcm):
        if sys.byteorder != 'little':
            native = array('h')
            native.frombytes(pcm)
            native.byteswap()
            pcm = native.tobytes()
        return self.queue.write(pcm)

    def set_paused(self, paused):
        self._stream.abort()  # Wait for the callback before discarding old data.
        self.queue.clear()
        self._primed = False
        self._paused = bool(paused)
        if not self._paused:
            self._stream.start()

    def check_error(self):
        if self.error:
            raise RuntimeError(f'Audio playback failed: {self.error}')
        if not self._paused and not self._stream.active:
            raise RuntimeError('Audio output stopped unexpectedly')

    def close(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.abort()
            finally:
                stream.close()
        self.queue.clear()
        self._paused = True
        self._primed = False


class WaveSink:
    """Streaming WAV output. Input is mono signed PCM16 little-endian."""

    def __init__(self, path, sample_rate=SAMPLE_RATE):
        self._file = wave.open(str(path), 'wb')
        self._file.setnchannels(1)
        self._file.setsampwidth(2)
        self._file.setframerate(sample_rate)

    def write(self, pcm):
        if len(pcm) % 2:
            raise ValueError('PCM16 data must contain complete samples')
        self._file.writeframesraw(pcm)

    def close(self):
        self._file.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

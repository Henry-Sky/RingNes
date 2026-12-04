"""PCM FIFO, device callback and WAV transport without requiring a sound card."""

from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

from audio import AudioPlayer, PcmQueue, WaveSink
from tests.run_apu_audio import render


def pcm(*samples):
    return struct.pack('<' + 'h' * len(samples), *samples)


class PcmQueueTests(unittest.TestCase):
    def test_fifo_wrap_and_partial_reads_pad_silence(self):
        queue = PcmQueue(4)
        self.assertTrue(queue.write(pcm(1, 2, 3)))
        output = bytearray(4)
        self.assertEqual(queue.read_into(output), 2)
        self.assertEqual(bytes(output), pcm(1, 2))
        self.assertTrue(queue.write(pcm(4, 5, 6)))
        output = bytearray(10)
        self.assertEqual(queue.read_into(output), 4)
        self.assertEqual(bytes(output), pcm(3, 4, 5, 6, 0))
        self.assertEqual(queue.queued_frames, 0)

    def test_full_queue_rejects_whole_block_without_overwriting_data(self):
        queue = PcmQueue(2)
        self.assertTrue(queue.write(pcm(1, 2)))
        self.assertFalse(queue.write(pcm(3)))
        output = bytearray(4)
        queue.read_into(output)
        self.assertEqual(bytes(output), pcm(1, 2))

    def test_callback_never_waits_for_contended_lock(self):
        queue = PcmQueue(2)
        queue.write(pcm(1, 2))
        output = bytearray(b'xxxx')
        with queue._lock:
            self.assertEqual(queue.read_into(output), 0)
        self.assertEqual(output, bytes(4))
        self.assertEqual(queue.queued_frames, 2)

    def test_prebuffer_gate_and_clear(self):
        queue = PcmQueue(4)
        queue.write(pcm(1))
        output = bytearray(2)
        self.assertEqual(queue.read_into(output, minimum_frames=2), 0)
        self.assertEqual(queue.queued_frames, 1)
        queue.clear()
        self.assertEqual(queue.queued_frames, 0)
        self.assertTrue(queue.write(pcm(2, 3, 4, 5)))

    def test_invalid_capacity_and_incomplete_samples_are_rejected(self):
        with self.assertRaises(ValueError):
            PcmQueue(0)
        queue = PcmQueue(4)
        with self.assertRaises(ValueError):
            queue.write(b'x')
        with self.assertRaises(ValueError):
            queue.read_into(bytearray(1))


class AudioPlayerTests(unittest.TestCase):
    def setUp(self):
        self.factory = Mock()
        self.stream = self.factory.return_value
        self.stream.active = True
        self.player = AudioPlayer(block_frames=4, capacity_frames=16,
                                  stream_factory=self.factory)
        self.addCleanup(self.player.close)
        self.player.start()
        self.status = SimpleNamespace(output_underflow=False)

    def callback(self):
        output = bytearray(8)
        self.player._callback(output, 4, None, self.status)
        return bytes(output)

    def test_device_contract_and_prebuffer_then_ordered_playback(self):
        self.factory.assert_called_once_with(
            samplerate=48000, channels=1, dtype='int16', blocksize=4,
            latency='low', callback=self.player._callback)
        self.player.submit(pcm(1, 2, 3, 4))
        self.assertEqual(self.callback(), pcm(0, 0, 0, 0))
        self.assertEqual(self.player.queued_frames, 4)
        self.player.submit(pcm(5, 6, 7, 8))
        self.assertEqual(self.callback(), pcm(1, 2, 3, 4))
        self.assertEqual(self.callback(), pcm(5, 6, 7, 8))
        self.assertEqual(self.callback(), pcm(0, 0, 0, 0))
        self.assertEqual(self.player.underruns, 1)
        self.callback()
        self.assertEqual(self.player.underruns, 1)  # Wait for fresh prebuffer.

    def test_pause_and_resume_discard_old_audio_and_reprime(self):
        self.player.submit(pcm(*range(8)))
        self.player.set_paused(True)
        self.assertEqual(self.player.queued_frames, 0)
        self.stream.abort.assert_called_once()
        self.player.set_paused(False)
        self.assertEqual(self.stream.start.call_count, 2)
        self.assertEqual(self.callback(), bytes(8))

    def test_close_is_idempotent_and_cleans_device(self):
        self.player.close()
        self.player.close()
        self.stream.close.assert_called_once()
        self.assertEqual(self.player.queued_frames, 0)

    def test_callback_errors_fill_silence_and_are_reported_outside_callback(self):
        self.player.queue.read_into = Mock(side_effect=ValueError('broken buffer'))
        self.assertEqual(self.callback(), bytes(8))
        with self.assertRaisesRegex(RuntimeError, 'broken buffer'):
            self.player.check_error()

    def test_device_stoppage_is_reported_but_intentional_pause_is_allowed(self):
        self.stream.active = False
        with self.assertRaisesRegex(RuntimeError, 'stopped unexpectedly'):
            self.player.check_error()
        self.player.set_paused(True)
        self.player.check_error()

    def test_device_start_failure_closes_partial_stream(self):
        factory = Mock()
        factory.return_value.start.side_effect = RuntimeError('device unavailable')
        player = AudioPlayer(stream_factory=factory)
        with self.assertRaisesRegex(RuntimeError, 'device unavailable'):
            player.start()
        factory.return_value.close.assert_called_once()

    def test_missing_optional_dependency_reports_install_command(self):
        with patch.dict('sys.modules', {'sounddevice': None}):
            with self.assertRaisesRegex(RuntimeError, 'uv sync'):
                AudioPlayer().start()


class WaveSinkTests(unittest.TestCase):
    def test_generated_tone_renderer_produces_expected_sample_count(self):
        with tempfile.TemporaryDirectory() as directory:
            report = render(Path(directory) / 'tone.wav', seconds=0.01,
                            channel='pulse1')
        self.assertEqual(report['samples'], 480)
        self.assertEqual(report['samples'], report['expected_samples'])
        self.assertGreater(report['peak'], 0)

    def test_wav_header_and_sample_bytes_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.wav'
            with WaveSink(path) as sink:
                sink.write(pcm(-32768, -1))
                sink.write(pcm(0, 32767))
            with wave.open(str(path), 'rb') as source:
                self.assertEqual((source.getnchannels(), source.getsampwidth(),
                                  source.getframerate(), source.getnframes()),
                                 (1, 2, 48000, 4))
                self.assertEqual(source.readframes(4), pcm(-32768, -1, 0, 32767))

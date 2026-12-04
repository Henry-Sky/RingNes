"""IRQ integration using real CPU/Bus and a generated cartridge fixture."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bus import Bus
from cartridge import Cartridge
from Mapper.mapper_000 import Mapper_000
from cpu import Flags


class IrqFixtureMapper(Mapper_000):
    """Test-only level source, acknowledged by a CPU write to $8000."""

    def __init__(self):
        super().__init__(1, 0)
        self.active = False
        self.clear_calls = 0
        self.acknowledgements = 0

    def irqState(self):
        return self.active

    def irqClear(self):
        self.clear_calls += 1
        self.active = False

    def cpuMapWrite(self, addr, data):
        if addr == 0x8000:
            self.active = False
            self.acknowledgements += 1
            return True, 0xFFFFFFFF
        return super().cpuMapWrite(addr, data)


class BusIrqTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "generated.nes"
        self.prepare_bus()

    def prepare_bus(self, irq_handler=b"\x40"):
        prg = bytearray([0xEA]) * 16384
        prg[:2] = bytes([0xA9, 0x42])  # LDA #$42 at $8000.
        prg[0x100] = 0x40  # NMI: RTI at $8100.
        prg[0x200:0x200 + len(irq_handler)] = irq_handler
        prg[-6:] = bytes([0, 0x81, 0, 0x80, 0, 0x82])
        self.path.write_bytes(b"NES\x1a" + bytes([1, 0]) + bytes(10) + prg)
        cart = Cartridge(self.path)
        self.mapper = IrqFixtureMapper()
        cart.pMapper = self.mapper
        self.bus = Bus()
        self.bus.insertCartridge(cart)
        # These tests isolate CPU interrupt arbitration from PPU timing.
        clock = patch.object(self.bus.ppu, "clock")
        clock.start()
        self.addCleanup(clock.stop)
        self.bus.reset()
        self.cpu_cycles(8)  # Consume reset's existing eight-cycle delay.
        self.bus.cpu.status = Flags.U.value

    def cpu_cycles(self, count=1):
        for _ in range(count * 3):
            self.bus.clock()

    def finish_instruction(self):
        for _ in range(16):
            if self.bus.cpu.complete():
                return
            self.cpu_cycles()
        self.fail("Instruction did not complete")

    def raise_apu_irq(self):
        # Isolate arbitration by advancing the real sequencer to its IRQ
        # window while leaving the CPU at a known instruction boundary.
        while not self.bus.apu.frame_irq:
            self.bus.apu.clock()
        for _ in range(4):
            self.bus.apu.clock()

    def test_apu_irq_waits_for_boundary_and_cpu_entry_does_not_ack_it(self):
        self.cpu_cycles()  # Begin the two-cycle LDA.
        self.raise_apu_irq()
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8200)
        self.assertTrue(self.bus.apu.irq)
        self.assertFalse(self.mapper.active)

    def test_status_read_acknowledges_apu_but_not_mapper_irq(self):
        self.raise_apu_irq()
        self.mapper.active = True
        self.assertEqual(self.bus.cpuRead(0x4015, False) & 0x40, 0x40)
        self.assertFalse(self.bus.apu.irq)
        self.assertTrue(self.mapper.active)
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8200)
        self.assertEqual(self.mapper.clear_calls, 0)

    def test_apu_irq_masked_then_acknowledged_is_not_queued(self):
        self.bus.cpu.status |= Flags.I.value
        self.raise_apu_irq()
        self.cpu_cycles(2)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        self.bus.cpuRead(0x4015, False)
        self.bus.cpu.status &= ~Flags.I.value
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8003)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)

    def test_apu_irq_is_generated_during_dma_and_serviced_afterwards(self):
        while self.bus.apu.frame_cycle < 29826:
            self.bus.apu.clock()
        self.bus.cpuWrite(0x4014, 2)
        for _ in range(1600):
            self.bus.clock()
            if not self.bus.dma_transfer:
                break
        self.assertFalse(self.bus.dma_transfer)
        self.assertTrue(self.bus.apu.frame_irq)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8200)

    def test_nmi_has_priority_over_apu_irq_without_acknowledging_it(self):
        self.raise_apu_irq()
        self.bus.ppu.nmi = True
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8100)
        self.assertTrue(self.bus.apu.irq)
        self.finish_instruction()
        self.cpu_cycles()  # NMI handler RTI.
        self.finish_instruction()
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8200)

    def test_irq_waits_for_instruction_boundary_and_cpu_clock_slot(self):
        self.bus.clock()  # Begin LDA; its final cycle has not run.
        self.mapper.active = True
        for _ in range(2):  # PPU-only slots must not interrupt the CPU.
            self.bus.clock()
            self.assertEqual(self.bus.cpu.stkp, 0xFD)
        self.bus.clock()  # Finish LDA without overwriting its remaining cycle.
        self.assertTrue(self.bus.cpu.complete())
        self.assertEqual(self.bus.cpu.pc, 0x8002)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        for _ in range(3):
            self.bus.clock()
        self.assertEqual(self.bus.cpu.pc, 0x8200)
        self.assertEqual(self.bus.cpu.stkp, 0xFA)
        self.assertTrue(self.mapper.active)
        self.assertEqual(self.mapper.clear_calls, 0)

    def test_masked_irq_remains_asserted_and_runs_after_unmasking(self):
        self.bus.cpu.status |= Flags.I.value
        self.mapper.active = True
        self.cpu_cycles(6)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        self.assertTrue(self.mapper.active)
        self.assertEqual(self.mapper.clear_calls, 0)
        self.finish_instruction()
        self.bus.cpu.status &= ~Flags.I.value
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8200)
        self.assertEqual(self.bus.cpu.stkp, 0xFA)

    def test_reset_masks_an_already_asserted_irq_without_clearing_source(self):
        self.mapper.active = True
        self.bus.reset()
        self.cpu_cycles(12)
        self.assertTrue(self.bus.cpu.status & Flags.I.value)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        self.assertTrue(self.mapper.active)
        self.assertEqual(self.mapper.clear_calls, 0)

    def test_deasserted_irq_is_not_queued_after_unmasking(self):
        self.bus.cpu.status |= Flags.I.value
        self.mapper.active = True
        self.cpu_cycles(2)  # LDA completes with IRQ masked.
        self.mapper.active = False
        self.bus.cpu.status &= ~Flags.I.value
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8003)  # Execute NOP, not IRQ.
        self.assertEqual(self.bus.cpu.stkp, 0xFD)

    def test_irq_waits_through_dma(self):
        self.mapper.active = True
        self.bus.cpuWrite(0x4014, 2)
        for _ in range(1600):
            self.bus.clock()
            if not self.bus.dma_transfer:
                break
        self.assertFalse(self.bus.dma_transfer)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        self.assertTrue(self.mapper.active)
        self.assertEqual(self.mapper.clear_calls, 0)
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8200)
        self.assertEqual(self.bus.cpu.stkp, 0xFA)

    def test_nmi_has_priority_and_keeps_irq_available_after_rti(self):
        self.mapper.active = True
        self.bus.ppu.nmi = True
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8100)
        self.assertEqual(self.bus.cpu.stkp, 0xFA)
        self.assertTrue(self.mapper.active)
        self.assertEqual(self.mapper.clear_calls, 0)
        self.finish_instruction()  # Complete NMI entry.
        self.cpu_cycles()  # Execute NMI handler's RTI.
        self.finish_instruction()
        self.assertEqual(self.bus.cpu.pc, 0x8000)
        self.assertFalse(self.bus.cpu.status & Flags.I.value)
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8200)

    def test_unacknowledged_irq_retriggers_after_rti(self):
        self.mapper.active = True
        self.cpu_cycles()
        self.assertEqual(self.bus.cpuRead(0x1FB, True), 0x20)
        self.assertTrue(self.bus.cpu.status & Flags.I.value)
        self.finish_instruction()
        self.cpu_cycles()  # RTI restores I=0 and the interrupted PC.
        self.finish_instruction()
        self.assertEqual(self.bus.cpu.pc, 0x8000)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)
        self.cpu_cycles()
        self.assertEqual(self.bus.cpu.pc, 0x8200)
        self.assertEqual(self.bus.cpu.stkp, 0xFA)
        self.assertTrue(self.mapper.active)
        self.assertEqual(self.mapper.clear_calls, 0)

    def test_handler_acknowledgement_clears_source_without_changing_rom(self):
        self.prepare_bus(b"\xa9\x00\x8d\x00\x80\x40")  # LDA; STA $8000; RTI.
        self.mapper.active = True
        self.cpu_cycles()
        self.finish_instruction()
        self.cpu_cycles(2)  # Handler LDA.
        self.cpu_cycles(4)  # Handler STA acknowledges the source.
        self.assertFalse(self.mapper.active)
        self.assertEqual(self.mapper.acknowledgements, 1)
        self.assertEqual(self.mapper.clear_calls, 0)
        self.assertEqual(self.bus.cpuRead(0x8000, True), 0xA9)
        self.cpu_cycles(6)  # Handler RTI.
        self.assertEqual(self.bus.cpu.pc, 0x8000)
        self.cpu_cycles()  # Resume LDA instead of re-entering IRQ.
        self.assertEqual(self.bus.cpu.pc, 0x8002)
        self.assertEqual(self.bus.cpu.stkp, 0xFD)

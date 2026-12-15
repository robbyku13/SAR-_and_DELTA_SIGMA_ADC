# SPDX-FileCopyrightText: © 2026 Robby Kurniawan Harahap
# SPDX-License-Identifier: Apache-2.0
#
# Testbench for tt_um_robbyku13_dual_adc (SAR ADC + delta-sigma ADC + test generator
# + G.711 mu-law encoder).
#
# The analog parts that live OUTSIDE the chip are modelled in Python:
#   SAR: ideal 10-bit DAC + comparator  ->  comp = 1 when vin > dac_code
#        (vin is expressed in LSB units: 0.0 .. 1024.0)
#   Delta-sigma: RC integrator (two equal resistors from Vin and DS_FB to a
#        node, capacitor to GND) + comparator against Vref = VDD/2.
#        Voltages are normalised to VDD (0.0 .. 1.0); the RC time constant
#        is given in clock cycles.
#   Test generator: RC low-pass filter on GEN_OUT (uio[5]); its output can be
#        connected to the SAR input (sar_from_gen = True).
#   mu-law: Python reference of the ITU-T G.711 mu-law encoder (mulaw_ref).
#
# Only the top-level pins are used, so the same tests run on the RTL and on
# the gate-level netlist (GL test), and can be adapted to the TT demo board.

import random

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge

N_BITS = 10
SYNC_LAT = 2
CLK_PERIOD_US = 1  # 1 MHz, same as clock_hz in info.yaml

# uio_out bit positions
UIO_BUSY = 2
UIO_VALID = 3
UIO_DS_FB = 4
UIO_GEN_OUT = 5
GEN_DWELL = 1 << 16  # clock cycles per staircase step


class Harness:
    """Drives ui_in from Python variables and models the external analog front-end."""

    def __init__(self, dut):
        self.dut = dut
        self.vin = 0.0  # SAR input voltage in LSB units
        self.start = 0
        self.cont = 0
        self.cfg = 0
        self.mode = 0  # 0 = SAR, 1 = delta-sigma
        # delta-sigma analog front-end
        self.ds_vin = 0.5  # input voltage / VDD
        self.ds_tau = 1000.0  # R*C in clock cycles (1 ms at 1 MHz, e.g. 10 kOhm + 100 nF)
        self.ds_node = 0.5  # integrator node voltage / VDD
        # test generator + its RC filter
        self.gen_en = 0
        self.compress = 0  # uio[6]: 1 = show the G.711 mu-law code
        self.gen_tau = 4700.0  # R*C in clock cycles (4.7 ms at 1 MHz, e.g. 4.7 kOhm + 1 uF)
        self.gen_node = 0.0  # filtered generator voltage / VDD
        self.sar_from_gen = False  # True: SAR input = filtered generator output

    # ---- helpers to read outputs -------------------------------------
    def _uio(self):
        v = self.dut.uio_out.value
        return int(v) if v.is_resolvable else None

    def result(self):
        """10-bit value shown on the pins: uo_out = bits[9:2], uio[1:0] = bits[1:0]."""
        uo = self.dut.uo_out.value
        uio = self.dut.uio_out.value
        if not (uo.is_resolvable and uio.is_resolvable):
            return None
        return (int(uo) << 2) | (int(uio) & 0b11)

    def busy(self):
        u = self._uio()
        return None if u is None else (u >> UIO_BUSY) & 1

    def valid(self):
        u = self._uio()
        return None if u is None else (u >> UIO_VALID) & 1

    def ds_fb(self):
        u = self._uio()
        return None if u is None else (u >> UIO_DS_FB) & 1

    def gen_out(self):
        u = self._uio()
        return None if u is None else (u >> UIO_GEN_OUT) & 1

    # ---- analog model + input driver ---------------------------------
    def _gen_step(self):
        """Advance the RC filter on GEN_OUT by one clock cycle."""
        g = self.gen_out() or 0
        self.gen_node += (g - self.gen_node) / self.gen_tau

    def _sar_comp(self):
        code = self.result()
        if code is None:
            return 0
        vin = self.gen_node * 1024 if self.sar_from_gen else self.vin
        return 1 if vin > code else 0

    def _ds_step(self):
        """Advance the RC integrator by one clock cycle; return the comparator output."""
        fb = self.ds_fb() or 0  # DS_FB pin drives 0 or VDD
        i_total = (self.ds_vin - self.ds_node) + (fb - self.ds_node)
        self.ds_node += i_total / self.ds_tau
        return 1 if self.ds_node > 0.5 else 0

    def drive_inputs(self):
        self._gen_step()
        sar_comp = self._sar_comp() if self.mode == 0 else 0
        ds_comp = self._ds_step()  # the external integrator is always there
        self.dut.ui_in.value = (
            (sar_comp << 0)
            | (ds_comp << 1)
            | (self.start << 2)
            | (self.cont << 3)
            | ((self.cfg & 0b111) << 4)
            | (self.mode << 7)
        )
        self.dut.uio_in.value = (self.compress << 6) | (self.gen_en << 7)

    async def run(self):
        """Background task: update the inputs on every falling clock edge."""
        while True:
            await FallingEdge(self.dut.clk)
            self.drive_inputs()


async def setup(dut):
    clock = Clock(dut.clk, CLK_PERIOD_US, unit="us")
    cocotb.start_soon(clock.start())

    h = Harness(dut)
    dut.ena.value = 1
    h.drive_inputs()
    cocotb.start_soon(h.run())

    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)  # let the input synchronizers settle
    return h


def expected_code(vin):
    """Ideal SAR result for comp = (vin > code): floor(vin), clamped to 0..1023."""
    return max(0, min((1 << N_BITS) - 1, int(vin // 1)))


def expected_busy_cycles(cfg):
    return N_BITS * ((1 << cfg) + SYNC_LAT)


async def sar_convert(h, vin, cfg, timeout=5000):
    """Pulse START, wait for DATA_VALID. Returns (result, busy_cycles)."""
    h.vin = vin
    h.cfg = cfg
    await FallingEdge(h.dut.clk)
    h.start = 1
    await ClockCycles(h.dut.clk, 3)
    h.start = 0

    busy_cycles = 0
    for _ in range(timeout):
        await RisingEdge(h.dut.clk)
        await ReadOnly()
        if h.busy() == 1:
            busy_cycles += 1
        if h.valid() == 1:
            return h.result(), busy_cycles
    raise AssertionError(f"timeout: no DATA_VALID for vin={vin} cfg={cfg}")


# ----------------------------------------------------------------------
# Tests
# ----------------------------------------------------------------------


@cocotb.test()
async def test_reset_state(dut):
    """After reset: idle, outputs 0, uio[5:0] are outputs."""
    h = await setup(dut)
    await ReadOnly()
    assert int(dut.uio_oe.value) == 0b0011_1111, f"uio_oe = {dut.uio_oe.value}"
    assert h.busy() == 0
    assert h.valid() == 0
    assert h.result() == 0
    assert h.ds_fb() == 0
    assert h.gen_out() == 0


@cocotb.test()
async def test_sar_known_values(dut):
    """SAR converts known input levels correctly, including both ends of the range."""
    h = await setup(dut)
    cfg = 1
    for vin in [0.5, 1.5, 2.5, 255.5, 256.5, 511.5, 512.5, 767.25, 1021.5, 1022.5, 1023.7, -3.0, 1100.0]:
        result, busy_cycles = await sar_convert(h, vin, cfg)
        exp = expected_code(vin)
        dut._log.info(f"vin={vin:8.2f}  result={result:4d}  expected={exp:4d}  busy={busy_cycles}")
        assert result == exp, f"vin={vin}: got {result}, expected {exp}"
        assert busy_cycles == expected_busy_cycles(cfg), (
            f"busy {busy_cycles} cycles, expected {expected_busy_cycles(cfg)}"
        )


@cocotb.test()
async def test_sar_cfg_timing(dut):
    """Every CFG value gives the right result and the documented conversion time."""
    h = await setup(dut)
    for cfg in range(8):
        vin = 345.6
        result, busy_cycles = await sar_convert(h, vin, cfg)
        dut._log.info(f"cfg={cfg}  settle={1 << cfg:3d}  busy={busy_cycles:5d}  result={result}")
        assert result == expected_code(vin)
        assert busy_cycles == expected_busy_cycles(cfg)


@cocotb.test()
async def test_sar_random(dut):
    """Random input levels and CFG values (fixed seed, so the test is repeatable)."""
    h = await setup(dut)
    rng = random.Random(2027)
    for i in range(60):
        vin = rng.uniform(-2.0, 1026.0)
        if abs(vin - round(vin)) < 1e-3:
            vin += 0.25  # avoid exact integers (comparator edge case)
        cfg = rng.randint(0, 3)
        result, _ = await sar_convert(h, vin, cfg)
        assert result == expected_code(vin), f"#{i}: vin={vin:.3f} cfg={cfg} got {result}"


@cocotb.test()
async def test_sar_result_held(dut):
    """In single-shot mode the result stays on the pins until the next START."""
    h = await setup(dut)
    result, _ = await sar_convert(h, 600.5, 1)
    assert result == 600
    h.vin = 10.5  # changing the input must not change the stored result
    for _ in range(100):
        await RisingEdge(dut.clk)
        await ReadOnly()
        assert h.result() == 600
        assert h.busy() == 0


@cocotb.test()
async def test_sar_start_ignored_while_busy(dut):
    """A second START during a conversion does not restart it."""
    h = await setup(dut)
    cfg = 2
    h.vin = 123.5
    h.cfg = cfg
    await FallingEdge(dut.clk)
    h.start = 1
    await ClockCycles(dut.clk, 3)
    h.start = 0
    await ClockCycles(dut.clk, 20)
    h.start = 1  # extra START in the middle of the conversion
    await ClockCycles(dut.clk, 3)
    h.start = 0

    valid_count = 0
    for _ in range(expected_busy_cycles(cfg) + 50):
        await RisingEdge(dut.clk)
        await ReadOnly()
        if h.valid() == 1:
            valid_count += 1
            assert h.result() == 123
    assert valid_count == 1, f"expected exactly 1 result, got {valid_count}"


@cocotb.test()
async def test_sar_continuous(dut):
    """CONT = 1: conversions repeat automatically and follow the input."""
    h = await setup(dut)
    h.cfg = 0
    levels = [100.5, 900.5, 3.5, 512.5]
    h.vin = levels[0]
    await FallingEdge(dut.clk)
    h.cont = 1

    results = []
    for _ in range(len(levels) * (expected_busy_cycles(0) + 5) + 50):
        await RisingEdge(dut.clk)
        await ReadOnly()
        if h.valid() == 1:
            results.append(h.result())
            if len(results) == len(levels):
                break
            await FallingEdge(dut.clk)
            h.vin = levels[len(results)]  # new level before the next conversion samples
    h.cont = 0
    dut._log.info(f"continuous results: {results}")
    assert results == [expected_code(v) for v in levels]


@cocotb.test()
async def test_mode_switch_aborts(dut):
    """Switching MODE during a SAR conversion aborts it; switching back works again."""
    h = await setup(dut)
    h.vin = 700.5
    h.cfg = 3
    await FallingEdge(dut.clk)
    h.start = 1
    await ClockCycles(dut.clk, 3)
    h.start = 0
    await ClockCycles(dut.clk, 30)  # conversion is in progress
    await ReadOnly()
    assert h.busy() == 1

    await FallingEdge(dut.clk)
    h.mode = 1
    for _ in range(SYNC_LAT + 3):
        await RisingEdge(dut.clk)
        await ReadOnly()
        assert h.valid() == 0
    assert h.busy() == 0, "SAR must stop when MODE changes"

    await FallingEdge(dut.clk)
    h.mode = 0
    await ClockCycles(dut.clk, SYNC_LAT + 3)
    result, _ = await sar_convert(h, 700.5, 1)
    assert result == 700


# ----------------------------------------------------------------------
# Delta-sigma tests
# ----------------------------------------------------------------------


def ds_n(cfg):
    return 8 << cfg


def ds_tolerance(cfg):
    """Allowed error in LSB.

    The loop has 3 cycles of delay (2-FF synchronizer + feedback register), so the
    feedback bits come in short bursts. A window of N samples can therefore be off by
    up to ~3 samples. Measured with RC = 1000 cycles: worst case 2.8 counts.
    Tolerance = 3 counts of the window + 1 LSB.
    """
    return 3 * (1024 // ds_n(cfg)) + 1


async def enter_ds_mode(h, vin, settle_cycles=4000):
    """Select delta-sigma mode and let the integrator settle before converting."""
    h.ds_vin = vin
    await FallingEdge(h.dut.clk)
    h.mode = 1
    await ClockCycles(h.dut.clk, settle_cycles)


async def ds_convert(h, cfg, timeout=5000):
    """Pulse START in delta-sigma mode, wait for DATA_VALID. Returns (result, busy_cycles)."""
    h.cfg = cfg
    await FallingEdge(h.dut.clk)
    h.start = 1
    await ClockCycles(h.dut.clk, 3)
    h.start = 0

    busy_cycles = 0
    for _ in range(timeout):
        await RisingEdge(h.dut.clk)
        await ReadOnly()
        if h.busy() == 1:
            busy_cycles += 1
        if h.valid() == 1:
            return h.result(), busy_cycles
    raise AssertionError(f"timeout: no DATA_VALID in delta-sigma mode, cfg={cfg}")


@cocotb.test()
async def test_ds_dc_levels(dut):
    """Delta-sigma converts DC input levels to result = vin * 1024 (N = 1024)."""
    h = await setup(dut)
    cfg = 7
    await enter_ds_mode(h, 0.5)
    for vin in [0.05, 0.1, 0.25, 0.333, 0.5, 0.6, 0.75, 0.9, 0.95]:
        h.ds_vin = vin
        await ClockCycles(dut.clk, 300)  # integrator follows the new level
        result, busy_cycles = await ds_convert(h, cfg)
        exp = vin * 1024
        dut._log.info(f"vin={vin:5.3f}  result={result:4d}  ideal={exp:7.1f}  err={result - exp:+6.1f}")
        assert busy_cycles == ds_n(cfg), f"busy {busy_cycles}, expected {ds_n(cfg)}"
        assert abs(result - exp) <= ds_tolerance(cfg), f"vin={vin}: result {result}, ideal {exp:.1f}"


@cocotb.test()
async def test_ds_extremes(dut):
    """Input at 0 and at VDD: result saturates at 0 and 1023 (no wrap-around)."""
    h = await setup(dut)
    await enter_ds_mode(h, 0.0)
    result, _ = await ds_convert(h, 7)
    dut._log.info(f"vin=0.0 -> {result}")
    assert result <= ds_tolerance(7)

    h.ds_vin = 1.0
    await ClockCycles(dut.clk, 4000)
    result, _ = await ds_convert(h, 7)
    dut._log.info(f"vin=1.0 -> {result}")
    assert result >= 1023 - ds_tolerance(7)
    assert result <= 1023


@cocotb.test()
async def test_ds_cfg_lengths(dut):
    """Every CFG value: conversion takes exactly N = 2^(3+CFG) cycles, result within tolerance."""
    h = await setup(dut)
    vin = 0.6
    await enter_ds_mode(h, vin)
    for cfg in range(8):
        result, busy_cycles = await ds_convert(h, cfg)
        dut._log.info(f"cfg={cfg}  N={ds_n(cfg):4d}  busy={busy_cycles:4d}  result={result}  ideal={vin * 1024:.1f}")
        assert busy_cycles == ds_n(cfg)
        assert abs(result - vin * 1024) <= ds_tolerance(cfg)


@cocotb.test()
async def test_ds_continuous_result_held(dut):
    """CONT = 1: results repeat, follow the input, and stay on the pins between conversions."""
    h = await setup(dut)
    cfg = 5  # N = 256
    h.cfg = cfg
    await enter_ds_mode(h, 0.3)
    await FallingEdge(dut.clk)
    h.cont = 1

    results = []
    last = None
    for _ in range(6 * (ds_n(cfg) + 5)):
        await RisingEdge(dut.clk)
        await ReadOnly()
        if h.valid() == 1:
            last = h.result()
            results.append(last)
            if len(results) == 2:
                await FallingEdge(dut.clk)
                h.ds_vin = 0.8  # change the input after the second result
        elif last is not None:
            # between DATA_VALID pulses the last result must stay on the pins
            assert h.result() == last, "result changed while converting"
    h.cont = 0
    dut._log.info(f"continuous results: {results}")
    assert len(results) >= 5
    assert abs(results[1] - 0.3 * 1024) <= ds_tolerance(cfg)
    assert abs(results[-1] - 0.8 * 1024) <= ds_tolerance(cfg)


@cocotb.test()
async def test_ds_fb_only_in_ds_mode(dut):
    """DS_FB stays 0 in SAR mode and toggles in delta-sigma mode."""
    h = await setup(dut)
    for _ in range(200):
        await RisingEdge(dut.clk)
        await ReadOnly()
        assert h.ds_fb() == 0
    await enter_ds_mode(h, 0.5, settle_cycles=10)
    values = set()
    for _ in range(200):
        await RisingEdge(dut.clk)
        await ReadOnly()
        values.add(h.ds_fb())
    assert values == {0, 1}, f"DS_FB values seen: {values}"


@cocotb.test()
async def test_ds_mode_switch_aborts(dut):
    """Switching back to SAR during a delta-sigma conversion aborts it; SAR works afterwards."""
    h = await setup(dut)
    await enter_ds_mode(h, 0.4)
    h.cfg = 7
    await FallingEdge(dut.clk)
    h.start = 1
    await ClockCycles(dut.clk, 3)
    h.start = 0
    await ClockCycles(dut.clk, 100)
    await ReadOnly()
    assert h.busy() == 1

    await FallingEdge(dut.clk)
    h.mode = 0
    for _ in range(SYNC_LAT + 3):
        await RisingEdge(dut.clk)
        await ReadOnly()
        assert h.valid() == 0
    assert h.busy() == 0
    assert h.ds_fb() == 0

    result, _ = await sar_convert(h, 321.5, 1)
    assert result == 321


# ----------------------------------------------------------------------
# Test signal generator tests
# ----------------------------------------------------------------------


async def count_gen_ones(h, cycles):
    """Count the cycles with GEN_OUT = 1 over the next `cycles` clock cycles."""
    ones = 0
    for _ in range(cycles):
        await RisingEdge(h.dut.clk)
        await ReadOnly()
        ones += h.gen_out()
    return ones


async def gen_enable(h):
    """Give a rising edge on GEN_EN (restarts the staircase at step 0).
    Returns after the synchronizer latency, i.e. when the generator is running."""
    await FallingEdge(h.dut.clk)
    h.gen_en = 0
    await ClockCycles(h.dut.clk, SYNC_LAT + 2)
    await FallingEdge(h.dut.clk)
    h.gen_en = 1
    await ClockCycles(h.dut.clk, SYNC_LAT + 1)


def gen_counter(dut):
    """Internal staircase counter (RTL only); None on the gate-level netlist."""
    try:
        return dut.user_project.u_gen.cnt
    except AttributeError:
        return None


@cocotb.test()
async def test_gen_disabled(dut):
    """GEN_EN = 0: GEN_OUT stays 0."""
    h = await setup(dut)
    assert await count_gen_ones(h, 3000) == 0


@cocotb.test()
async def test_gen_exact_density_any_window(dut):
    """Inside a step the density is exact for ANY 1024-cycle window (step 1 = 64 ones)."""
    h = await setup(dut)
    await gen_enable(h)
    await ClockCycles(dut.clk, GEN_DWELL + 3000)  # inside step 1
    for offset in [0, 337, 511]:
        await ClockCycles(dut.clk, offset)
        ones = await count_gen_ones(h, 1024)
        assert ones == 64, f"offset {offset}: got {ones} ones in 1024 cycles"


@cocotb.test()
async def test_gen_staircase_steps(dut):
    """Steps 0, 64, 128, 192 each last 2^16 cycles; density is exact inside a step."""
    h = await setup(dut)
    await gen_enable(h)
    elapsed = 0
    for step in range(4):
        # measure in the middle of the step
        skip = step * GEN_DWELL + 20000 - elapsed
        await ClockCycles(dut.clk, skip)
        ones = await count_gen_ones(h, 1024)
        elapsed += skip + 1024
        dut._log.info(f"step {step}: {ones} ones in 1024 cycles (expected {step * 64})")
        assert ones == step * 64


@cocotb.test()
async def test_gen_restart_on_enable(dut):
    """GEN_EN 1 -> 0 -> 1 restarts the staircase at step 0."""
    h = await setup(dut)
    await gen_enable(h)
    await ClockCycles(dut.clk, 2 * GEN_DWELL + 5000)  # now in step 2
    assert await count_gen_ones(h, 1024) == 128
    await gen_enable(h)  # disable + enable again
    await ClockCycles(dut.clk, 5000)
    assert await count_gen_ones(h, 1024) == 0, "staircase did not restart at step 0"


@cocotb.test()
async def test_gen_midscale_and_wrap(dut):
    """Step 8 gives 512 (VDD/2) and after step 15 (960) the staircase returns to 0.
    RTL only: the internal counter is preset to save simulation time; skipped on
    the gate-level netlist."""
    cnt = gen_counter(dut)
    if cnt is None:
        cocotb.log.info("gate-level netlist: internal counter not visible, test skipped")
        return
    h = await setup(dut)
    await gen_enable(h)
    await FallingEdge(dut.clk)
    cnt.value = 8 * GEN_DWELL  # jump to the start of step 8
    await ClockCycles(dut.clk, 5000)
    assert await count_gen_ones(h, 1024) == 512
    await FallingEdge(dut.clk)
    cnt.value = 15 * GEN_DWELL  # jump to the start of step 15
    await ClockCycles(dut.clk, 5000)
    assert await count_gen_ones(h, 1024) == 960
    await ClockCycles(dut.clk, GEN_DWELL)  # into the next step
    assert await count_gen_ones(h, 1024) == 0, "staircase did not wrap to 0"


@cocotb.test()
async def test_gen_measured_by_sar(dut):
    """Closed loop: GEN_OUT -> RC filter -> SAR input. The SAR must read ~128 (step 2)
    and ~192 (step 3)."""
    h = await setup(dut)
    h.sar_from_gen = True
    await gen_enable(h)
    await ClockCycles(dut.clk, 2 * GEN_DWELL + 50000)  # step 2, filter settled
    result, _ = await sar_convert(h, 0.0, 2)
    dut._log.info(f"step 2: SAR reads {result} (generator 128, filter node {h.gen_node * 1024:.2f})")
    assert abs(result - 128) <= 2
    await ClockCycles(dut.clk, GEN_DWELL)  # step 3
    result, _ = await sar_convert(h, 0.0, 2)
    dut._log.info(f"step 3: SAR reads {result} (generator 192, filter node {h.gen_node * 1024:.2f})")
    assert abs(result - 192) <= 2


# ----------------------------------------------------------------------
# G.711 mu-law encoder tests
# ----------------------------------------------------------------------

MULAW_SEG_END = [0x3F, 0x7F, 0xFF, 0x1FF, 0x3FF, 0x7FF, 0xFFF, 0x1FFF]


def mulaw_ref(x14):
    """ITU-T G.711 mu-law encoder for a 14-bit signed linear sample (-8192 .. 8191).
    Same rule as the widely used reference implementation: magnitude clipped to 8159,
    bias 33, segment = first segment end >= value, 4-bit step, bits inverted."""
    if x14 < 0:
        mag, mask = -x14, 0x7F
    else:
        mag, mask = x14, 0xFF
    mag = min(mag, 8159) + 33
    for seg, end in enumerate(MULAW_SEG_END):
        if mag <= end:
            return ((seg << 4) | ((mag >> (seg + 1)) & 0x0F)) ^ mask
    return 0x7F ^ mask


def mulaw_of_adc(code10):
    """Chip mapping: 10-bit ADC result -> signed around mid-scale -> upper bits of 14-bit."""
    return mulaw_ref((code10 - 512) * 16)


def test_mulaw_reference_sanity():
    """Known G.711 anchor points of the reference (plain Python, no simulator)."""
    assert mulaw_ref(0) == 0xFF  # zero -> 0xFF
    assert mulaw_ref(8159) == 0x80  # largest positive -> 0x80
    assert mulaw_ref(-8159) == 0x00  # largest negative -> 0x00
    assert mulaw_ref(1) == 0xFE  # first segment-0 interval holds only 0
    assert mulaw_ref(-1) == 0x7E
    # codes are monotonic in the magnitude for positive inputs
    codes = [mulaw_ref(x) for x in range(0, 8160)]
    assert all(a >= b for a, b in zip(codes, codes[1:]))


async def set_compress(h, value):
    await FallingEdge(h.dut.clk)
    h.compress = value
    await ClockCycles(h.dut.clk, SYNC_LAT + 2)


@cocotb.test()
async def test_mulaw_reference_anchors(dut):
    """Check the Python reference itself at G.711 anchor points."""
    test_mulaw_reference_sanity()
    h = await setup(dut)
    assert h is not None


@cocotb.test()
async def test_mulaw_all_sar_codes(dut):
    """COMPRESS = 1: for EVERY possible 10-bit SAR result (0 .. 1023) the pins show the
    G.711 mu-law code after the conversion, and uio[1:0] = 0."""
    h = await setup(dut)
    await set_compress(h, 1)
    for code10 in range(1024):
        result, _ = await sar_convert(h, code10 + 0.5, 0)
        uio = h._uio()
        exp = mulaw_of_adc(code10)
        assert result is not None
        got = result >> 2  # uo_out
        assert got == exp, f"adc {code10}: mu-law 0x{got:02X}, expected 0x{exp:02X}"
        assert uio & 0b11 == 0
    dut._log.info("all 1024 SAR results match the G.711 mu-law reference")


@cocotb.test()
async def test_mulaw_sar_busy_shows_dac_code(dut):
    """During a SAR conversion the pins still drive the DAC (linear trial code), even
    with COMPRESS = 1; the mu-law code appears only when BUSY = 0."""
    h = await setup(dut)
    await set_compress(h, 1)
    h.vin = 700.5
    h.cfg = 3
    await FallingEdge(dut.clk)
    h.start = 1
    await ClockCycles(dut.clk, 3)
    h.start = 0
    for _ in range(20):
        await RisingEdge(dut.clk)
        await ReadOnly()
        if h.busy() == 1:
            break
    assert h.busy() == 1
    assert h.result() == 512, f"first trial code should be 512, got {h.result()}"
    result, _ = await sar_convert(h, 700.5, 3)
    assert result >> 2 == mulaw_of_adc(700)


@cocotb.test()
async def test_mulaw_off_gives_linear(dut):
    """COMPRESS = 0 after COMPRESS = 1: the linear 10-bit result is back on the pins."""
    h = await setup(dut)
    await set_compress(h, 1)
    result, _ = await sar_convert(h, 300.5, 1)
    assert result >> 2 == mulaw_of_adc(300)
    await set_compress(h, 0)
    await ReadOnly()
    assert h.result() == 300


@cocotb.test()
async def test_mulaw_delta_sigma(dut):
    """Delta-sigma mode: the mu-law code of the held result is shown, also while the
    next conversion runs (CONT = 1)."""
    h = await setup(dut)
    cfg = 5
    h.cfg = cfg
    await enter_ds_mode(h, 0.3)
    linear, _ = await ds_convert(h, cfg)
    await set_compress(h, 1)
    await ReadOnly()
    assert h.result() >> 2 == mulaw_of_adc(linear)
    # continuous conversions: whenever DATA_VALID pulses, the code matches the new result
    await FallingEdge(dut.clk)
    h.cont = 1
    seen = 0
    for _ in range(4 * (ds_n(cfg) + 5)):
        await RisingEdge(dut.clk)
        await ReadOnly()
        code = h.result() >> 2
        assert h.busy() == 1 or h.valid() == 1 or code == mulaw_of_adc(linear)
        if h.valid() == 1:
            seen += 1
    h.cont = 0
    assert seen >= 3
    # read back the latest result linearly and check the code once more
    await set_compress(h, 0)
    await ReadOnly()
    latest = h.result()
    await set_compress(h, 1)
    await ReadOnly()
    assert h.result() >> 2 == mulaw_of_adc(latest)

<!---

This file is used to generate your project datasheet. Please fill in the information below and delete any unused
sections.

You can also include images in this folder and reference them in the markdown. Each image must be less than
512 kb in size, and the combined size of all images must be less than 1 MB.
-->

## How it works

This project contains the **digital part** of two 10-bit analog-to-digital converters (ADCs).
The analog parts (DAC, comparators, RC integrator) are **outside the chip**, built from a few
discrete components on a breadboard.

`MODE` (`ui[7]`) selects the active converter: `0` = SAR ADC, `1` = delta-sigma ADC.
The converter that is not selected is held in reset, so changing `MODE` during a conversion aborts it.
All inputs pass through a 2-flip-flop synchronizer (2 clock cycles of latency).

### SAR ADC (MODE = 0)

The chip drives an external 10-bit R-2R DAC with its 10 result pins
(`uo[7:0]` = bits 9..2, `uio[1:0]` = bits 1..0). An external comparator compares the
input voltage with the DAC output and returns `SAR_COMP` (`ui[0]`) = 1 when Vin > V_DAC.

The controller finds the result bit by bit, MSB first:

1. set the trial bit to 1
2. wait 2^CFG clock cycles for the DAC and the comparator to settle (`CFG` = `ui[6:4]`, 1..128 cycles)
3. keep the bit if `SAR_COMP` = 1, clear it otherwise
4. continue with the next lower bit

After bit 0 the 10 pins hold the result. `BUSY` (`uio[2]`) is high for exactly
10 × (2^CFG + 2) clock cycles; `DATA_VALID` (`uio[3]`) pulses high for one cycle when the result is ready.
In single-shot mode the result stays on the pins until the next `START`.

| CFG | settle cycles per bit | conversion time (cycles) | at 1 MHz |
|-----|----------------------:|-------------------------:|---------:|
| 0   | 1   | 30   | 30 µs   |
| 1   | 2   | 40   | 40 µs   |
| 2   | 4   | 60   | 60 µs   |
| 3   | 8   | 100  | 100 µs  |
| 4   | 16  | 180  | 180 µs  |
| 5   | 32  | 340  | 340 µs  |
| 6   | 64  | 660  | 660 µs  |
| 7   | 128 | 1300 | 1.3 ms  |

### Delta-sigma ADC (MODE = 1)

First-order delta-sigma modulator with an external RC integrator and comparator:

```
Vin   ---[ R ]---+
                 +--- node ---[ C ]--- GND
DS_FB ---[ R ]---+      |
                        +--> comparator (+), (-) = VDD/2 --> DS_COMP
```

Every clock cycle the chip samples `DS_COMP` (`ui[1]`) and drives `DS_FB` (`uio[4]`) = NOT `DS_COMP`,
which pushes the node back towards VDD/2. In balance, the fraction of cycles with `DS_COMP` = 1 equals
Vin / VDD. The modulator runs continuously while `MODE` = 1.

The decimator (sinc1) counts the cycles with `DS_COMP` = 1 over N = 2^(3+CFG) samples and scales
the count to 10 bits: result = count × 1024 / N (clamped to 1023). `BUSY` is high for exactly N cycles.
Unlike the SAR, the result is kept in its own register, so it stays on the pins until the next
conversion finishes, also in `CONT` mode.

| CFG | N (samples) | conversion time at 1 MHz | result step |
|-----|------------:|-------------------------:|------------:|
| 0   | 8    | 8 µs    | 128 LSB |
| 1   | 16   | 16 µs   | 64 LSB  |
| 2   | 32   | 32 µs   | 32 LSB  |
| 3   | 64   | 64 µs   | 16 LSB  |
| 4   | 128  | 128 µs  | 8 LSB   |
| 5   | 256  | 256 µs  | 4 LSB   |
| 6   | 512  | 512 µs  | 2 LSB   |
| 7   | 1024 | 1.024 ms | 1 LSB  |

The loop contains 3 clock cycles of delay (2-flip-flop input synchronizer + feedback register).
Choose the RC time constant much larger than that: **RC ≥ 1000 clock periods** (e.g. 10 kΩ and 100 nF
at 1 MHz). In simulation with RC = 1000 cycles the error stayed within about 3 samples of the window
(≤ 2.8 LSB for N = 1024); with RC = 50 cycles it grew to about 42 LSB. After selecting `MODE` = 1, wait a
few RC time constants before the first conversion so the integrator can settle.

### Test signal generator (GEN_EN = 1)

The chip also contains a small test signal generator, so that the ADCs can measure a voltage
that the chip creates itself. It runs independently of `MODE`.

`GEN_OUT` (`uio[5]`) is a PDM (pulse-density modulation) bit stream: a first-order delta-sigma DAC.
Every clock a 10-bit value is added to an accumulator and the carry is output. In any 1024
consecutive clock cycles the output is 1 in exactly `value` cycles, spread out evenly.
An external RC low-pass filter turns it into a DC voltage V = VDD × value / 1024.

The value follows a staircase: 0, 64, 128, ... 960, then back to 0. Each step lasts 65536 clock
cycles (65.5 ms at 1 MHz); step 8 gives 512 (VDD/2).

`GEN_EN` (`uio[7]`) = 0 holds the output at 0 and resets the staircase. On a rising edge of
`GEN_EN` the staircase starts at step 0, so the current step can be computed from the time since
`GEN_EN` went high. Recommended filter: R = 4.7 kΩ, C = 1 µF (RC = 4.7 ms at 1 MHz); in simulation
the SAR read 128 and 191 through this filter for the steps 128 and 192.

### G.711 mu-law output (COMPRESS = 1)

With `COMPRESS` (`uio[6]`) = 1 the result is shown as an 8-bit ITU-T G.711 mu-law code on `uo[7:0]`
(`uio[1:0]` = 0), as used for telephone audio. The 10-bit result is first made signed around mid-scale
(result − 512) and placed in the upper bits of the 14-bit linear G.711 input ((result − 512) × 16).
The standard mu-law rule then gives the code {sign, 3-bit segment, 4-bit step}, with the bits inverted
as G.711 transmits them: mid-scale (512) → 0xFF, full scale (1023) → 0x80, zero (0) → 0x00.
Small signals around mid-scale keep the full ADC resolution; large signals get coarser steps.

- Delta-sigma mode: the code of the held result is shown at all times.
- SAR mode: the result pins also drive the DAC, so during a conversion (`BUSY` = 1) they show the
  linear trial code; the mu-law code appears when `BUSY` = 0.

All 1024 possible results were checked in simulation against a Python implementation of the
G.711 mu-law rule. Sources: ITU-T Recommendation G.711; the companding background is explained in
Steve Arar, "Understanding the Digital Implementation of Companding Laws for PCM Systems",
All About Circuits (2026). The Verilog was written for this project from the G.711 rule.

## How to test

### Pins

| Pin | Function |
|-----|----------|
| `ui[0]` | SAR_COMP: comparator output of the SAR front-end |
| `ui[1]` | DS_COMP: comparator output of the delta-sigma front-end |
| `ui[2]` | START: a rising edge starts one conversion (ignored while BUSY) |
| `ui[3]` | CONT: 1 = start a new conversion whenever idle |
| `ui[6:4]` | CFG: SAR settling time per bit = 2^CFG cycles; delta-sigma N = 2^(3+CFG) samples |
| `ui[7]` | MODE: 0 = SAR, 1 = delta-sigma |
| `uo[7:0]` | result bits 9..2 (SAR: also drives the DAC) |
| `uio[1:0]` | result bits 1..0 (SAR: also drives the DAC) |
| `uio[2]` | BUSY |
| `uio[3]` | DATA_VALID (1-cycle pulse) |
| `uio[4]` | DS_FB (delta-sigma feedback, 0 in SAR mode) |
| `uio[5]` | GEN_OUT (test signal generator, PDM output) |
| `uio[6]` | COMPRESS (input): 1 = result shown as G.711 mu-law code |
| `uio[7]` | GEN_EN (input): 1 = generator on (staircase) |

The default clock is 1 MHz (`clock_hz`); it can be changed from the demo board.

### Without analog parts (logic test with the demo board MCU)

The RP2 microcontroller on the demo board can emulate the DAC and the comparator:
step the project clock one cycle at a time, read the 10-bit code from `uo_out` and `uio_out[1:0]`,
compare it with a chosen "virtual" input value and write the comparator answer to `ui_in[0]`.
After a conversion the result must equal the virtual input (rounded down).
For the delta-sigma mode the MCU can emulate the RC integrator in the same way: each cycle read
`DS_FB` (`uio_out[4]`), update a virtual node voltage and write the comparator answer to `ui_in[1]`.

### With the delta-sigma front-end (real voltages)

1. Build the RC integrator and comparator (see How it works) and connect `DS_FB` (`uio[4]`, BIDIR Pmod)
   and `DS_COMP` (`ui[1]`). Make sure the demo board does not drive `ui[1]`.
2. Set `MODE` = 1 and wait a few RC time constants.
3. Choose `CFG` (7 → N = 1024 for the best resolution), give a rising edge on `START`,
   wait until `BUSY` = 0 and read the result: result ≈ Vin / VDD × 1024.
4. In `CONT` mode the result register is updated every N cycles and can be read at any time.

### Self-test: the ADC measures the on-chip generator

1. Filter `GEN_OUT` (`uio[5]`) with R = 4.7 kΩ and C = 1 µF and connect the filtered voltage to the
   input of the SAR (or delta-sigma) front-end instead of an external voltage source.
2. Give a rising edge on `GEN_EN`. Convert once per step (every 65.5 ms at 1 MHz, in the second
   half of each step): the results should follow 0, 64, 128, ... 960. Step 8 is mid-scale (512).
   Plotting result against step shows the linearity of the ADC.
3. Optional: set `COMPRESS` = 1 to read each result as a G.711 mu-law code.

### With the SAR front-end (real voltages)

1. Build the R-2R DAC and the comparator (see External hardware) and connect them to the
   OUTPUT and BIDIR Pmod headers and to `ui[0]`. Make sure the demo board does not drive `ui[0]`
   (DIP switch off).
2. Set `MODE` = 0, `CONT` = 0 and `CFG` large enough for your comparator
   (e.g. `CFG` = 3 → 8 µs per bit at 1 MHz).
3. Give a rising edge on `START`, wait until `BUSY` = 0, then read the 10-bit result.
4. Expected value: result ≈ Vin / Vref × 1024, where Vref is the high level of the output pins
   (nominally 3.3 V).

Note on `CONT` mode: because the DAC pins are also the result pins, in `CONT` mode the result is
only visible for about one clock cycle before the next conversion starts. Use single-shot mode
(`START`, wait for `BUSY` = 0) to read results.

## External hardware

- SAR: 10-bit R-2R resistor ladder (e.g. 10 kΩ / 20 kΩ, 0.1 % recommended for better than ~7-bit
  accuracy), one comparator that works at 3.3 V (e.g. LM393 with a pull-up resistor), a
  potentiometer as input voltage source.
- Delta-sigma: two equal resistors and one capacitor for the RC integrator (RC ≥ 1000 clock periods,
  e.g. 10 kΩ + 100 nF at 1 MHz), one comparator at 3.3 V, and a VDD/2 reference (resistor divider).
- Test generator: one resistor and one capacitor (e.g. 4.7 kΩ + 1 µF) as RC low-pass filter.
- The accuracy of the conversion is set by the external components, not by the chip.

/*
 * Copyright (c) 2026 Robby Kurniawan Harahap
 * SPDX-License-Identifier: Apache-2.0
 *
 * gen_pdm: on-chip test signal generator for the two ADCs.
 *
 * Output: a 1-bit PDM (pulse-density modulation) stream. After an external
 * RC low-pass filter it becomes a DC voltage  V = VDD * value / 1024.
 *
 *   GEN_OUT ---[ R ]---+--- V_test (to the ADC input)
 *                      |
 *                     [C]
 *                      |
 *                     GND
 *
 * PDM = first-order delta-sigma DAC: every clock, value is added to a
 * 10-bit accumulator and the carry is the output bit. In ANY 1024
 * consecutive clock cycles with a constant value, the output is 1 in
 * exactly `value` cycles. The ones are spread out evenly, so the ripple
 * after the RC filter is much smaller than with PWM.
 *
 * Patterns (pattern input):
 *   0: constant 512 (VDD/2)
 *   1: staircase 0, 64, 128, ... 960, then back to 0;
 *      each step lasts 2^DWELL_BITS clock cycles (65536 = 65.5 ms at 1 MHz)
 *
 * en = 0: output 0, accumulator and staircase reset.
 * When en goes to 1 the staircase starts at step 0, so the step can be
 * computed from the time since en went high.
 */

`default_nettype none

module gen_pdm #(
    parameter DWELL_BITS = 16  // log2 of the number of cycles per staircase step
) (
    input  wire clk,
    input  wire rst,      // synchronous, active high
    input  wire en,       // synchronized enable
    input  wire pattern,  // synchronized pattern select
    output reg  out       // PDM output
);

  localparam CW = DWELL_BITS + 4;  // counter: [CW-1:CW-4] = staircase step

  reg  [CW-1:0] cnt;
  reg  [9:0]    acc;

  wire [3:0]    step = cnt[CW-1:CW-4];
  wire [9:0]    value = pattern ? {step, 6'b00_0000} : 10'd512;
  wire [10:0]   sum = {1'b0, acc} + {1'b0, value};

  always @(posedge clk) begin
    if (rst || !en) begin
      cnt <= {CW{1'b0}};
      acc <= 10'd0;
      out <= 1'b0;
    end else begin
      cnt <= cnt + 1'b1;
      acc <= sum[9:0];
      out <= sum[10];
    end
  end

endmodule

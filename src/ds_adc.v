/*
 * Copyright (c) 2026 Robby Kurniawan Harahap
 * SPDX-License-Identifier: Apache-2.0
 *
 * ds_adc: digital part of a first-order delta-sigma ADC.
 *
 * The analog part is OUTSIDE the chip:
 *
 *   Vin  ---[ R ]---+
 *                   +---- node ---[ C ]--- GND
 *   DS_FB --[ R ]---+       |
 *                           +--> comparator (+)      (-) <-- Vref = VDD/2
 *                                    |
 *                                    +--> DS_COMP
 *
 * Modulator: every clock the chip samples DS_COMP and drives
 *   DS_FB = NOT DS_COMP
 * so the node is pushed back towards Vref (negative feedback).
 * In balance the fraction of clock cycles with DS_COMP = 1 equals Vin / VDD.
 *
 * Decimator (sinc1): during one conversion the chip counts, over
 * N = 2^(3+cfg) samples (8 .. 1024), how many samples had DS_COMP = 1.
 * The count is scaled to 10 bits:  result = count * 1024 / N  (clamped to 1023).
 *
 * Timing: busy is high for exactly N cycles, valid pulses for 1 cycle.
 * The result is kept in its own register, so it stays visible on the
 * pins until the next conversion finishes (also in continuous mode).
 *
 * The modulator runs all the time while this block is out of reset, so
 * the external integrator stays balanced between conversions.
 */

`default_nettype none

module ds_adc #(
    parameter N_BITS = 10  // result width (fixed design: 10)
) (
    input  wire              clk,
    input  wire              rst,          // synchronous, active high
    input  wire              start_pulse,  // 1-cycle pulse: start one conversion
    input  wire              cont,         // 1 = start a new conversion whenever idle
    input  wire [2:0]        cfg,          // N = 2^(3+cfg) samples
    input  wire              comp_s,       // synchronized comparator output
    output reg               fb,           // feedback to the RC integrator
    output reg  [N_BITS-1:0] result,
    output reg               busy,
    output reg               valid
);

  reg [9:0]  smp_left;  // samples still to take, minus one (N-1 .. 0)
  reg [10:0] ones;      // number of samples with comp = 1 (0 .. 1024)
  reg [2:0]  cfg_l;

  // sample taken in this cycle: 1 when the comparator said "node above Vref"
  wire sample = ~fb;

  // N - 1 for a given cfg (N = 8 .. 1024)
  function [9:0] n_minus_1(input [2:0] c);
    n_minus_1 = (10'd8 << c) - 10'd1;
  endfunction

  // count -> 10-bit result: count << (7 - cfg), clamped to 1023
  function [N_BITS-1:0] scale(input [10:0] count, input [2:0] c);
    reg [10:0] s;
    begin
      s = count << (3'd7 - c);
      scale = s[10] ? {N_BITS{1'b1}} : s[N_BITS-1:0];
    end
  endfunction

  wire [10:0] ones_next = ones + {10'd0, sample};

  // modulator: 1-bit feedback
  always @(posedge clk) begin
    if (rst) fb <= 1'b0;
    else fb <= ~comp_s;
  end

  // decimator
  always @(posedge clk) begin
    valid <= 1'b0;

    if (rst) begin
      busy     <= 1'b0;
      smp_left <= 10'd0;
      ones     <= 11'd0;
      cfg_l    <= 3'd0;
      result   <= {N_BITS{1'b0}};

    end else if (!busy) begin
      if (start_pulse || cont) begin
        busy     <= 1'b1;
        cfg_l    <= cfg;
        smp_left <= n_minus_1(cfg);
        ones     <= 11'd0;
      end

    end else begin
      if (smp_left == 10'd0) begin
        result <= scale(ones_next, cfg_l);
        busy   <= 1'b0;
        valid  <= 1'b1;
      end else begin
        ones     <= ones_next;
        smp_left <= smp_left - 10'd1;
      end
    end
  end

endmodule

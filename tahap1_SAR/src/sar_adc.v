/*
 * Copyright (c) 2026 Robby Kurniawan Harahap
 * SPDX-License-Identifier: Apache-2.0
 *
 * sar_adc: digital controller of an N-bit successive-approximation ADC.
 *
 * The analog part is OUTSIDE the chip:
 *   code[N-1:0] --> external R-2R DAC --> V_DAC
 *   external comparator: comp = 1 when Vin > V_DAC
 *
 * Algorithm (one bit per step, MSB first):
 *   1. set the trial bit to 1
 *   2. wait for the DAC + comparator to settle
 *   3. read comp: 1 -> keep the bit, 0 -> clear it
 *   4. go to the next lower bit; after bit 0 the code IS the result
 *
 * Timing (cycles of clk):
 *   each bit takes (2^cfg + SYNC_LAT) cycles, of which 2^cfg cycles are
 *   pure settling time for the analog parts and SYNC_LAT cycles cover the
 *   input synchronizer.
 *   busy is high for exactly N * (2^cfg + SYNC_LAT) cycles.
 *   valid pulses high for 1 cycle when the result is ready.
 *
 * comp_s must already be synchronized (see sync2.v), with latency SYNC_LAT.
 */

`default_nettype none

module sar_adc #(
    parameter N        = 10,  // resolution in bits
    parameter SYNC_LAT = 2    // latency of the comparator synchronizer
) (
    input  wire         clk,
    input  wire         rst,          // synchronous, active high (also used to abort)
    input  wire         start_pulse,  // 1-cycle pulse: start one conversion
    input  wire         cont,         // 1 = start a new conversion whenever idle
    input  wire [2:0]   cfg,          // settling time per bit = 2^cfg cycles
    input  wire         comp_s,       // synchronized comparator output
    output reg  [N-1:0] code,         // drives the DAC; holds the result when done
    output reg          busy,
    output reg          valid
);

  localparam IDXW = $clog2(N);

  reg [IDXW-1:0] bit_idx;
  reg [7:0]      wait_cnt;
  reg [2:0]      cfg_l;  // cfg latched at start, so changing pins mid-conversion is harmless

  // number of cycles to load into the wait counter for one bit
  function [7:0] wait_load(input [2:0] c);
    wait_load = (8'd1 << c) + SYNC_LAT - 1;
  endfunction

  always @(posedge clk) begin
    valid <= 1'b0;

    if (rst) begin
      code     <= {N{1'b0}};
      busy     <= 1'b0;
      bit_idx  <= {IDXW{1'b0}};
      wait_cnt <= 8'd0;
      cfg_l    <= 3'd0;

    end else if (!busy) begin
      // idle: code keeps the last result
      if (start_pulse || cont) begin
        busy     <= 1'b1;
        cfg_l    <= cfg;
        code     <= {1'b1, {(N - 1) {1'b0}}};  // first trial: MSB = 1
        bit_idx  <= N - 1;
        wait_cnt <= wait_load(cfg);
      end

    end else if (wait_cnt != 8'd0) begin
      // waiting for the DAC and comparator to settle
      wait_cnt <= wait_cnt - 8'd1;

    end else begin
      // decide the current bit
      if (!comp_s) code[bit_idx] <= 1'b0;

      if (bit_idx == 0) begin
        busy  <= 1'b0;
        valid <= 1'b1;
      end else begin
        code[bit_idx-1] <= 1'b1;  // next trial bit
        bit_idx         <= bit_idx - 1'b1;
        wait_cnt        <= wait_load(cfg_l);
      end
    end
  end

endmodule

/*
 * Copyright (c) 2026 Robby Kurniawan Harahap
 * SPDX-License-Identifier: Apache-2.0
 *
 * sync2: two flip-flop synchronizer for asynchronous inputs.
 * Every external input (comparators, buttons, MCU pins) passes through
 * this before it is used, to avoid metastability.
 * Latency: 2 clock cycles.
 */

`default_nettype none

module sync2 #(
    parameter WIDTH = 1
) (
    input  wire             clk,
    input  wire             rst_n,  // synchronous, active low
    input  wire [WIDTH-1:0] d,      // asynchronous input
    output wire [WIDTH-1:0] q       // synchronized output
);

  reg [WIDTH-1:0] ff1;
  reg [WIDTH-1:0] ff2;

  always @(posedge clk) begin
    if (!rst_n) begin
      ff1 <= {WIDTH{1'b0}};
      ff2 <= {WIDTH{1'b0}};
    end else begin
      ff1 <= d;
      ff2 <= ff1;
    end
  end

  assign q = ff2;

endmodule

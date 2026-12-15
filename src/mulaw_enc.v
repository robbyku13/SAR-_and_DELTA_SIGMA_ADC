/*
 * Copyright (c) 2026 Robby Kurniawan Harahap
 * SPDX-License-Identifier: Apache-2.0
 *
 * mulaw_enc: ITU-T G.711 mu-law encoder for the 10-bit ADC result.
 * Purely combinational.
 *
 * 1. The unipolar ADC result (0 .. 1023) is made signed around mid-scale:
 *      s = adc - 512          (-512 .. 511)
 *    and placed in the upper bits of the 14-bit linear input of G.711:
 *      x = s * 16             (-8192 .. 8176)
 * 2. Standard G.711 mu-law encoding of x:
 *      magnitude |x|, clipped to 8159, plus the bias 33
 *      segment  = position of the leading 1 (8 segments)
 *      step     = the 4 bits below the leading 1
 *      code     = {sign, segment[2:0], step[3:0]}, all bits inverted
 *                 as G.711 transmits them (positive sign -> bit 7 = 1)
 *
 * Reference: ITU-T Recommendation G.711 (mu-law). Written from the
 * standard's encoding rule; see docs/info.md for the sources.
 */

`default_nettype none

module mulaw_enc (
    input  wire [9:0] adc,   // unipolar ADC result
    output reg  [7:0] code   // G.711 mu-law code
);

  localparam [13:0] CLIP = 14'd8159;
  localparam [13:0] BIAS = 14'd33;

  wire        neg = ~adc[9];                     // adc < 512
  wire [9:0]  mag10 = neg ? (10'd512 - adc) : (adc - 10'd512);  // 0 .. 512
  wire [13:0] mag14 = {mag10[9:0], 4'b0000};     // |x| = mag10 * 16 (0 .. 8192)
  wire [13:0] clipped = (mag14 > CLIP) ? CLIP : mag14;
  wire [13:0] v = clipped + BIAS;                // 33 .. 8192

  // The G.711 rule never uses bit 0 of v (the step is taken after a shift of at
  // least one bit). Marked as unused on purpose to keep the linter quiet.
  wire _unused_v0 = v[0];

  reg  [2:0]  seg;
  reg  [3:0]  step;
  reg         over;  // v > 0x1FFF (only for v = 8192)

  always @(*) begin
    over = 1'b0;
    seg  = 3'd0;
    step = 4'd0;
    if (v[13]) begin
      over = 1'b1;
    end else if (v[12]) begin
      seg = 3'd7; step = v[11:8];
    end else if (v[11]) begin
      seg = 3'd6; step = v[10:7];
    end else if (v[10]) begin
      seg = 3'd5; step = v[9:6];
    end else if (v[9]) begin
      seg = 3'd4; step = v[8:5];
    end else if (v[8]) begin
      seg = 3'd3; step = v[7:4];
    end else if (v[7]) begin
      seg = 3'd2; step = v[6:3];
    end else if (v[6]) begin
      seg = 3'd1; step = v[5:2];
    end else begin
      seg = 3'd0; step = v[4:1];
    end

    // sign bit: 1 = positive (after the final inversion of the magnitude bits)
    if (over) code = neg ? 8'h00 : 8'h80;
    else      code = neg ? ~{1'b1, seg, step} : {1'b1, ~seg, ~step};
  end

endmodule
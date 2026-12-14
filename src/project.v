/*
 * Copyright (c) 2026 Robby Kurniawan Harahap
 * SPDX-License-Identifier: Apache-2.0
 *
 * Dual ADC: digital parts of a 10-bit SAR ADC and a first-order
 * delta-sigma ADC. The analog front-end is outside the chip.
 *
 * Pin map (MODE = ui_in[7]: 0 = SAR, 1 = delta-sigma)
 *   ui_in[0]    SAR_COMP   comparator output of the SAR front-end
 *   ui_in[1]    DS_COMP    comparator output of the delta-sigma front-end
 *   ui_in[2]    START      rising edge starts one conversion
 *   ui_in[3]    CONT       1 = convert continuously
 *   ui_in[6:4]  CFG        SAR: settling 2^CFG cycles/bit, DS: N = 2^(3+CFG) samples
 *   ui_in[7]    MODE
 *   uo_out[7:0] result bits [9:2] (SAR: also drives the DAC bits [9:2])
 *   uio[1:0]    result bits [1:0] (SAR: also drives the DAC bits [1:0])
 *   uio[2]      BUSY
 *   uio[3]      DATA_VALID (1-cycle pulse)
 *   uio[4]      DS_FB      delta-sigma feedback to the RC integrator (0 in SAR mode)
 *   uio[7:5]    unused (inputs)
 *
 * The block that is not selected by MODE is held in reset, so changing
 * MODE during a conversion aborts it.
 *
 * STAGE 1: only the SAR is implemented. The delta-sigma outputs are tied
 * to 0 until stage 2.
 */

`default_nettype none

module tt_um_robbyku13_dual_adc (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  localparam N = 10;
  localparam SYNC_LAT = 2;

  // ---------------------------------------------------------------
  // Synchronize all inputs (comparators and control pins are async)
  // ---------------------------------------------------------------
  wire [7:0] ui_s;

  sync2 #(
      .WIDTH(8)
  ) u_sync (
      .clk  (clk),
      .rst_n(rst_n),
      .d    (ui_in),
      .q    (ui_s)
  );

  wire       sar_comp = ui_s[0];
  wire       ds_comp = ui_s[1];
  wire       start = ui_s[2];
  wire       cont = ui_s[3];
  wire [2:0] cfg = ui_s[6:4];
  wire       mode = ui_s[7];

  // rising edge of START -> 1-cycle pulse
  reg start_d;
  always @(posedge clk) begin
    if (!rst_n) start_d <= 1'b0;
    else start_d <= start;
  end
  wire start_pulse = start & ~start_d;

  // ---------------------------------------------------------------
  // SAR ADC (active when MODE = 0)
  // ---------------------------------------------------------------
  wire [N-1:0] sar_code;
  wire         sar_busy;
  wire         sar_valid;

  sar_adc #(
      .N       (N),
      .SYNC_LAT(SYNC_LAT)
  ) u_sar (
      .clk        (clk),
      .rst        (~rst_n | mode),
      .start_pulse(start_pulse),
      .cont       (cont),
      .cfg        (cfg),
      .comp_s     (sar_comp),
      .code       (sar_code),
      .busy       (sar_busy),
      .valid      (sar_valid)
  );

  // ---------------------------------------------------------------
  // Delta-sigma ADC (active when MODE = 1) -- STAGE 2, not yet implemented
  // ---------------------------------------------------------------
  wire [N-1:0] ds_result = {N{1'b0}};
  wire         ds_busy = 1'b0;
  wire         ds_valid = 1'b0;
  wire         ds_fb = 1'b0;

  // ---------------------------------------------------------------
  // Output multiplexer
  // ---------------------------------------------------------------
  wire [N-1:0] result = mode ? ds_result : sar_code;

  assign uo_out  = result[9:2];
  assign uio_out = {3'b000, (mode & ds_fb), (mode ? ds_valid : sar_valid),
                    (mode ? ds_busy : sar_busy), result[1:0]};
  assign uio_oe  = 8'b0001_1111;

  // List all unused inputs to prevent warnings
  wire _unused = &{ena, uio_in, ds_comp, 1'b0};

endmodule

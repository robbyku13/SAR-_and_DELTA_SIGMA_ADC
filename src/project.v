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
 *   uio[5]      GEN_OUT    test signal generator, PDM output (needs an external RC filter)
 *   uio[6]      COMPRESS   (input) 1 = result shown as 8-bit G.711 mu-law code
 *   uio[7]      GEN_EN     (input) 1 = generator on (staircase 0..960)
 *
 * The block that is not selected by MODE is held in reset, so changing
 * MODE during a conversion aborts it.
 *
 * SAR ADC:         see sar_adc.v
 * Delta-sigma ADC: see ds_adc.v (first-order modulator + sinc1 decimator)
 * Test generator:  see gen_pdm.v (runs independently of MODE)
 * mu-law encoder:  see mulaw_enc.v (COMPRESS = 1)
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
  // Delta-sigma ADC (active when MODE = 1)
  // ---------------------------------------------------------------
  wire [N-1:0] ds_result;
  wire         ds_busy;
  wire         ds_valid;
  wire         ds_fb;

  ds_adc #(
      .N_BITS(N)
  ) u_ds (
      .clk        (clk),
      .rst        (~rst_n | ~mode),
      .start_pulse(start_pulse),
      .cont       (cont),
      .cfg        (cfg),
      .comp_s     (ds_comp),
      .fb         (ds_fb),
      .result     (ds_result),
      .busy       (ds_busy),
      .valid      (ds_valid)
  );

  // ---------------------------------------------------------------
  // Test signal generator (independent of MODE)
  // ---------------------------------------------------------------
  wire [1:0] gen_ctl_s;  // [0] = COMPRESS, [1] = GEN_EN

  sync2 #(
      .WIDTH(2)
  ) u_sync_gen (
      .clk  (clk),
      .rst_n(rst_n),
      .d    (uio_in[7:6]),
      .q    (gen_ctl_s)
  );

  wire gen_out;

  gen_pdm #(
      .DWELL_BITS(16)
  ) u_gen (
      .clk(clk),
      .rst(~rst_n),
      .en (gen_ctl_s[1]),
      .out(gen_out)
  );

  // ---------------------------------------------------------------
  // Output multiplexer
  // ---------------------------------------------------------------
  wire [N-1:0] result = mode ? ds_result : sar_code;
  wire         busy = mode ? ds_busy : sar_busy;

  // G.711 mu-law code of the result. In SAR mode the result pins also drive
  // the DAC, so the code is only shown when the SAR is idle (BUSY = 0).
  // In delta-sigma mode the result is a held register: the code is always shown.
  wire [7:0] mulaw_code;

  mulaw_enc u_mulaw (
      .adc (result),
      .code(mulaw_code)
  );

  wire show_mulaw = gen_ctl_s[0] & (mode | ~sar_busy);

  assign uo_out  = show_mulaw ? mulaw_code : result[9:2];
  assign uio_out = {2'b00, gen_out, (mode & ds_fb), (mode ? ds_valid : sar_valid),
                    busy, (show_mulaw ? 2'b00 : result[1:0])};
  assign uio_oe  = 8'b0011_1111;

  // List all unused inputs to prevent warnings
  wire _unused = &{ena, uio_in[5:0], 1'b0};

endmodule

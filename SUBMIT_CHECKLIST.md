# Submit checklist — tt_um_robbyku13_dual_adc (TTIHP27a)

Shuttle: **TTIHP27a** (IHP-2703), PDK `ihp-sg13cmos5l`, 1x1 tile (IEEE voucher)
Repo: https://github.com/robbyku13/SAR-_and_DELTA_SIGMA_ADC
Official deadline: **2027-03-08** (check the exact time and time zone in the app)
Internal freeze: **2027-03-01**

Source for the submission rules below: https://tinytapeout.com/faq/ (checked 2026-12-14).

---

## A. Design and verification (fill in the final commit)

Final commit: `________` (short hash)  Date: `__________`

- [ ] `test` workflow green on the final commit (RTL tests: 20 tests, SAR + delta-sigma + test generator)
- [ ] `gds` workflow green on the final commit, all four jobs:
  - [ ] gds
  - [ ] precheck
  - [ ] gl_test (same tests on the gate-level netlist)
  - [ ] viewer
- [ ] `docs` workflow green on the final commit
- [ ] Linter output green in the gds summary
- [ ] Utilisation noted: `______ %` (4de3c97 without generator: 37.567 %)
- [ ] Local test on the laptop (IIC-OSIC-TOOLS) also passes: `TESTS=20 PASS=20 FAIL=0`

## B. Project files

- [ ] `info.yaml`: title, author, description, `clock_hz: 1000000`, `tiles: "1x1"`,
      `top_module: "tt_um_robbyku13_dual_adc"`, all 5 source files listed, pinout filled
- [ ] `docs/info.md`: How it works, How to test, External hardware are complete and match the design
- [ ] No stray files in the repo (zip files, checksum files, copies of folders)
- [ ] `test/Makefile` `PROJECT_SOURCES` matches `source_files` in `info.yaml`

## C. Freeze (2027-03-01)

- [ ] All items in A and B checked on one commit
- [ ] After the freeze: no more design changes, except a fix for a failing check
- [ ] If a fix is needed after the freeze: re-run all workflows and re-check section A

## D. Manual steps in app.tinytapeout.com (done by Robby, NOT by Claude)

- [ ] **Redeem the IEEE coupon early.** Redeeming secures the tile; the design can be submitted later,
      up to the deadline. A coupon can be used only once.
- [ ] Choose the shuttle **TTIHP27a** when redeeming. The shuttle choice is final, and unused tiles
      do not carry over to a later shuttle.
- [ ] While redeeming, check what the coupon includes (only the tile, or also a chip and a demo board?):
      `____________________`
- [ ] Create the project in the app and link it to the GitHub repository above
- [ ] Before submitting: the `gds` action must be green (a project with a failing GDS action cannot be submitted)
- [ ] Submit before the deadline; note the submitted commit: `________`
- [ ] After any later change: re-run the GitHub actions and create a **new submission** in the app so the
      latest version is used (updates are allowed up to the deadline)
- [ ] After submitting: check in the app that the submitted commit is the final commit from section A

## E. Open items

- [ ] Coupon contents (chip / demo board) — see section D
- [ ] Test generator (stage 3): if utilisation > ~55 % or routing/timing problems appear, reduce the
      staircase to two fixed levels (256 / 768). If stage 3 is not green by 2027-02-15, return to
      commit 4de3c97 (SAR + delta-sigma, all green, 37.567 %).

#include <cstdint>
#include <iostream>

#include "Vpl_smoke_top.h"

int main() {
  Vpl_smoke_top top;
  top.clk = 0;
  top.rst_n = 0;
  auto tick = [&top]() {
    top.clk = 0;
    top.eval();
    top.clk = 1;
    top.eval();
  };
  for (int i = 0; i < 4; ++i) tick();
  top.rst_n = 1;
  for (uint32_t cycle = 0; cycle < 500000; ++cycle) {
    tick();
    if (top.led & 0x8) {
      std::cerr << "FAIL: PL smoke mismatch at cycle " << cycle << "\n";
      top.final();
      return 1;
    }
    if ((top.led & 0x6) == 0x6) {
      std::cout << "PASS: both synthetic ROI scores and labels match golden; cycles="
                << cycle << "\n";
      top.final();
      return 0;
    }
  }
  std::cerr << "FAIL: PL smoke timeout\n";
  top.final();
  return 1;
}

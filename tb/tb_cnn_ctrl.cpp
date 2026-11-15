#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "Vcnn_ctrl.h"
#include "verilated.h"

// Models the 64 KiB BRAM shared with cnn_ctrl's port B. Synchronous:
// at each posedge we first let cnn_ctrl sample the old dout, then perform
// the write (byte enables) and update dout from the (possibly new) address.
struct Bram {
  static constexpr uint32_t WORDS = 16384;
  std::vector<uint32_t> mem;
  uint32_t dout = 0;

  Bram() : mem(WORDS, 0) {}

  void step(Vcnn_ctrl *top, uint32_t byte_addr, uint8_t we,
            uint32_t din, bool en) {
    if (!en) return;
    // blk_mem_gen uses byte addresses on both ports and drops bits [1:0].
    uint32_t addr = (byte_addr >> 2) & (WORDS - 1);
    if (byte_addr & 3u) {
      std::cerr << "FAIL: unaligned BRAM port B address\n";
      std::exit(4);
    }
    if (we != 0) {
      for (int b = 0; b < 4; ++b) {
        if (we & (1 << b)) {
          uint32_t mask = 0xFFu << (8 * b);
          mem[addr] = (mem[addr] & ~mask) | (din & mask);
        }
      }
    }
    dout = mem[addr];
    top->bram_dout = dout;
  }
};

static bool load_hex(const std::string &path, std::vector<uint8_t> &out) {
  std::ifstream f(path);
  if (!f) return false;
  out.clear();
  std::string line;
  while (std::getline(f, line)) {
    if (line.empty()) continue;
    out.push_back(static_cast<uint8_t>(std::strtoul(line.c_str(), nullptr, 16)));
  }
  return out.size() == 1024;
}

static void pack_tensor(const std::vector<uint8_t> &bytes, Bram &bram) {
  for (uint32_t w = 0; w < 256; ++w) {
    uint32_t word = 0;
    for (int b = 0; b < 4; ++b) word |= uint32_t(bytes[4 * w + b]) << (8 * b);
    bram.mem[w] = word;
  }
}

struct Result {
  uint32_t label = 0xDEADBEEF;
  int32_t score0 = 0;
  int32_t score1 = 0;
  uint32_t first_word = 0;
  uint32_t last_word = 0;
  int32_t gap0 = 0;
  int32_t bias0 = 0;
};

static Result run_inference(Vcnn_ctrl *top, Bram &bram,
                            const std::string &hex_path) {
  std::vector<uint8_t> bytes;
  if (!load_hex(hex_path, bytes)) {
    std::cerr << "FAIL: cannot load " << hex_path << "\n";
    std::exit(2);
  }
  pack_tensor(bytes, bram);
  // Reset control/status/result words.
  bram.mem[257] = 0;
  bram.mem[258] = 0xDEADBEEF;
  bram.mem[259] = 0;
  bram.mem[260] = 0;
  bram.mem[261] = 0;
  bram.mem[262] = 0;
  bram.mem[263] = 0;
  bram.mem[264] = 0;
  bram.dout = bram.mem[256];  // preload CTRL read

  // Assert START.
  bram.mem[256] = 1;

  auto tick = [&]() {
    const uint32_t addr = top->bram_addr, din = top->bram_din;
    const uint8_t we = top->bram_we;
    const bool en = top->bram_en;
    top->clk = 1;
    top->eval();
    bram.step(top, addr, we, din, en);
    top->clk = 0;
    top->eval();
  };

  uint64_t max_cycles = 400000;
  for (uint64_t c = 0; c < max_cycles; ++c) {
    tick();
    // Status word (257): bit0 = DONE. dout reflects the address cnn_ctrl is
    // reading; poll the memory directly instead.
    if (bram.mem[257] & 1u) {
      if (bram.mem[256] != 0) {
        std::cerr << "FAIL: CTRL was not cleared before DONE\n";
        std::exit(6);
      }
      Result r;
      r.label = bram.mem[258] & 0xFF;
      r.score0 = static_cast<int32_t>(bram.mem[259]);
      r.score1 = static_cast<int32_t>(bram.mem[260]);
      r.first_word = bram.mem[261];
      r.last_word = bram.mem[262];
      r.gap0 = static_cast<int32_t>(bram.mem[263]);
      r.bias0 = static_cast<int32_t>(bram.mem[264]);
      if (r.bias0 != -15) {
        std::cerr << "FAIL: FC bias mismatch: " << r.bias0 << "\n";
        std::exit(7);
      }
      if (r.first_word != bram.mem[0] || r.last_word != bram.mem[255]) {
        std::cerr << "FAIL: BRAM port B tensor words mismatch: first="
                  << std::hex << r.first_word << " expected=" << bram.mem[0]
                  << " last=" << r.last_word << " expected=" << bram.mem[255]
                  << std::dec << "\n";
        std::exit(5);
      }
      // Drain a couple of cycles so the FSM returns to idle.
      for (int i = 0; i < 8; ++i) tick();
      // Clear START so the next run starts clean.
      bram.mem[256] = 0;
      return r;
    }
  }
  std::cerr << "FAIL: timeout waiting for DONE\n";
  std::exit(3);
}

int main(int argc, char **argv) {
  Verilated::commandArgs(argc, argv);
  std::string fixture = (argc > 1) ? argv[1] : "build/pl_smoke_fixture";

  Vcnn_ctrl *top = new Vcnn_ctrl;
  Bram bram;

  top->clk = 0;
  top->rst_n = 0;
  top->bram_dout = 0;

  auto tick = [&]() {
    const uint32_t addr = top->bram_addr, din = top->bram_din;
    const uint8_t we = top->bram_we;
    const bool en = top->bram_en;
    top->clk = 1;
    top->eval();
    bram.step(top, addr, we, din, en);
    top->clk = 0;
    top->eval();
  };

  for (int i = 0; i < 8; ++i) tick();
  top->rst_n = 1;

  // PRESENT -> label 0, score0=13, score1=0.
  {
    Result r = run_inference(top, bram, fixture + "/roi_present.hex");
    std::cout << "PRESENT  label=" << r.label
              << " score0=" << r.score0 << " score1=" << r.score1 << "\n";
    if (r.label != 0 || r.score0 != 13 || r.score1 != 0) {
      std::cerr << "FAIL: PRESENT mismatch\n";
      top->final();
      return 1;
    }
    if (r.gap0 != 28) {
      std::cerr << "FAIL: PRESENT GAP0 mismatch: " << r.gap0 << "\n";
      return 1;
    }
  }

  // MISSING -> label 1, score0=-9, score1=0.
  {
    Result r = run_inference(top, bram, fixture + "/roi_missing.hex");
    std::cout << "MISSING  label=" << r.label
              << " score0=" << r.score0 << " score1=" << r.score1 << "\n";
    if (r.label != 1 || r.score0 != -9 || r.score1 != 0) {
      std::cerr << "FAIL: MISSING mismatch\n";
      top->final();
      return 1;
    }
    if (r.gap0 != 6) {
      std::cerr << "FAIL: MISSING GAP0 mismatch: " << r.gap0 << "\n";
      return 1;
    }
  }

  std::cout << "PASS: cnn_ctrl label/score bit-exact on both synthetic ROIs\n";
  top->final();
  delete top;
  return 0;
}

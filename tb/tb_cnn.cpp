#include <algorithm>
#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "Vcnn_top.h"
#include "verilated.h"

namespace fs = std::filesystem;

struct Simulation {
  Vcnn_top *top;
  uint64_t cycles = 0;

  Simulation() {
    top = new Vcnn_top;
    top->clk = 0;
    top->rst_n = 0;
    top->in_we = 0;
    top->in_waddr = 0;
    top->in_wdata = 0;
    top->start = 0;
  }

  ~Simulation() {
    top->final();
    delete top;
  }

  void tick() {
    top->clk = 0;
    top->eval();
    top->clk = 1;
    top->eval();
    cycles++;
  }

  void reset(int cycles_count = 4) {
    top->rst_n = 0;
    top->in_we = 0;
    top->start = 0;
    for (int i = 0; i < cycles_count; ++i) {
      tick();
    }
    top->rst_n = 1;
    tick();
  }
};

std::vector<uint8_t> read_hex_image(const fs::path &path) {
  std::ifstream handle(path);
  if (!handle) {
    throw std::runtime_error("cannot open " + path.string());
  }
  std::vector<uint8_t> image;
  std::string line;
  while (std::getline(handle, line)) {
    if (line.empty()) {
      continue;
    }
    unsigned value = 0;
    std::istringstream stream(line);
    stream >> std::hex >> value;
    image.push_back(static_cast<uint8_t>(value & 0xFF));
  }
  if (image.size() != 1024) {
    throw std::runtime_error(path.string() + ": expected 1024 bytes, got " + std::to_string(image.size()));
  }
  return image;
}

int32_t sign_extend(uint32_t value) {
  return static_cast<int32_t>(value);
}

int main(int argc, char **argv) {
  if (argc != 3) {
    std::cerr << "usage: " << argv[0] << " <vector_dir> <output_dir>\n";
    return 1;
  }
  fs::path vector_dir = argv[1];
  fs::path output_dir = argv[2];
  fs::create_directories(output_dir);

  std::vector<fs::path> hex_files;
  for (const auto &entry : fs::directory_iterator(vector_dir)) {
    if (entry.is_regular_file() && entry.path().extension() == ".hex") {
      hex_files.push_back(entry.path());
    }
  }
  std::sort(hex_files.begin(), hex_files.end());
  if (hex_files.empty()) {
    std::cerr << "no .hex files in " << vector_dir << "\n";
    return 1;
  }

  std::ofstream csv(output_dir / "rtl_output.csv");
  csv << "image_id,label,score_present,score_missing,conv1_sum,pool1_sum,conv2_sum,pool2_sum,gap_sum,cycles\n";

  Simulation sim;
  sim.reset();

  for (const auto &hex_path : hex_files) {
    std::string image_id = hex_path.stem().string();
    std::vector<uint8_t> image = read_hex_image(hex_path);

    for (int i = 0; i < 1024; ++i) {
      sim.top->in_we = 1;
      sim.top->in_waddr = static_cast<uint16_t>(i & 0x3FF);
      sim.top->in_wdata = image[static_cast<size_t>(i)];
      sim.tick();
    }
    sim.top->in_we = 0;
    sim.top->start = 1;
    sim.tick();
    sim.top->start = 0;

    std::vector<std::vector<int32_t>> tensors(6);
    uint64_t start_cycle = sim.cycles;
    bool finished = false;
    uint32_t label = 0;
    int32_t score0 = 0;
    int32_t score1 = 0;

    for (int i = 0; i < 3000000; ++i) {
      if (sim.top->dbg_valid) {
        int tensor = static_cast<int>(sim.top->dbg_tensor);
        int index = static_cast<int>(sim.top->dbg_index);
        if (tensor >= 0 && tensor < static_cast<int>(tensors.size())) {
          if (tensors[static_cast<size_t>(tensor)].size() <= static_cast<size_t>(index)) {
            tensors[static_cast<size_t>(tensor)].resize(static_cast<size_t>(index) + 1, 0);
          }
          tensors[static_cast<size_t>(tensor)][static_cast<size_t>(index)] =
              sign_extend(static_cast<uint32_t>(sim.top->dbg_value));
        }
      }
      sim.tick();
      if (sim.top->done) {
        label = static_cast<uint32_t>(sim.top->label);
        score0 = sign_extend(static_cast<uint32_t>(sim.top->score0));
        score1 = sign_extend(static_cast<uint32_t>(sim.top->score1));
        finished = true;
        break;
      }
    }
    if (!finished) {
      std::cerr << image_id << ": timeout\n";
      return 1;
    }
    uint64_t elapsed = sim.cycles - start_cycle;

    int64_t sums[6] = {0, 0, 0, 0, 0, 0};
    for (int tensor = 1; tensor <= 5; ++tensor) {
      for (int32_t value : tensors[static_cast<size_t>(tensor)]) {
        sums[tensor] += static_cast<int64_t>(value);
      }
      std::ofstream dump(output_dir / ("tensor_" + std::to_string(tensor) + "_" + image_id + ".csv"));
      for (int32_t value : tensors[static_cast<size_t>(tensor)]) {
        dump << value << "\n";
      }
    }

    csv << image_id << ',' << label << ',' << score0 << ',' << score1 << ',' << sums[1] << ',' << sums[2] << ','
        << sums[3] << ',' << sums[4] << ',' << sums[5] << ',' << elapsed << '\n';
    std::cout << image_id << ": label=" << label << " score=(" << score0 << "," << score1 << ") cycles=" << elapsed
              << " conv1=" << sums[1] << " pool1=" << sums[2] << " conv2=" << sums[3] << " pool2=" << sums[4]
              << " gap=" << sums[5] << "\n";

    sim.reset(3);
  }

  csv.close();
  return 0;
}

#include <cstdint>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "Vtop.h"
#include "verilated.h"

namespace fs = std::filesystem;

constexpr int CLKS_PER_BIT = 8;

struct UartReceiver {
  int state = 0;
  int count = 0;
  int bit = 0;
  uint8_t shift = 0;
  std::vector<uint8_t> bytes;

  void step(int rx) {
    switch (state) {
      case 0:
        if (!rx) {
          state = 1;
          count = 0;
        }
        break;
      case 1:
        if (count == CLKS_PER_BIT / 2) {
          if (!rx) {
            state = 2;
            count = 0;
            bit = 0;
            shift = 0;
          } else {
            state = 0;
          }
        } else {
          count++;
        }
        break;
      case 2:
        if (count == CLKS_PER_BIT - 1) {
          shift |= static_cast<uint8_t>((rx & 1) << bit);
          count = 0;
          if (bit == 7) {
            bit = 0;
            state = 3;
          } else {
            bit++;
          }
        } else {
          count++;
        }
        break;
      case 3:
        if (count == CLKS_PER_BIT - 1) {
          bytes.push_back(shift);
          shift = 0;
          state = 0;
        } else {
          count++;
        }
        break;
      default:
        state = 0;
    }
  }
};

struct Sim {
  Vtop *top;
  UartReceiver receiver;
  uint64_t cycles = 0;

  Sim() {
    top = new Vtop;
    top->clk = 0;
    top->rst_n = 0;
    top->uart_rx = 1;
  }

  ~Sim() {
    top->final();
    delete top;
  }

  void tick() {
    receiver.step(top->uart_tx);
    top->clk = 0;
    top->eval();
    top->clk = 1;
    top->eval();
    cycles++;
  }

  void reset() {
    top->rst_n = 0;
    top->uart_rx = 1;
    for (int i = 0; i < 8; ++i) {
      tick();
    }
    top->rst_n = 1;
    tick();
  }

  void send_bit(int value) {
    top->uart_rx = value ? 1 : 0;
    for (int i = 0; i < CLKS_PER_BIT; ++i) {
      tick();
    }
  }

  void send_byte(uint8_t value) {
    send_bit(0);
    for (int bit = 0; bit < 8; ++bit) {
      send_bit((value >> bit) & 1);
    }
    send_bit(1);
  }

  void send_packet(
      uint8_t frame_id,
      const std::vector<uint8_t> &payload,
      bool corrupt_checksum,
      uint16_t length = 0x0400,
      int send_bytes = -1) {
    send_byte(0xA5);
    send_byte(0x5A);
    send_byte(0x01);
    send_byte(frame_id);
    uint8_t length_high = static_cast<uint8_t>(length >> 8);
    uint8_t length_low = static_cast<uint8_t>(length & 0xFF);
    send_byte(length_high);
    send_byte(length_low);
    uint8_t sum = static_cast<uint8_t>(0x01 + frame_id + length_high + length_low);
    int count = send_bytes < 0 ? static_cast<int>(payload.size()) : send_bytes;
    for (int i = 0; i < count; ++i) {
      uint8_t value = payload[static_cast<size_t>(i)];
      send_byte(value);
      sum = static_cast<uint8_t>(sum + value);
    }
    if (corrupt_checksum) {
      sum = static_cast<uint8_t>(sum ^ 0x5A);
    }
    send_byte(sum);
    for (int i = 0; i < CLKS_PER_BIT; ++i) {
      tick();
    }
  }

  bool wait_reply(size_t target, int timeout_cycles) {
    for (int i = 0; i < timeout_cycles; ++i) {
      if (receiver.bytes.size() >= target) {
        return true;
      }
      tick();
    }
    return receiver.bytes.size() >= target;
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

int main(int argc, char **argv) {
  if (argc != 4) {
    std::cerr << "usage: " << argv[0] << " <roi.hex> <expected_label> <output.csv>\n";
    return 1;
  }
  fs::path hex_path = argv[1];
  int expected_label = std::atoi(argv[2]);
  fs::path output_path = argv[3];
  std::vector<uint8_t> payload = read_hex_image(hex_path);
  fs::create_directories(output_path.parent_path());

  Sim sim;
  sim.reset();

  sim.send_packet(0x37, payload, false);
  if (!sim.wait_reply(4, 1000000)) {
    std::cerr << "timeout waiting for valid-packet reply, got " << sim.receiver.bytes.size() << " bytes\n";
    return 1;
  }
  std::vector<uint8_t> reply1(sim.receiver.bytes.begin(), sim.receiver.bytes.begin() + 4);
  sim.receiver.bytes.clear();

  sim.send_packet(0x38, payload, true);
  if (!sim.wait_reply(4, 1000000)) {
    std::cerr << "timeout waiting for checksum-error reply, got " << sim.receiver.bytes.size() << " bytes\n";
    return 1;
  }
  std::vector<uint8_t> reply2(sim.receiver.bytes.begin(), sim.receiver.bytes.begin() + 4);
  sim.receiver.bytes.clear();

  sim.send_packet(0x39, payload, false, 0x03FF, 0x03FF);
  if (!sim.wait_reply(4, 1000000)) {
    std::cerr << "timeout waiting for length-error reply, got " << sim.receiver.bytes.size() << " bytes\n";
    return 1;
  }
  std::vector<uint8_t> reply3(sim.receiver.bytes.begin(), sim.receiver.bytes.begin() + 4);
  sim.receiver.bytes.clear();

  sim.send_packet(0x3A, payload, false, 0x0400, 10);
  for (int i = 0; i < 300; ++i) {
    sim.tick();
  }
  sim.send_packet(0x3B, payload, false);
  if (!sim.wait_reply(4, 1000000)) {
    std::cerr << "timeout waiting for recovery reply, got " << sim.receiver.bytes.size() << " bytes\n";
    return 1;
  }
  std::vector<uint8_t> reply4(sim.receiver.bytes.begin(), sim.receiver.bytes.begin() + 4);

  bool pass1 = reply1[0] == 0x5A && reply1[1] == 0x37 && reply1[2] == expected_label && reply1[3] == 0x00;
  bool pass2 = reply2[0] == 0x5A && reply2[1] == 0x38 && reply2[3] == 0x01;
  bool pass3 = reply3[0] == 0x5A && reply3[1] == 0x39 && reply3[3] == 0x02;
  bool pass4 = reply4[0] == 0x5A && reply4[1] == 0x3B && reply4[2] == expected_label && reply4[3] == 0x00;

  std::ofstream csv(output_path);
  csv << "packet,expected_label,reply_sync,frame_id,label,status,pass\n";
  csv << "valid," << expected_label << ',' << static_cast<int>(reply1[0]) << ',' << static_cast<int>(reply1[1]) << ','
      << static_cast<int>(reply1[2]) << ',' << static_cast<int>(reply1[3]) << ',' << (pass1 ? 1 : 0) << '\n';
  csv << "bad_checksum," << expected_label << ',' << static_cast<int>(reply2[0]) << ','
      << static_cast<int>(reply2[1]) << ',' << static_cast<int>(reply2[2]) << ',' << static_cast<int>(reply2[3]) << ','
      << (pass2 ? 1 : 0) << '\n';
  csv << "bad_length," << expected_label << ',' << static_cast<int>(reply3[0]) << ','
      << static_cast<int>(reply3[1]) << ',' << static_cast<int>(reply3[2]) << ',' << static_cast<int>(reply3[3]) << ','
      << (pass3 ? 1 : 0) << '\n';
  csv << "recovery," << expected_label << ',' << static_cast<int>(reply4[0]) << ','
      << static_cast<int>(reply4[1]) << ',' << static_cast<int>(reply4[2]) << ',' << static_cast<int>(reply4[3]) << ','
      << (pass4 ? 1 : 0) << '\n';
  csv.close();

  std::cout << "valid reply:  " << static_cast<int>(reply1[0]) << " " << static_cast<int>(reply1[1]) << " "
            << static_cast<int>(reply1[2]) << " " << static_cast<int>(reply1[3]) << "\n";
  std::cout << "checksum reply: " << static_cast<int>(reply2[0]) << " " << static_cast<int>(reply2[1]) << " "
            << static_cast<int>(reply2[2]) << " " << static_cast<int>(reply2[3]) << "\n";
  std::cout << "length reply:   " << static_cast<int>(reply3[0]) << " " << static_cast<int>(reply3[1]) << " "
            << static_cast<int>(reply3[2]) << " " << static_cast<int>(reply3[3]) << "\n";
  std::cout << "recovery reply: " << static_cast<int>(reply4[0]) << " " << static_cast<int>(reply4[1]) << " "
            << static_cast<int>(reply4[2]) << " " << static_cast<int>(reply4[3]) << "\n";
  return pass1 && pass2 && pass3 && pass4 ? 0 : 1;
}

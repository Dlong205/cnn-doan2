set src_dir [file dirname [file normalize [info script]]]
set build_dir [file join $src_dir build]
# Thu tu chi muc chan (0..57) = thu tu trong list duoi day.
# J24: 7,8,9,10,11,12,13,14,17,18,19,20,21,22,23,24,25,26,29,30,31,32,33,34,35,36,37,38
# J25: 5,6,7,8,9,10,11,12,13,14,17,18,19,20,21,22,23,24,25,26,29,30,31,32,33,34,35,36,37,38
# Moi cap {pin iostandard}. Bo qua J24-7/8 (D8,D5) — bank VCCO=1.8 khong con site.
set pins {
  {W6 LVCMOS33} {V6 LVCMOS33} {W8 LVCMOS33} {V8 LVCMOS33} {W9 LVCMOS33} {W10 LVCMOS33}
  {V10 LVCMOS33} {V11 LVCMOS33} {Y13 LVCMOS33} {Y12 LVCMOS33} {Y6 LVCMOS33} {Y7 LVCMOS33} {Y8 LVCMOS33} {Y9 LVCMOS33}
  {Y11 LVCMOS33} {W11 LVCMOS33} {U5 LVCMOS33} {T5 LVCMOS33} {V7 LVCMOS33} {U7 LVCMOS33} {U8 LVCMOS33} {U9 LVCMOS33}
  {U10 LVCMOS33} {T9 LVCMOS33} {V5 LVCMOS33} {U15 LVCMOS33}
  {T11 LVCMOS33} {T10 LVCMOS33} {T12 LVCMOS33} {U12 LVCMOS33} {U13 LVCMOS33} {V13 LVCMOS33} {T14 LVCMOS33} {T15 LVCMOS33}
  {V17 LVCMOS33} {V18 LVCMOS33} {T16 LVCMOS33} {U17 LVCMOS33} {P15 LVCMOS33} {P16 LVCMOS33} {P14 LVCMOS33} {R14 LVCMOS33}
  {V16 LVCMOS33} {W16 LVCMOS33} {W18 LVCMOS33} {W19 LVCMOS33} {U18 LVCMOS33} {U19 LVCMOS33} {R16 LVCMOS33} {R17 LVCMOS33}
  {W15 LVCMOS33} {V12 LVCMOS33} {W13 LVCMOS33} {V15 LVCMOS33} {R19 LVCMOS33} {P19 LVCMOS33}
}
create_project -force uart_hello $build_dir -part xc7z020clg400-2
set xdc_file [file join $build_dir uart_hello_active.xdc]
set fp [open $xdc_file w]
puts $fp "set_property -dict {PACKAGE_PIN N18 IOSTANDARD LVCMOS33} \[get_ports clk]"
puts $fp "create_clock -name clk -period 20.000 \[get_ports clk]"
puts $fp "set_property -dict {PACKAGE_PIN G19 IOSTANDARD LVCMOS33} \[get_ports rst_n]"
set i 0
foreach pair $pins {
    lassign $pair p std
    puts $fp "set_property -dict {PACKAGE_PIN $p IOSTANDARD $std PULLTYPE PULLUP} \[get_ports {txd_od\[$i]}]"
    incr i
}
puts $fp "set_property -dict {PACKAGE_PIN K16 IOSTANDARD LVCMOS33} \[get_ports {led\[0]}]"
puts $fp "set_property -dict {PACKAGE_PIN J16 IOSTANDARD LVCMOS33} \[get_ports {led\[1]}]"
puts $fp "set_property -dict {PACKAGE_PIN K14 IOSTANDARD LVCMOS33} \[get_ports {led\[2]}]"
puts $fp "set_property -dict {PACKAGE_PIN J14 IOSTANDARD LVCMOS33} \[get_ports {led\[3]}]"
close $fp
add_files -norecurse [file join $src_dir uart_hello_top.sv]
add_files -norecurse [file join $src_dir .. .. .. rtl uart_tx.sv]
add_files -fileset constrs_1 -norecurse $xdc_file
set_property file_type SystemVerilog [get_files *.sv]
set_property top uart_hello_top [current_fileset]
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Build failed: [get_property STATUS [get_runs impl_1]]"
}
puts "BITSTREAM_OK pins=[llength $pins]"

set src_dir [file dirname [file normalize [info script]]]
set build_dir [file join $src_dir build]
if {[info exists ::env(CNN_BUILD_DIR)] && $::env(CNN_BUILD_DIR) ne ""} {
    set build_dir [file normalize $::env(CNN_BUILD_DIR)]
}
set repo_dir [file normalize [file join $src_dir .. .. ..]]
if {![info exists ::env(EBF_ZYNQ7_BD_TCL)] || $::env(EBF_ZYNQ7_BD_TCL) eq ""} {
    error "Set EBF_ZYNQ7_BD_TCL to the board vendor's zynq7_bd.tcl (not redistributed in this repository)."
}
set bd_tcl_src [file normalize $::env(EBF_ZYNQ7_BD_TCL)]
if {![file isfile $bd_tcl_src]} { error "Block-design Tcl not found: $bd_tcl_src" }
set fixture_dir [file normalize [file join $repo_dir build pl_smoke_fixture]]
set weight_dir $fixture_dir
if {[info exists ::env(CNN_WEIGHT_DIR)] && $::env(CNN_WEIGHT_DIR) ne ""} {
    set weight_dir [file normalize $::env(CNN_WEIGHT_DIR)]
}

foreach name {conv1_w.mem conv1_b.mem conv2_w.mem conv2_b.mem fc_w.mem fc_b.mem model_int8_params.sv} {
    if {![file exists [file join $weight_dir $name]]} {
        error "Missing $name in $weight_dir"
    }
}
puts "CNN_WEIGHT_DIR: $weight_dir"
puts "CNN_BUILD_DIR: $build_dir"

create_project -force cnn_axi $build_dir -part xc7z020clg400-2

# ps7 (UART0 + DDR + FCLK0 50MHz + M_AXI_GP0) tu BD cua tutorial, patch version.
set bd_tcl [file join $build_dir zynq7_bd_patched.tcl]
set fi [open $bd_tcl_src r]
set fo [open $bd_tcl w]
puts -nonewline $fo [string map {2018.3 2020.1} [read $fi]]
close $fi
close $fo
source $bd_tcl
open_bd_design [get_files zynq7.bd]

set_property -dict [list CONFIG.PCW_USE_M_AXI_GP0 {1} CONFIG.PCW_EN_CLK0_PORT {1} \
    CONFIG.PCW_EN_RST0_PORT {1} CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ {50}] \
    [get_bd_cells processing_system7_0]

# BRAM chung: port A (AXI, 32-bit) cho PS, port B (32-bit, doc+ghi) cho cnn_ctrl.
create_bd_cell -type ip -vlnv xilinx.com:ip:axi_bram_ctrl:4.1 axi_bram_ctrl_0
set_property -dict [list CONFIG.SINGLE_PORT_BRAM {1} CONFIG.PROTOCOL {AXI4Lite} \
    CONFIG.DATA_WIDTH {32} CONFIG.ECC_TYPE {0}] [get_bd_cells axi_bram_ctrl_0]
catch {set_property CONFIG.MEM_DEPTH {16384} [get_bd_cells axi_bram_ctrl_0]} m
puts "MEM_DEPTH_SET: $m"

create_bd_cell -type ip -vlnv xilinx.com:ip:blk_mem_gen:8.4 blk_mem_gen_0
set_property CONFIG.Memory_Type {True_Dual_Port_RAM} [get_bd_cells blk_mem_gen_0]
set_property -dict [list \
    CONFIG.Write_Width_A {32} CONFIG.Read_Width_A {32} CONFIG.Write_Depth_A {16384} \
    CONFIG.Write_Width_B {32} CONFIG.Read_Width_B {32} \
    CONFIG.Enable_B {Use_ENB_Pin} \
    CONFIG.Register_PortB_Output_of_Memory_Primitives {false}] [get_bd_cells blk_mem_gen_0]
connect_bd_intf_net [get_bd_intf_pins axi_bram_ctrl_0/BRAM_PORTA] \
                    [get_bd_intf_pins blk_mem_gen_0/BRAM_PORTA]

# cnn_ctrl doc/ghi port B cua BRAM. BD module reference can Verilog/SystemVerilog
# nhu la top file; dung wrapper Verilog de cnn_ctrl (.sv) lot vao BD.
add_files -norecurse [glob [file join $repo_dir rtl *.sv]]
add_files -norecurse [file join $weight_dir model_int8_params.sv]
add_files -norecurse [file join $src_dir cnn_ctrl_wrap.v]
set_property file_type SystemVerilog [get_files *.sv]
set_property include_dirs [list $weight_dir] [current_fileset]
set_property verilog_define [list WEIGHT_DIR=\"$weight_dir\"] [current_fileset]
update_compile_order -fileset sources_1
create_bd_cell -type module -reference cnn_ctrl_wrap cnn_0

connect_bd_net [get_bd_pins cnn_0/clk]      [get_bd_pins blk_mem_gen_0/clkb]
connect_bd_net [get_bd_pins cnn_0/bram_en]  [get_bd_pins blk_mem_gen_0/enb]
connect_bd_net [get_bd_pins cnn_0/bram_we]  [get_bd_pins blk_mem_gen_0/web]
connect_bd_net [get_bd_pins cnn_0/bram_addr] [get_bd_pins blk_mem_gen_0/addrb]
connect_bd_net [get_bd_pins cnn_0/bram_din] [get_bd_pins blk_mem_gen_0/dinb]
connect_bd_net [get_bd_pins cnn_0/bram_dout] [get_bd_pins blk_mem_gen_0/doutb]

# Port B reset = 0 (khong dung reset cho BRAM, giong camera_ps_dump).
create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 const0
set_property CONFIG.CONST_VAL {0} [get_bd_cells const0]
connect_bd_net [get_bd_pins const0/dout] [get_bd_pins blk_mem_gen_0/rstb]

# Clock/reset: port B cua BRAM dung FCLK_CLK0 (qua proc_sys_reset) nhu cnn_ctrl.
# No cnn_0/clk vao clk dong do AXI de ca hai cung 50 MHz, giam CDC.
apply_bd_automation -rule xilinx.com:bd_rule:axi4 \
    -config {Master "/processing_system7_0/M_AXI_GP0" Clk "/processing_system7_0/FCLK_CLK0"} \
    [get_bd_intf_pins axi_bram_ctrl_0/S_AXI]

# cnn_ctrl chay theo clk 50 MHz = FCLK_CLK0. Lay clock day du nhat tu AXI interconnect.
set clk_src [get_bd_pins processing_system7_0/FCLK_CLK0]
connect_bd_net $clk_src [get_bd_pins cnn_0/clk]

# Reset cho cnn_ctrl: dung FCLK_RESET0_N truc tiep (active low, cnn_ctrl dung rst_n).
set rstcell [get_bd_cells -hier -filter {VLNV =~ "*proc_sys_reset*"}]
set extr [get_bd_pins $rstcell/ext_reset_in]
set dcml [get_bd_pins $rstcell/dcm_locked]
if {[llength [get_bd_nets -of_objects $extr]] == 0} {
    connect_bd_net [get_bd_pins processing_system7_0/FCLK_RESET0_N] $extr
    puts "WIRED: ext_reset_in <- FCLK_RESET0_N"
}
if {[llength [get_bd_nets -of_objects $dcml]] == 0} {
    create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 const1
    set_property CONFIG.CONST_VAL {1} [get_bd_cells const1]
    connect_bd_net [get_bd_pins const1/dout] $dcml
    puts "WIRED: dcm_locked <- 1"
}
connect_bd_net [get_bd_pins processing_system7_0/FCLK_RESET0_N] [get_bd_pins cnn_0/rst_n]

# cnn_ctrl chay bang FCLK_CLK0 (khong dung oscillator ngoai). Port ngoai chi la led.
create_bd_port -dir O -from 3 -to 0 led
connect_bd_net [get_bd_ports led] [get_bd_pins cnn_0/led]

# Dia chi BRAM trong khong gian PS (64KB)
foreach seg [get_bd_addr_segs processing_system7_0/Data/*] {
    catch {set_property range 64K $seg} rm
    puts "ADDR_SEG: $seg OFFSET=[get_property OFFSET $seg] RANGE=[get_property RANGE $seg] ($rm)"
}

save_bd_design
validate_bd_design
set wrapper [make_wrapper -files [get_files zynq7.bd] -top]
puts "WRAPPER: $wrapper"
add_files -norecurse [lindex $wrapper 0]
set_property top zynq7_wrapper [current_fileset]
update_compile_order -fileset sources_1

add_files -fileset constrs_1 -norecurse [file join $src_dir cnn_axi.xdc]

launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Build failed: [get_property STATUS [get_runs impl_1]]"
}
puts "BITSTREAM_OK: [file join $build_dir cnn_axi.runs impl_1 zynq7_wrapper.bit]"

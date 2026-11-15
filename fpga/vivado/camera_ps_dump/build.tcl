set src_dir [file dirname [file normalize [info script]]]
set build_dir [file join $src_dir build]
set repo_dir [file normalize [file join $src_dir .. .. ..]]
if {![info exists ::env(EBF_ZYNQ7_BD_TCL)] || $::env(EBF_ZYNQ7_BD_TCL) eq ""} {
    error "Set EBF_ZYNQ7_BD_TCL to the board vendor's zynq7_bd.tcl (not redistributed in this repository)."
}
set bd_tcl_src [file normalize $::env(EBF_ZYNQ7_BD_TCL)]
if {![file isfile $bd_tcl_src]} { error "Block-design Tcl not found: $bd_tcl_src" }

create_project -force camera_ps_dump $build_dir -part xc7z020clg400-2

# Lay cau hinh ps7 (UART0 + DDR + FCLK0 50MHz) tu BD cua tutorial, sua check version.
set bd_tcl [file join $build_dir zynq7_bd_patched.tcl]
set fi [open $bd_tcl_src r]
set fo [open $bd_tcl w]
puts -nonewline $fo [string map {2018.3 2020.1} [read $fi]]
close $fi
close $fo
source $bd_tcl
open_bd_design [get_files zynq7.bd]

# Bat M_AXI_GP0 + FCLK_CLK0 + FCLK_RESET0_N cho PS truoc khi automation noi AXI.
set_property -dict [list CONFIG.PCW_USE_M_AXI_GP0 {1} CONFIG.PCW_EN_CLK0_PORT {1} \
    CONFIG.PCW_EN_RST0_PORT {1} CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ {50}] \
    [get_bd_cells processing_system7_0]

# BRAM chung: port A (AXI, 32-bit) cho PS, port B (8-bit) cho capture.
create_bd_cell -type ip -vlnv xilinx.com:ip:axi_bram_ctrl:4.1 axi_bram_ctrl_0
set_property -dict [list CONFIG.SINGLE_PORT_BRAM {1} CONFIG.PROTOCOL {AXI4Lite} \
    CONFIG.DATA_WIDTH {32} CONFIG.ECC_TYPE {0}] [get_bd_cells axi_bram_ctrl_0]
catch {set_property CONFIG.MEM_DEPTH {16384} [get_bd_cells axi_bram_ctrl_0]} m
puts "MEM_DEPTH_SET: $m"
create_bd_cell -type ip -vlnv xilinx.com:ip:blk_mem_gen:8.4 blk_mem_gen_0
# Memory_Type reset cac tham so khac ve mac dinh -> set rieng, sau do set chieu sau.
set_property CONFIG.Memory_Type {True_Dual_Port_RAM} [get_bd_cells blk_mem_gen_0]
set_property -dict [list \
    CONFIG.Write_Width_A {32} CONFIG.Read_Width_A {32} CONFIG.Write_Depth_A {16384} \
    CONFIG.Write_Width_B {32} CONFIG.Read_Width_B {32} \
    CONFIG.Enable_B {Use_ENB_Pin} \
    CONFIG.Register_PortB_Output_of_Memory_Primitives {false}] [get_bd_cells blk_mem_gen_0]
puts "BRAM_DEPTH_CHECK: [get_property CONFIG.Write_Depth_A [get_bd_cells blk_mem_gen_0]]"
connect_bd_intf_net [get_bd_intf_pins axi_bram_ctrl_0/BRAM_PORTA] \
                    [get_bd_intf_pins blk_mem_gen_0/BRAM_PORTA]

# RTL capture nhu module trong BD.
add_files -norecurse [file join $src_dir camera_capture_core.v]
add_files -norecurse [file join $repo_dir fpga vivado camera_init_probe camera_init_probe_top.sv]
set_property file_type SystemVerilog [get_files *.sv]
set_property verilog_define [list OV2640_EXPORT_DONE \
    "OV2640_INIT_FILE=\"$repo_dir/fpga/vivado/camera_init_probe/ov2640_cif_init.mem\""] [current_fileset]
update_compile_order -fileset sources_1
create_bd_cell -type module -reference camera_capture_core cap_0

connect_bd_net [get_bd_pins cap_0/bram_clk]  [get_bd_pins blk_mem_gen_0/clkb]
connect_bd_net [get_bd_pins cap_0/bram_en]   [get_bd_pins blk_mem_gen_0/enb]
connect_bd_net [get_bd_pins cap_0/bram_we]   [get_bd_pins blk_mem_gen_0/web]
connect_bd_net [get_bd_pins cap_0/bram_addr] [get_bd_pins blk_mem_gen_0/addrb]
connect_bd_net [get_bd_pins cap_0/bram_din]  [get_bd_pins blk_mem_gen_0/dinb]
connect_bd_net [get_bd_pins cap_0/bram_dout] [get_bd_pins blk_mem_gen_0/doutb]

create_bd_cell -type ip -vlnv xilinx.com:ip:xlconstant:1.1 const0
set_property CONFIG.CONST_VAL {0} [get_bd_cells const0]
connect_bd_net [get_bd_pins const0/dout] [get_bd_pins blk_mem_gen_0/rstb]

# AXI: PS M_AXI_GP0 -> axi_bram_ctrl (clock = FCLK_CLK0)
apply_bd_automation -rule xilinx.com:bd_rule:axi4 \
    -config {Master "/processing_system7_0/M_AXI_GP0" Clk "/processing_system7_0/FCLK_CLK0"} \
    [get_bd_intf_pins axi_bram_ctrl_0/S_AXI]

# proc_sys_reset: dam bao co reset tu FCLK_RESET0_N va dcm_locked=1,
# neu khong no giu axi_bram_ctrl trong reset mai mai.
set rstcell [get_bd_cells -hier -filter {VLNV =~ "*proc_sys_reset*"}]
puts "RSTCELL: $rstcell"
set extr [get_bd_pins $rstcell/ext_reset_in]
set dcml [get_bd_pins $rstcell/dcm_locked]
foreach p [get_bd_pins $rstcell/*] {
    set nets [get_bd_nets -of_objects $p]
    puts "RSTPIN $p -> [expr {[llength $nets] ? $nets : {UNCONNECTED}}]"
}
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

# Dua cong cua cap_0 ra ngoai BD.
proc ext {name dir {from -1}} {
    if {$from >= 0} {
        create_bd_port -dir $dir -from $from -to 0 $name
    } else {
        create_bd_port -dir $dir $name
    }
    connect_bd_net [get_bd_ports $name] [get_bd_pins cap_0/$name]
}
ext clk I
ext rst_n I
ext cam_scl IO
ext cam_sda IO
ext cam_reset_n O
ext cam_pwdn O
ext cam_pclk I
ext cam_vsync I
ext cam_href I
ext cam_data I 7
ext led O 3

# Dia chi BRAM trong khong gian PS (phai 64KB)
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

add_files -fileset constrs_1 -norecurse [file join $src_dir camera_ps_dump.xdc]

launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Build failed: [get_property STATUS [get_runs impl_1]]"
}
puts "BITSTREAM_OK: [file join $build_dir camera_ps_dump.runs impl_1 zynq7_wrapper.bit]"

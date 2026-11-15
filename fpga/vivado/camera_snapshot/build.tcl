set src_dir [file dirname [file normalize [info script]]]
set pinmap J9
if {[info exists ::env(CAM_PINMAP)]} {set pinmap $::env(CAM_PINMAP)}
if {$pinmap ni {J9 J24}} {error "CAM_PINMAP must be J9 or J24"}
set build_dir [file join $src_dir [expr {$pinmap eq "J24" ? "build_j24" : "build"}]]
set mem [file join $src_dir ov2640_cif_full.mem]
if {![info exists ::env(CAM_UART_TX_PIN)]} {
    error "Set CAM_UART_TX_PIN to the FPGA package pin wired to CH340 RXD"
}
set tx_pin $::env(CAM_UART_TX_PIN)
if {![regexp {^[A-Z]{1,2}[0-9]{1,2}$} $tx_pin]} {
    error "Invalid FPGA package pin: $tx_pin"
}
set vsync_pin M19
if {[info exists ::env(CAM_VSYNC_PIN)]} {
    set vsync_pin $::env(CAM_VSYNC_PIN)
}
if {$vsync_pin ni {M19 W6}} {
    error "CAM_VSYNC_PIN must be M19 (camera connector) or W6 (J24 pin 9)"
}
if {$pinmap eq "J24" && $tx_pin ne "W9"} {
    error "J24 camera pinmap reserves W9 for UART TX"
}
create_project -force camera_snapshot $build_dir -part xc7z020clg400-2
set active_xdc [file join $build_dir camera_snapshot_active.xdc]
set xdc_name [expr {$pinmap eq "J24" ? "camera_snapshot_j24.xdc" : "camera_snapshot.xdc"}]
set src_xdc [open [file join $src_dir $xdc_name] r]
set dst_xdc [open $active_xdc w]
set xdc_text [read $src_xdc]
if {$pinmap eq "J9"} {
    set xdc_text [string map [list {PACKAGE_PIN M19 IOSTANDARD LVCMOS33} "PACKAGE_PIN $vsync_pin IOSTANDARD LVCMOS33"] $xdc_text]
}
puts -nonewline $dst_xdc $xdc_text
puts $dst_xdc "set_property -dict {PACKAGE_PIN $tx_pin IOSTANDARD LVCMOS33} \[get_ports uart_tx_pin\]"
close $src_xdc
close $dst_xdc
add_files -norecurse [file join $src_dir camera_snapshot_top.sv]
add_files -norecurse [file join $src_dir .. camera_init_probe camera_init_probe_top.sv]
add_files -norecurse [file join $src_dir .. .. .. rtl uart_tx.sv]
add_files -fileset constrs_1 -norecurse $active_xdc
set_property file_type SystemVerilog [get_files *.sv]
set_property verilog_define [list OV2640_EXPORT_DONE OV2640_INIT_FILE=\"$mem\"] [current_fileset]
set_property top camera_snapshot_top [current_fileset]
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Build failed: [get_property STATUS [get_runs impl_1]]"
}
puts "BITSTREAM_OK: [file join $build_dir camera_snapshot.runs impl_1 camera_snapshot_top.bit]"

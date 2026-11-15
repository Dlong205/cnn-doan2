set src_dir [file dirname [file normalize [info script]]]
set pinmap J9
if {[info exists ::env(CAM_PINMAP)]} {set pinmap $::env(CAM_PINMAP)}
if {$pinmap ni {J9 J24}} {error "CAM_PINMAP must be J9 or J24"}
set build_name [expr {$pinmap eq "J24" ? "build_j24" : "build"}]
set project_dir [file join $src_dir $build_name]
set init_dir [file join $src_dir .. camera_init_probe]
create_project -force camera_diag $project_dir -part xc7z020clg400-2
add_files -norecurse [file join $src_dir camera_diag_top.sv]
add_files -norecurse [file join $init_dir camera_init_probe_top.sv]
add_files -norecurse [file join $src_dir .. .. .. rtl uart_tx.sv]
set xdc [file join $project_dir camera_diag.xdc]
set xdc_name [expr {$pinmap eq "J24" ? "camera_snapshot_j24.xdc" : "camera_snapshot.xdc"}]
set in [open [file join $src_dir .. camera_snapshot $xdc_name] r]
set out [open $xdc w]
set xdc_text [read $in]
if {$pinmap eq "J9"} {
  # Current mixed wiring: camera signals at J9, VSYNC moved to J24-9/W6.
  set xdc_text [string map {{PACKAGE_PIN M19 IOSTANDARD LVCMOS33} {PACKAGE_PIN W6 IOSTANDARD LVCMOS33 PULLDOWN true}} $xdc_text]
}
puts -nonewline $out $xdc_text
puts $out {set_property -dict {PACKAGE_PIN W9 IOSTANDARD LVCMOS33} [get_ports uart_tx_pin]}
close $in
close $out
add_files -fileset constrs_1 -norecurse $xdc
set_property file_type SystemVerilog [get_files *.sv]
set mem [file join $src_dir .. camera_snapshot ov2640_cif_full.mem]
set_property verilog_define [list OV2640_EXPORT_DONE OV2640_INIT_FILE=\"$mem\"] [current_fileset]
set_property top camera_diag_top [current_fileset]
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
  error "Build failed: [get_property STATUS [get_runs impl_1]]"
}
puts "BITSTREAM_OK: [file join $project_dir camera_diag.runs impl_1 camera_diag_top.bit]"

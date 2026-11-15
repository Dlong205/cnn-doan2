set src_dir [file dirname [file normalize [info script]]]
set vendor_dir [file normalize [file join $src_dir .. .. vendor digilent_rgb2dvi]]
set init_dir [file normalize [file join $src_dir .. camera_init_probe]]
set project_dir [file join $src_dir build_preview_bars]
create_project -force camera_preview_bars $project_dir -part xc7z020clg400-2
add_files -norecurse [file join $src_dir camera_preview_top.sv]
add_files -norecurse [file join $init_dir camera_init_probe_top.sv]
foreach name {DVI_Constants.vhd SyncAsync.vhd SyncAsyncReset.vhd ClockGen.vhd OutputSERDES.vhd TMDS_Encoder.vhd rgb2dvi.vhd} {
  add_files -norecurse [file join $vendor_dir $name]
}
set xdc [file join $project_dir camera_preview_bars.xdc]
set in [open [file join $src_dir .. camera_snapshot camera_snapshot_j24.xdc] r]
set out [open $xdc w]
puts -nonewline $out [read $in]
close $in
set in [open [file join $src_dir hdmi_test.xdc] r]
foreach line [split [read $in] "\n"] {
  if {[string match *hdmi* $line]} {puts $out $line}
}
close $in
close $out
add_files -fileset constrs_1 -norecurse $xdc
set_property file_type SystemVerilog [get_files camera_preview_top.sv]
set mem [file join $src_dir .. camera_snapshot ov2640_cif_full.mem]
set_property verilog_define [list OV2640_EXPORT_DONE OV2640_INIT_FILE=\"$mem\" PREVIEW_GRAY_ONLY PREVIEW_CAMERA_BARS] [current_fileset]
set_property top camera_preview_top [current_fileset]
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
  error "Build failed: [get_property STATUS [get_runs impl_1]]"
}
puts "BITSTREAM_OK: [file join $project_dir camera_preview_bars.runs impl_1 camera_preview_top.bit]"

set src_dir [file dirname [file normalize [info script]]]
set vendor_dir [file normalize [file join $src_dir .. .. vendor digilent_rgb2dvi]]
set project_dir [file join $src_dir build_test]
create_project -force hdmi_test $project_dir -part xc7z020clg400-2
add_files -norecurse [file join $src_dir hdmi_test_top.sv]
foreach name {DVI_Constants.vhd SyncAsync.vhd SyncAsyncReset.vhd ClockGen.vhd OutputSERDES.vhd TMDS_Encoder.vhd rgb2dvi.vhd} {
  add_files -norecurse [file join $vendor_dir $name]
}
add_files -fileset constrs_1 -norecurse [file join $src_dir hdmi_test.xdc]
set_property file_type SystemVerilog [get_files hdmi_test_top.sv]
set_property top hdmi_test_top [current_fileset]
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
  error "Build failed: [get_property STATUS [get_runs impl_1]]"
}
puts "BITSTREAM_OK: [file join $project_dir hdmi_test.runs impl_1 hdmi_test_top.bit]"

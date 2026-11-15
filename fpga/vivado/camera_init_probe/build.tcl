set src_dir [file dirname [file normalize [info script]]]
set build_dir [file join $src_dir "build"]
set mem [file join $src_dir "ov2640_cif_init.mem"]
create_project -force camera_init_probe $build_dir -part xc7z020clg400-2
add_files -norecurse [file join $src_dir "camera_init_probe_top.sv"]
add_files -fileset constrs_1 -norecurse [file join $src_dir "camera_init_probe.xdc"]
set_property file_type SystemVerilog [get_files *.sv]
set_property verilog_define [list OV2640_INIT_FILE=\"$mem\"] [current_fileset]
set_property top camera_init_probe_top [current_fileset]
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Build failed: [get_property STATUS [get_runs impl_1]]"
}
set bit [file join $build_dir "camera_init_probe.runs" "impl_1" "camera_init_probe_top.bit"]
puts "BITSTREAM_OK: $bit"

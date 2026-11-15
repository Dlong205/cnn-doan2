# Build LED blink smoke test (PL-only, nap qua JTAG)
set part "xc7z020clg400-2"
set src_dir [file dirname [file normalize [info script]]]
if {[info exists ::env(LED_BUILD_DIR)]} {
    set build_dir [file normalize $::env(LED_BUILD_DIR)]
} else {
    set build_dir [file join $src_dir "build"]
}

create_project -force led_blink $build_dir -part $part
add_files -norecurse [file join $src_dir "blink_top.v"]
add_files -fileset constrs_1 -norecurse [file join $src_dir "led_blink.xdc"]
set_property top blink_top [current_fileset]

launch_runs synth_1 -jobs 4
wait_on_run synth_1
if {[get_property PROGRESS [get_runs synth_1]] != "100%"} {
    puts "SYNTH_FAIL"
    exit 1
}

launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {[get_property PROGRESS [get_runs impl_1]] != "100%"} {
    puts "IMPL_FAIL"
    exit 1
}

set bit [file join $build_dir "led_blink.runs" "impl_1" "blink_top.bit"]
puts "BITSTREAM_OK: $bit"

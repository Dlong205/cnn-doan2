set src_dir [file dirname [file normalize [info script]]]
if {[info exists ::env(LED_BUILD_DIR)]} {
    set build_dir [file normalize $::env(LED_BUILD_DIR)]
} else {
    set build_dir [file join $src_dir "build"]
}
set bit [file join $build_dir "led_blink.runs" "impl_1" "blink_top.bit"]
if {![file exists $bit]} {
    error "Bitstream not found: $bit"
}

open_hw_manager
connect_hw_server
set targets [get_hw_targets]
if {[llength $targets] != 1} {
    error "Expected one JTAG target, found: $targets"
}
open_hw_target [lindex $targets 0]
set chips [get_hw_devices xc7z020*]
if {[llength $chips] != 1} {
    error "Expected one XC7Z020 in JTAG chain, found: [get_hw_devices]"
}
set chip [lindex $chips 0]
set_property PROGRAM.FILE $bit $chip
program_hw_devices $chip
refresh_hw_device $chip
puts "PROGRAMMED_DEVICE: [get_property NAME $chip]"
puts "PROGRAMMED_BITSTREAM: $bit"
close_hw_target
disconnect_hw_server
close_hw_manager

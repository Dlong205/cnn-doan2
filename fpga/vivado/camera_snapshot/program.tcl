set src_dir [file dirname [file normalize [info script]]]
set pinmap J9
if {[info exists ::env(CAM_PINMAP)]} {set pinmap $::env(CAM_PINMAP)}
if {$pinmap ni {J9 J24}} {error "CAM_PINMAP must be J9 or J24"}
set build_name [expr {$pinmap eq "J24" ? "build_j24" : "build"}]
set bit [file join $src_dir $build_name camera_snapshot.runs impl_1 camera_snapshot_top.bit]
if {![file exists $bit]} {error "Bitstream not found: $bit"}
open_hw_manager
connect_hw_server
set targets [get_hw_targets]
if {[llength $targets] != 1} {error "Expected one JTAG target, found: $targets"}
open_hw_target [lindex $targets 0]
set chips [get_hw_devices xc7z020*]
if {[llength $chips] != 1} {error "Expected one XC7Z020, found: [get_hw_devices]"}
set chip [lindex $chips 0]
set_property PROGRAM.FILE $bit $chip
program_hw_devices $chip
refresh_hw_device $chip
puts "PROGRAMMED_DEVICE: [get_property NAME $chip]"
puts "PROGRAMMED_BITSTREAM: $bit"
close_hw_target
disconnect_hw_server
close_hw_manager

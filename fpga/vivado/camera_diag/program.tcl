set src_dir [file dirname [file normalize [info script]]]
set pinmap J9
if {[info exists ::env(CAM_PINMAP)]} {set pinmap $::env(CAM_PINMAP)}
if {$pinmap ni {J9 J24}} {error "CAM_PINMAP must be J9 or J24"}
set build_name [expr {$pinmap eq "J24" ? "build_j24" : "build"}]
set bit [file join $src_dir $build_name camera_diag.runs impl_1 camera_diag_top.bit]
if {![file exists $bit]} {error "Bitstream not found: $bit"}
open_hw_manager
connect_hw_server
open_hw_target
set chip [lindex [get_hw_devices xc7z020*] 0]
set_property PROGRAM.FILE $bit $chip
program_hw_devices $chip
puts "PROGRAMMED_DEVICE: [get_property NAME $chip]"
close_hw_manager

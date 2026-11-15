set src_dir [file dirname [file normalize [info script]]]
open_hw_manager
connect_hw_server
open_hw_target
set dev [get_hw_devices *xc7z020*]
current_hw_device [lindex $dev 0]
set_property PROGRAM.FILE [file join $src_dir build uart_hello.runs impl_1 uart_hello_top.bit] [current_hw_device]
program_hw_devices [current_hw_device]
puts "PROG_OK"
close_hw_manager
exit

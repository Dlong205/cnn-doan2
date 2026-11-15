open_hw_manager
if {[catch {connect_hw_server} err]} {
    puts "HW_SERVER_ERROR: $err"
    exit 2
}
set targets [get_hw_targets]
puts "HW_TARGETS: $targets"
foreach target $targets {
    if {[catch {open_hw_target $target} err]} {
        puts "HW_TARGET_ERROR $target: $err"
        continue
    }
    puts "HW_DEVICES $target: [get_hw_devices]"
    foreach device [get_hw_devices] {
        puts "HW_DEVICE_NAME: [get_property NAME $device]"
        puts "HW_DEVICE_PART: [get_property PART $device]"
    }
    close_hw_target
}
disconnect_hw_server
close_hw_manager

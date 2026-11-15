if {[info exists ::env(XILINX_PART)]} {
    set part $::env(XILINX_PART)
} else {
    set part "xc7z020clg400-2"
}
if {[info exists ::env(MODEL_DIR)]} {
    set model_dir [file normalize $::env(MODEL_DIR)]
} else {
    set model_dir [file normalize [file join [pwd] ".." ".." "models"]]
}
if {[info exists ::env(CLK_PERIOD_NS)]} {
    set clk_period $::env(CLK_PERIOD_NS)
} else {
    set clk_period 20.0
}
set build_dir [file normalize [file join [pwd] "build"]]
set repo_dir [file normalize [file join [pwd] ".." ".."]]

file mkdir $build_dir
create_project -force pcb_cnn $build_dir -part $part

add_files -norecurse [glob [file join $repo_dir "rtl" "*.sv"]]
add_files -norecurse [file join $model_dir "model_int8_params.sv"]
set_property file_type SystemVerilog [get_files *.sv]
set_property top top [current_fileset]
set_property verilog_define [list WEIGHT_DIR=\"$model_dir\"] [current_fileset]

if {[file exists [file join $repo_dir "fpga" "vivado" "constraints" "timing.xdc"]]} {
    add_files -fileset constrs_1 -norecurse [file join $repo_dir "fpga" "vivado" "constraints" "timing.xdc"]
}

create_clock -period $clk_period -name clk [get_ports clk]

puts "Project created: $build_dir/pcb_cnn.xpr"
puts "Part: $part"
puts "Model dir: $model_dir"
puts "Clock period: $clk_period ns"
puts "Add board pin constraints from the real schematic before implementation."

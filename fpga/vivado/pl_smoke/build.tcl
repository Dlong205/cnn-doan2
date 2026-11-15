set src_dir [file dirname [file normalize [info script]]]
set repo_dir [file normalize [file join $src_dir ".." ".." ".."]]
set fixture_dir [file normalize [file join $repo_dir "build" "pl_smoke_fixture"]]
set build_dir [file normalize [file join $src_dir "build"]]
set part "xc7z020clg400-2"

foreach name {model_int8_params.sv smoke_expected.svh roi_present.hex roi_missing.hex conv1_w.mem conv1_b.mem conv2_w.mem conv2_b.mem fc_w.mem fc_b.mem} {
    if {![file exists [file join $fixture_dir $name]]} {
        error "Missing fixture $name; run .venv/bin/python scripts/generate_pl_smoke_fixture.py first"
    }
}

create_project -force pl_smoke $build_dir -part $part
add_files -norecurse [glob [file join $repo_dir "rtl" "*.sv"]]
add_files -norecurse [file join $fixture_dir "model_int8_params.sv"]
add_files -norecurse [file join $src_dir "pl_smoke_top.sv"]
add_files -fileset constrs_1 -norecurse [file join $src_dir "pl_smoke.xdc"]
set_property file_type SystemVerilog [get_files *.sv]
set_property include_dirs [list $fixture_dir] [current_fileset]
set_property verilog_define [list WEIGHT_DIR=\"$fixture_dir\" SMOKE_DIR=\"$fixture_dir\"] [current_fileset]
set_property top pl_smoke_top [current_fileset]

launch_runs synth_1 -jobs 4
wait_on_run synth_1
if {![string match "*Complete*" [get_property STATUS [get_runs synth_1]]]} {
    error "Synthesis failed: [get_property STATUS [get_runs synth_1]]"
}
launch_runs impl_1 -to_step write_bitstream -jobs 4
wait_on_run impl_1
if {![string match "*Complete*" [get_property STATUS [get_runs impl_1]]]} {
    error "Implementation failed: [get_property STATUS [get_runs impl_1]]"
}
set bit [file join $build_dir "pl_smoke.runs" "impl_1" "pl_smoke_top.bit"]
puts "BITSTREAM_OK: $bit"

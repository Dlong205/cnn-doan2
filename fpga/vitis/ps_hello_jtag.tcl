set src_dir [file dirname [file normalize [info script]]]
set repo_dir [file normalize [file join $src_dir ".." ".."]]
set demo_dir [file join $repo_dir "docs" "board" "A盘（资料盘）" "2-野火开源图书合集（源代码）" "ebf_zynq7020" "ebf_zynq7020_ps_tutorial_code" "ebf_zynq7020_ps_tutorial_code_20250425" "1_zynq_ps_start" "hello_world" "hello_world.sdk"]
set init_file [file join $demo_dir "zynq7_wrapper_hw_platform_0" "ps7_init.tcl"]
set elf_file [file join $demo_dir "hello_world" "Debug" "hello_world.elf"]
foreach path [list $init_file $elf_file] {
    if {![file exists $path]} {error "Missing vendor PS demo file: $path"}
}

connect
targets -set -filter {name =~ "ARM Cortex-A9 MPCore #0"}
stop
source $init_file
ps7_init
ps7_post_config
dow $elf_file
con
puts "PS_HELLO_STARTED: $elf_file"
disconnect

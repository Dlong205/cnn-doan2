set repo_dir [file normalize [file join [file dirname [info script]] .. .. ..]]
set elf [file join $repo_dir sw ps_app cam_dump.elf]
# ps7_init cua BD nay (co FCLK_CLK0 cho AXI), khong dung ps7_init cua tutorial.
set build_dir [file join $repo_dir build camera_ps_dump]
set hw [file join $build_dir camera_ps_dump.srcs sources_1 bd zynq7 ip zynq7_processing_system7_0_0]
connect
targets -set -filter {name =~ "*A9*#0"}
catch {stop}
after 300
source [file join $hw ps7_init.tcl]
ps7_init
ps7_post_config
dow $elf
con
after 15000
disconnect
exit

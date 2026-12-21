# Nangate45 uses ns.
set t [expr {$::env(RTL_EVAL_PERIOD_PS) / 1000.0}]
create_clock -name core -period $t [get_ports clk]
set inputs {}
foreach p [all_inputs] {
  if {[get_full_name $p] ne "clk"} {lappend inputs $p}
}
set_input_delay [expr {0.12*$t}] -clock core $inputs
set_output_delay [expr {0.12*$t}] -clock core [all_outputs]
set_input_transition 0.03 $inputs
set_load 5.0 [all_outputs]
set_clock_uncertainty -setup 0.03 [get_clocks core]

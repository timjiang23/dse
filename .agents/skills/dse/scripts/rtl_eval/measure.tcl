# Post-map, single clock, no extracted parasitics. Inputs come from ORFS settings.
foreach lib $::env(EVAL_LIBS) { read_liberty $lib }
read_verilog $::env(EVAL_NET)
link_design $::env(EVAL_TOP)
read_sdc $::env(EVAL_SDC)
check_setup -verbose
report_units
if {[llength [all_clocks]] != 1} { error "Expected one clock" }
puts "EVAL_PERIOD [get_property [lindex [all_clocks] 0] period]"
report_clock_properties
report_worst_slack -max -digits 8
report_worst_slack -min -digits 8
report_tns -max -digits 8
report_tns -min -digits 8
report_checks -path_delay max -digits 6 -fields {slew cap fanout}
report_checks -path_delay min -digits 6 -fields {slew cap fanout}
read_vcd -scope $::env(EVAL_SCOPE) activity.vcd
report_activity_annotation
report_power -digits 9
exit

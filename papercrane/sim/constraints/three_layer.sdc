# WeaveSummer Three-Layer SDC (100 MHz)
create_clock -name clk -period 10.0 [get_ports clk]
set_clock_uncertainty 0.5 [all_clocks]
set_false_path -from [get_ports rst_n]
set_input_delay  -clock clk -min 2.0 [all_inputs]
set_input_delay  -clock clk -max 4.0 [all_inputs]
set_output_delay -clock clk -min 2.0 [all_outputs]
set_output_delay -clock clk -max 4.0 [all_outputs]

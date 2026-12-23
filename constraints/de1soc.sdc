# 50 MHz board clock. The I2C pins and UART are far slower than the clock and
# synchronized in the design, so they need no I/O timing constraints.
create_clock -name CLOCK_50 -period 20.000 [get_ports CLOCK_50]
derive_clock_uncertainty
set_false_path -from [get_ports {KEY[0] GPIO_0[*]}]
set_false_path -to [get_ports {LEDR[*] GPIO_0[*]}]

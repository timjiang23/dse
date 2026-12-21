export PLATFORM = nangate45
export VERILOG_FILES = $(RTL_DIR)/$(DESIGN_NAME).sv
export SDC_FILE := $(dir $(abspath $(DESIGN_CONFIG)))../timing.sdc
export SYNTH_REPEATABLE_BUILD = 1
export DESIGN_NAME = arbiter

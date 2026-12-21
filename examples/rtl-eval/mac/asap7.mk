export PLATFORM = asap7
export VERILOG_FILES = $(RTL_DIR)/$(DESIGN_NAME).sv
export SDC_FILE := $(dir $(abspath $(DESIGN_CONFIG)))asap7.sdc
export SYNTH_REPEATABLE_BUILD = 1
export DESIGN_NAME = mac
export ASAP7_USE_VT = RVT
export CORNER = TC

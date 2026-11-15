PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip
VIVADO ?= vivado

.PHONY: venv install env capture preprocess splits baseline train evaluate quantize vectors dashboard rtl-sim uart-sim pl-smoke-fixture pl-smoke-sim pl-smoke-build pl-smoke-program cnn-axi-sim cnn-axi-build cnn-axi-program cnn-hdmi-build cnn-hdmi-program camera-passive-build camera-passive-program camera-sccb-build camera-sccb-program camera-live-build camera-live-program camera-init-build camera-init-program camera-snapshot-build camera-snapshot-program camera-hdmi-test-build camera-hdmi-test-program camera-hdmi-build camera-hdmi-program camera-preview-build camera-preview-program test clean

venv:
	python3 -m venv .venv

install: venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt

env:
	$(PYTHON) scripts/check_env.py

capture:
	$(PYTHON) scripts/capture.py

preprocess:
	$(PYTHON) scripts/preprocess.py

splits:
	$(PYTHON) scripts/create_splits.py

baseline:
	$(PYTHON) scripts/baseline_template.py

train:
	$(PYTHON) scripts/train_cnn.py

evaluate:
	$(PYTHON) scripts/evaluate.py --split test

quantize:
	$(PYTHON) scripts/quantize_export.py

vectors:
	$(PYTHON) scripts/export_test_vectors.py

dashboard:
	$(PYTHON) scripts/dashboard.py

rtl-sim:
	$(PYTHON) scripts/run_rtl_sim.py

uart-sim:
	$(PYTHON) scripts/run_uart_sim.py

pl-smoke-fixture:
	$(PYTHON) scripts/generate_pl_smoke_fixture.py

pl-smoke-sim: pl-smoke-fixture
	$(PYTHON) scripts/run_pl_smoke_sim.py

pl-smoke-build: pl-smoke-fixture
	$(VIVADO) -mode batch -source fpga/vivado/pl_smoke/build.tcl -nolog -nojournal

pl-smoke-program:
	$(VIVADO) -mode batch -source fpga/vivado/pl_smoke/program.tcl -nolog -nojournal

cnn-axi-sim: pl-smoke-fixture
	$(PYTHON) scripts/run_cnn_ctrl_sim.py

cnn-axi-build: pl-smoke-fixture
	$(VIVADO) -mode batch -source fpga/vivado/cnn_axi/build.tcl -nolog -nojournal

cnn-axi-program:
	$(VIVADO) -mode batch -source fpga/vivado/cnn_axi/program.tcl -nolog -nojournal

cnn-hdmi-build:
	$(VIVADO) -mode batch -source fpga/vivado/cnn_hdmi/build.tcl -nolog -nojournal

cnn-hdmi-program:
	$(VIVADO) -mode batch -source fpga/vivado/cnn_hdmi/program.tcl -nolog -nojournal

camera-passive-build:
	$(VIVADO) -mode batch -source fpga/vivado/camera_passive/build.tcl -nolog -nojournal

camera-passive-program:
	$(VIVADO) -mode batch -source fpga/vivado/camera_passive/program.tcl -nolog -nojournal

camera-sccb-build:
	$(VIVADO) -mode batch -source fpga/vivado/camera_sccb_id/build.tcl -nolog -nojournal

camera-sccb-program:
	$(VIVADO) -mode batch -source fpga/vivado/camera_sccb_id/program.tcl -nolog -nojournal

camera-live-build:
	$(VIVADO) -mode batch -source fpga/vivado/camera_live_probe/build.tcl -nolog -nojournal

camera-live-program:
	$(VIVADO) -mode batch -source fpga/vivado/camera_live_probe/program.tcl -nolog -nojournal

camera-init-build:
	$(VIVADO) -mode batch -source fpga/vivado/camera_init_probe/build.tcl -nolog -nojournal

camera-init-program:
	$(VIVADO) -mode batch -source fpga/vivado/camera_init_probe/program.tcl -nolog -nojournal

camera-snapshot-build:
	$(VIVADO) -mode batch -source fpga/vivado/camera_snapshot/build.tcl -nolog -nojournal

camera-snapshot-program:
	$(VIVADO) -mode batch -source fpga/vivado/camera_snapshot/program.tcl -nolog -nojournal

camera-hdmi-test-build:
	$(VIVADO) -mode batch -source fpga/vivado/camera_hdmi/build_test.tcl -nolog -nojournal

camera-hdmi-test-program:
	$(VIVADO) -mode batch -source fpga/vivado/camera_hdmi/program_test.tcl -nolog -nojournal

camera-hdmi-build:
	$(VIVADO) -mode batch -source fpga/vivado/camera_hdmi/build_camera.tcl -nolog -nojournal

camera-hdmi-program:
	$(VIVADO) -mode batch -source fpga/vivado/camera_hdmi/program_camera.tcl -nolog -nojournal

camera-preview-build:
	$(VIVADO) -mode batch -source fpga/vivado/camera_hdmi/build_preview.tcl -nolog -nojournal

camera-preview-program:
	$(VIVADO) -mode batch -source fpga/vivado/camera_hdmi/program_preview.tcl -nolog -nojournal

test:
	$(PYTHON) -m pytest -q

clean:
	rm -rf .pytest_cache scripts/__pycache__ tests/__pycache__

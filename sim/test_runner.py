"""pytest entry points: build each testbench with Icarus and run its cocotb tests."""

from pathlib import Path

import pytest
from cocotb_tools.runner import get_runner

ROOT = Path(__file__).resolve().parent.parent
SIM = ROOT / "sim"
RTL = ROOT / "rtl"
BUILD = ROOT / "build"


def test_i2c_master():
    build_dir = BUILD / "sim_i2c"
    runner = get_runner("icarus")
    runner.build(
        sources=[RTL / "i2c" / "i2c_byte_engine.sv", RTL / "i2c" / "i2c_reg_master.sv", SIM / "tb_i2c.sv"],
        hdl_toplevel="tb_i2c",
        build_dir=build_dir,
        waves=True,
        always=True,
    )
    runner.test(
        hdl_toplevel="tb_i2c",
        test_module="test_i2c_master",
        test_dir=SIM,
        build_dir=build_dir,
        waves=True,
    )


def test_system():
    build_dir = BUILD / "sim_system"
    runner = get_runner("icarus")
    runner.build(
        sources=[
            RTL / "i2c" / "i2c_byte_engine.sv",
            RTL / "i2c" / "i2c_reg_master.sv",
            RTL / "uart" / "uart_tx.sv",
            RTL / "core" / "reg_sequencer.sv",
            RTL / "programs" / "bme280_program.sv",
            RTL / "core" / "sensor_system.sv",
            SIM / "tb_system.sv",
        ],
        hdl_toplevel="tb_system",
        build_dir=build_dir,
        waves=True,
        always=True,
    )
    runner.test(
        hdl_toplevel="tb_system",
        test_module="test_system",
        test_dir=SIM,
        build_dir=build_dir,
        waves=True,
    )


def test_de1soc_top():
    build_dir = BUILD / "sim_de1soc"
    runner = get_runner("icarus")
    runner.build(
        sources=[
            RTL / "i2c" / "i2c_byte_engine.sv",
            RTL / "i2c" / "i2c_reg_master.sv",
            RTL / "uart" / "uart_tx.sv",
            RTL / "core" / "reg_sequencer.sv",
            RTL / "programs" / "bme280_program.sv",
            RTL / "core" / "sensor_system.sv",
            RTL / "boards" / "de1soc" / "top_de1soc.sv",
            SIM / "tb_de1soc.sv",
        ],
        hdl_toplevel="tb_de1soc",
        build_dir=build_dir,
        waves=True,
        always=True,
    )
    runner.test(
        hdl_toplevel="tb_de1soc",
        test_module="test_de1soc",
        test_dir=SIM,
        build_dir=build_dir,
        waves=True,
    )


def test_de1soc_synthesizes_for_cyclone_v():
    """Stand-in for Quartus: Yosys maps the DE1-SoC top to Cyclone V cells,
    with the I2C pins as tristate buffers."""
    import subprocess
    import sys
    yosys = Path(sys.executable).parent / ("yowasp-yosys.exe" if sys.platform == "win32" else "yowasp-yosys")
    if not yosys.exists():
        pytest.skip("yowasp-yosys not installed")
    files = " ".join(str(p.relative_to(ROOT).as_posix()) for p in [
        RTL / "i2c" / "i2c_byte_engine.sv", RTL / "i2c" / "i2c_reg_master.sv", RTL / "uart" / "uart_tx.sv",
        RTL / "core" / "reg_sequencer.sv", RTL / "programs" / "bme280_program.sv",
        RTL / "core" / "sensor_system.sv", RTL / "boards" / "de1soc" / "top_de1soc.sv"])
    # YoWASP tools only see the working folder (on Linux), so the report goes under build/.
    (BUILD / "de1soc").mkdir(parents=True, exist_ok=True)
    stat_rel = "build/de1soc/yosys_stat.txt"
    stat = ROOT / stat_rel
    stat.unlink(missing_ok=True)
    r = subprocess.run([str(yosys), "-q", "-p", f"read_verilog -sv {files}; "
                        f"synth_intel_alm -family cyclonev -top top_de1soc; tee -q -o {stat_rel} stat"],
                       cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    text = stat.read_text(encoding="utf-8")
    assert "MISTRAL_FF" in text and "$_TBUF_" in text


GENERATED = ROOT / "generated"
SPECS = sorted((ROOT / "drivers").glob("*.json"))


@pytest.mark.parametrize("spec", SPECS, ids=[s.stem for s in SPECS])
def test_generated_driver(spec):
    """Simulate the checked-in generated driver for each driver spec."""
    import json
    chip = spec.stem
    spec_data = json.loads(spec.read_text(encoding="utf-8"))
    bus = spec_data["bus"]
    parameters = {}
    if bus == "i2c" and spec_data.get("i2c_address"):
        parameters["DEV_ADDR"] = int(spec_data["i2c_address"], 16)
    build_dir = BUILD / f"sim_gen_{chip}"
    common = [RTL / "uart" / "uart_tx.sv", RTL / "core" / "reg_sequencer.sv", GENERATED / chip / f"{chip}_program.sv"]
    if bus == "i2c":
        sources = [RTL / "i2c" / "i2c_byte_engine.sv", RTL / "i2c" / "i2c_reg_master.sv", *common,
                   RTL / "core" / "sensor_system.sv", SIM / "tb_system.sv"]
        top = "tb_system"
        defines = {"SENSOR_PROGRAM": f"{chip}_program"}
    else:
        sources = [RTL / "spi" / "spi_reg_master.sv", *common, RTL / "core" / "spi_sensor_system.sv",
                   GENERATED / chip / f"{chip}_system.sv", SIM / "tb_spi_system.sv"]
        top = "tb_spi_system"
        defines = {"SENSOR_PROGRAM": f"{chip}_program", "SENSOR_SYSTEM": f"{chip}_system"}
    runner = get_runner("icarus")
    runner.build(
        sources=sources,
        hdl_toplevel=top,
        defines=defines,
        parameters=parameters,
        build_dir=build_dir,
        waves=True,
        always=True,
    )
    runner.test(
        hdl_toplevel=top,
        test_module="test_generated",
        test_dir=SIM,
        build_dir=build_dir,
        extra_env={"GEN_SPEC": str(spec)},
        waves=True,
    )


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
def test_spi_master(mode):
    cpol, cpha = mode >> 1, mode & 1
    build_dir = BUILD / f"sim_spi_mode{mode}"
    runner = get_runner("icarus")
    runner.build(
        sources=[RTL / "spi" / "spi_reg_master.sv", SIM / "tb_spi.sv"],
        hdl_toplevel="tb_spi",
        build_dir=build_dir,
        parameters={"CPOL": cpol, "CPHA": cpha},
        waves=True,
        always=True,
    )
    runner.test(
        hdl_toplevel="tb_spi",
        test_module="test_spi_master",
        test_dir=SIM,
        build_dir=build_dir,
        extra_env={"SPI_CPOL": str(cpol), "SPI_CPHA": str(cpha)},
        waves=True,
    )

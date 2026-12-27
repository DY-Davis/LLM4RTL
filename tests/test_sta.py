import pytest
from rtl_opt.sta import constraints, parse_setup


def test_setup_slack():
    result = parse_setup("  9.314375   slack (MET)\n", 10)
    assert result == {"slack_ns": 9.314375, "required_period_ps": 685.625, "met": True}
    result = parse_setup("  -0.050 slack (VIOLATED)", 1)
    assert not result["met"] and result["required_period_ps"] == 1050


@pytest.mark.parametrize("log", ["No paths found", "Error: link failed\n  1.5 slack (MET)",
                                 "Warning: missing clock\n  2 slack (MET)", ""])
def test_no_valid_slack(log):
    with pytest.raises(ValueError):
        parse_setup(log, 10)


def test_clock_and_reset():
    ports = {n: {"direction": "input", "bits": [i]} for i, n in enumerate(["clk", "rst"])}
    assert "[get_ports clk]" in constraints(ports, "clk", "rst", 10)
    assert "set_false_path -from [get_ports rst]" in constraints(ports, "clk", "rst", 10)
    assert "get_ports" not in constraints({}, None, None, 10)
    for clk, rst, period in [("bad", None, 10), ("clk", "clk", 10), (None, None, float("nan"))]:
        with pytest.raises(ValueError):
            constraints(ports, clk, rst, period)

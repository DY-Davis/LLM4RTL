import json
import re
from dataclasses import asdict
from .models import PipelineError

SYSTEM = """Optimize the editable Verilog source below. Return exactly one complete Verilog
source file, optionally fenced. Preserve ALL modules in that file, ports, parameter
semantics, reset behavior, cycle latency and legal-input behavior. No added pipeline,
test-only constructs, synthesis/simulation conditionals or assumptions. Only edit this
source; dependencies and evaluation are fixed. Aim for smaller mapped area with no
increase in logic depth. Choose a concrete local strategy based on the measured feedback.
Functional evidence is finite simulation, so do not exploit test limitations.
"""


def build_prompt(cfg, profile, source, baseline, best, feedback):
    return SYSTEM + "\nTOP: " + cfg.top + "\nPROFILE:\n" + json.dumps(asdict(profile)) + (
        "\nBASELINE:\n" + json.dumps(baseline) + "\nBEST:\n" + json.dumps(best) +
        "\nRECENT FEEDBACK:\n" + feedback[-2400:] + "\nEDITABLE SOURCE:\n" + source)


def extract_rtl(text, top):
    fence = chr(96) * 3
    blocks = re.findall(fence + r"(?:verilog|systemverilog|v)?\s*\n(.*?)" + fence,
                        text, flags=re.S | re.I)
    source = blocks[0] if len(blocks) == 1 else text if not blocks else ""
    if not source or not re.search(r"\bmodule\s+" + re.escape(top) + r"\b", source):
        raise PipelineError("MODEL_OUTPUT_ERROR", "Expected exactly one complete RTL source")
    if re.search(r"\$(?:system|fopen|readmem|finish|stop)|translate_off|" +
                 chr(96) + r"ifdef\s+SYNTHESIS", source, re.I):
        raise PipelineError("MODEL_OUTPUT_ERROR", "Disallowed simulation-only constructs")
    return source.strip() + "\n"

"""Exact ordered-pin signatures for fully mapped, output-reachable netlists."""
from .storage import digest


def mapped_signature(module):
    """Traverse backwards in port/pin order. Intern drivers before following feedback."""
    drivers = {}
    cells = module.get("cells", {})
    ports = module.get("ports", {})
    outputs = []
    for name, port in sorted(ports.items()):
        if port["direction"] == "output":
            outputs.append((name, port["bits"]))
        elif port["direction"] == "input":
            for pos, bit in enumerate(port["bits"]):
                if bit in drivers:
                    return None
                drivers[bit] = ("port", name, pos)
        else:
            return None
    for name, cell in cells.items():
        for pin, bits in cell["connections"].items():
            direction = cell.get("port_directions", {}).get(pin)
            if direction == "output":
                for pos, bit in enumerate(bits):
                    if bit in drivers:
                        return None
                    drivers[bit] = ("cell", name, pin, pos)
            elif direction != "input":
                return None

    ids, queue, records = {}, [], []

    def ref(bit):
        if isinstance(bit, str):
            return ("const", bit)
        driver = drivers[bit]
        if driver[0] == "port":
            return driver
        _, name, pin, pos = driver
        if name not in ids:
            ids[name] = len(queue)
            queue.append(name)
        return ("cell", ids[name], pin, pos)

    try:
        roots = [(name, [ref(bit) for bit in bits]) for name, bits in outputs]
        # The queue grows as newly encountered upstream cells are interned.
        for name in queue:
            cell = cells[name]
            connections = [(pin, cell["port_directions"][pin], [ref(bit) for bit in bits])
                           for pin, bits in sorted(cell["connections"].items())]
            records.append((cell["type"], cell.get("parameters", {}), connections))
    except KeyError:
        return None
    if len(queue) != len(cells) or not roots:
        return None
    interface = [(k, v["direction"], len(v["bits"]), v.get("signed", 0))
                 for k, v in sorted(ports.items())]
    return digest(["mapped-pins-v1", interface, roots, records])

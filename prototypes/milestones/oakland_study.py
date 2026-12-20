"""Drive the Oakland I-580 connectors and check replay on the live lane graph."""

import oakland_network
from shore_probes import Probe, ShoreRun, ShoreStudy, report_cli

__all__ = ["Probe", "Run", "Study", "main"]


class Run(ShoreRun):
    network = oakland_network


class Study(ShoreStudy):
    network = oakland_network
    run_type = Run


def main():
    report_cli(Study, __doc__)


if __name__ == "__main__":
    main()

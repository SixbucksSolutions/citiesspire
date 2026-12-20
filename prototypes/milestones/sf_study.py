"""Drive the San Francisco entry and exit and check replay on the live lane graph."""

import sf_network
from shore_probes import Probe, ShoreRun, ShoreStudy, report_cli

__all__ = ["Probe", "Run", "Study", "main"]


class Run(ShoreRun):
    network = sf_network


class Study(ShoreStudy):
    network = sf_network
    run_type = Run


def main():
    report_cli(Study, __doc__)


if __name__ == "__main__":
    main()

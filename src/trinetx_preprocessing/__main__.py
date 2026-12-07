"""Command-line entry point for trinetx_preprocessing."""

from __future__ import annotations

import sys
from typing import Sequence

from .cli import main as cli_main


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI entry point."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] in {
        "audit-mortality-source",
        "audit-mortality-encoding",
        "build-mortality-v2",
        "validate-mortality-v2",
        "build-mortality-v3",
        "validate-mortality-v3",
    }:
        from .encounters.mortality.cli import main as mortality_main

        return mortality_main(arguments[0], arguments[1:])
    if arguments and arguments[0] == "build-returns":
        from .encounters.return_cli import build_main

        return build_main(arguments[1:])
    if arguments and arguments[0] == "validate-returns":
        from .encounters.return_cli import validate_main

        return validate_main(arguments[1:])
    if arguments and arguments[0] == "validate-encounters":
        from .encounters.cli import validate_main

        return validate_main(arguments[1:])
    if arguments and arguments[0] == "import-compatibility":
        from .encounters.cli import import_main

        return import_main(arguments[1:])
    if arguments and arguments[0] == "build-encounters":
        from .encounters.cli import main as encounters_main

        return encounters_main(arguments[1:])
    if arguments and arguments[0] == "verify-update":
        raise SystemExit(
            "Study verification moved: python -m trinetx_analysis.glp1_verification.cli"
        )
    return cli_main(arguments)


if __name__ == "__main__":
    raise SystemExit(main())

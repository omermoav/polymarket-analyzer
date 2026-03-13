"""CLI entry point for the Polymarket analyzer pipeline."""

import argparse
import sys


def main():
    parser = argparse.ArgumentParser(
        description="Analyze a Polymarket prediction market"
    )
    parser.add_argument("url", help="Polymarket event URL")
    parser.add_argument(
        "--debug", action="store_true", help="Enable debug output"
    )
    args = parser.parse_args()

    # Pipeline execution will be wired in Milestone 7
    print(f"Analyzing: {args.url}")
    print("Pipeline not yet wired. See Milestone 7.")
    sys.exit(0)


if __name__ == "__main__":
    main()

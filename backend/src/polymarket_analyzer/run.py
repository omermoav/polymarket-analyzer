"""CLI entry point for the Polymarket analyzer pipeline."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time


def main():
    parser = argparse.ArgumentParser(
        description="Analyze a Polymarket prediction market"
    )
    parser.add_argument("url", help="Polymarket event URL")
    parser.add_argument(
        "--debug", action="store_true", help="Enable debug output"
    )
    parser.add_argument(
        "--json", action="store_true", help="Output raw JSON instead of report"
    )
    args = parser.parse_args()

    # Configure logging
    level = logging.DEBUG if args.debug else logging.WARNING
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )

    # Validate URL
    if "polymarket.com/event/" not in args.url:
        print("Error: URL must be a Polymarket event URL", file=sys.stderr)
        print("Example: https://polymarket.com/event/your-event-slug", file=sys.stderr)
        sys.exit(1)

    # Run the pipeline
    try:
        result = asyncio.run(_run_pipeline(args.url, debug=args.debug))
    except KeyboardInterrupt:
        print("\nAborted.", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        if args.debug:
            import traceback
            traceback.print_exc()
        sys.exit(1)

    # Output
    if args.json:
        # JSON output: serialize the full state (skip non-serializable fields)
        output = {
            k: v
            for k, v in result.items()
            if k not in {"polymarket_page_content", "resolution_source_content"}
        }
        print(json.dumps(output, indent=2, default=str))
    else:
        # Markdown report
        report = result.get("report", "No report generated.")
        print(report)

        # Summary footer
        errors = result.get("errors", [])
        usage = result.get("tavily_usage", [])
        llm_usage = result.get("llm_usage", [])
        total_credits = sum(u.get("credits", 0) for u in usage)
        total_tokens = sum(u.get("input_tokens", 0) + u.get("output_tokens", 0) for u in llm_usage)
        print(f"\n---\n")
        print(f"Tavily API calls: {len(usage)} | Credits used: {total_credits}")
        print(f"LLM calls: {len(llm_usage)} | Total tokens: {total_tokens}")
        if errors:
            print(f"Warnings/Errors: {len(errors)}")
            for err in errors:
                print(f"  - {err}")

    sys.exit(0)


async def _run_pipeline(url: str, *, debug: bool = False) -> dict:
    """Run the full analysis pipeline and return the final state."""
    from polymarket_analyzer.graph import build_graph

    graph = build_graph()

    if debug:
        print(f"Analyzing: {url}", file=sys.stderr)
        print("Building pipeline...", file=sys.stderr)

    start_time = time.time()

    result = await graph.ainvoke({"polymarket_url": url, "analysis_id": ""})

    elapsed = time.time() - start_time
    if debug:
        print(f"Pipeline completed in {elapsed:.1f}s", file=sys.stderr)

    return result


if __name__ == "__main__":
    main()

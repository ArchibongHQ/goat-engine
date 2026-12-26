#!/usr/bin/env python3
"""Build the homepage scored section through the signed bundle loader.

Call order is the contract: load_bundle runs first and only its
result is rendered. A bundle that fails loading refuses the whole
build and nothing is written, so an unsigned, tampered, stale, or
synthetic bundle can never reach the homepage by rendering around
the loader. The rendered section replaces the text between the
scored-proof markers in the template, exactly once each.

The signing key comes from an environment variable named on the
command line. Its value is never printed, logged, or rendered.
Real key provisioning is held by the owner; this tool only reads
the named variable at build time.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scored_bundle_consumer import (Refused, load_bundle,
                                    parse_bundle_text, render_section)

START = "<!-- scored-proof:start -->"
END = "<!-- scored-proof:end -->"


def build_homepage(template, data, key, now=None, allow_synthetic=False):
    """Return template with the scored section rendered from data.

    load_bundle validates signature, synthetic gate, and freshness
    before render_section is reached. Raises Refused on any fault,
    including missing or duplicate markers.
    """
    bundle = load_bundle(data, key=key, now=now,
                         allow_synthetic=allow_synthetic)
    section = render_section(bundle)
    if template.count(START) != 1 or template.count(END) != 1:
        raise Refused("scored-proof markers must appear exactly once each")
    head, rest = template.split(START, 1)
    _old, tail = rest.split(END, 1)
    return head + START + "\n" + section + END + tail


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", required=True)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--key-env", required=True,
                        help="name of the environment variable holding "
                             "the signing key")
    parser.add_argument("--out", required=True)
    parser.add_argument("--allow-synthetic", action="store_true")
    args = parser.parse_args(argv)
    key = os.environ.get(args.key_env, "").encode("utf-8")
    try:
        template = Path(args.template).read_text(encoding="utf-8")
        data = parse_bundle_text(
            Path(args.bundle).read_text(encoding="utf-8"))
        html = build_homepage(template, data, key=key,
                              allow_synthetic=args.allow_synthetic)
    except (OSError, ValueError, Refused) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    Path(args.out).write_text(html, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Generate a copyright notice from a JSON metadata file.

Usage:
    python copyright.py METADATA_JSON [--output OUTPUT_FILE]
"""

import argparse
import json
import os
import sys

EXIT_ERROR = 2
EM_DASH = "\u2014"
COPYRIGHT = "\u00a9"
LINE_BREAKS = ("\r", "\n")


class MetadataError(Exception):
    """Raised when the metadata is missing, unreadable or invalid."""


class NoticeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(EXIT_ERROR, "Error: " + message + "\n")


def _is_whole_number(value):
    # bool is a subclass of int, but True/False are not year numbers.
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return value.is_integer()
    return False


def _require_text(container, key, where):
    if key not in container:
        raise MetadataError("%s is missing required field '%s'" % (where, key))
    value = container[key]
    if not isinstance(value, str):
        raise MetadataError("%s field '%s' must be a string" % (where, key))
    if not value.strip():
        raise MetadataError("%s field '%s' must not be empty" % (where, key))
    if any(break_char in value for break_char in LINE_BREAKS):
        raise MetadataError(
            "%s field '%s' must not contain carriage return or line feed characters"
            % (where, key)
        )
    return value


def parse_metadata(data):
    if not isinstance(data, dict):
        raise MetadataError("metadata must be a JSON object")

    title = _require_text(data, "title", "metadata")
    author = _require_text(data, "author", "metadata")

    if "year" not in data:
        raise MetadataError("metadata is missing required field 'year'")
    year = data["year"]
    if not _is_whole_number(year):
        raise MetadataError("metadata field 'year' must be a whole number")
    if not 1 <= int(year) <= 9999:
        raise MetadataError("metadata field 'year' must be between 1 and 9999")
    year = int(year)

    contributors = data.get("contributors", [])
    if not isinstance(contributors, list):
        raise MetadataError("metadata field 'contributors' must be a list")

    parsed = []
    for index, entry in enumerate(contributors):
        where = "contributor #%d" % (index + 1)
        if not isinstance(entry, dict):
            raise MetadataError("%s must be a JSON object" % where)
        parsed.append(
            (
                _require_text(entry, "name", where),
                _require_text(entry, "role", where),
            )
        )

    return title, author, year, parsed


def load_metadata(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = handle.read()
    except FileNotFoundError:
        raise MetadataError("metadata file not found: %s" % path)
    except IsADirectoryError:
        raise MetadataError("metadata path is a directory: %s" % path)
    except UnicodeDecodeError:
        raise MetadataError("metadata file is not valid UTF-8: %s" % path)
    except OSError as exc:
        raise MetadataError("could not read metadata file %s: %s" % (path, exc))

    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise MetadataError("metadata file is not valid JSON: %s" % exc)

    return parse_metadata(data)


def render_notice(title, author, year, contributors):
    lines = [
        "Copyright %s %d %s. All rights reserved." % (COPYRIGHT, year, author),
        "Title: %s" % title,
    ]
    if contributors:
        lines.append("Contributors:")
        for name, role in contributors:
            lines.append("- %s %s %s" % (name, EM_DASH, role))
    return "\n".join(lines) + "\n"


def write_output(path, text):
    try:
        directory = os.path.dirname(os.path.abspath(path))
        if directory and not os.path.isdir(directory):
            raise MetadataError("output directory does not exist: %s" % directory)
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    except MetadataError:
        raise
    except OSError as exc:
        raise MetadataError("could not write output file %s: %s" % (path, exc))


def main(argv=None):
    parser = NoticeParser(
        description="Generate a copyright notice from a JSON metadata file."
    )
    parser.add_argument("metadata", metavar="METADATA_JSON", help="path to metadata JSON")
    parser.add_argument(
        "--output",
        metavar="OUTPUT_FILE",
        default=None,
        help="write the notice to this file instead of stdout",
    )
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError, OSError):
            pass

    try:
        title, author, year, contributors = load_metadata(args.metadata)
        text = render_notice(title, author, year, contributors)
        if args.output is None:
            sys.stdout.write(text)
            sys.stdout.flush()
        else:
            write_output(args.output, text)
    except MetadataError as exc:
        sys.stderr.write("Error: %s\n" % exc)
        return EXIT_ERROR
    return 0


if __name__ == "__main__":
    sys.exit(main())

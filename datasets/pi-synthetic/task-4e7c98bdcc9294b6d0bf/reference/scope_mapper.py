#!/usr/bin/env python3
"""Map a whitespace-separated list of OAuth scopes to a JSON array of strings.

Usage:
    python scope_mapper.py [--provider github|google] INPUT_FILE

The input file must be UTF-8 text containing OAuth scopes separated by
whitespace. The output on stdout is a single JSON array of strings.

With no --provider, "github" is used. Only "github" and "google" are accepted;
any other provider (including "gitlab") is rejected on the command line with a
short message on stderr and exit status 2, never a traceback. When map_scopes()
is called directly from Python, an unsupported provider raises ValueError with
the message "unsupported provider: <name>".

An input file that is empty or contains only whitespace yields "[]" and exit
status 0.
"""

from __future__ import annotations

import argparse
import json
import sys

# Exit status used for all user errors (bad provider, missing/unreadable file,
# malformed input) so callers never see a Python traceback.
EXIT_USER_ERROR = 2

SUPPORTED_PROVIDERS = ("github", "google")
DEFAULT_PROVIDER = "github"

# Scopes that are translated to a provider's canonical scope name. Scopes with
# no entry are passed through unchanged.
GITHUB_SCOPE_MAP = {
    "public_repo": "repository:read",
    "repo": "repository:read-write",
    "user:email": "email:read",
    "read:org": "organization:read",
    "gist": "gist:read-write",
}

GOOGLE_SCOPE_MAP = {
    "https://www.googleapis.com/auth/drive.readonly": "drive:read",
    "https://www.googleapis.com/auth/drive": "drive:read-write",
    "https://www.googleapis.com/auth/userinfo.email": "email:read",
    "openid": "identity:read",
}

SCOPE_MAPS = {"github": GITHUB_SCOPE_MAP, "google": GOOGLE_SCOPE_MAP}


class ScopeMapperError(Exception):
    """A problem reading the input file, which we report without a traceback.

    Distinct from ValueError, which signals an unsupported provider.
    """


def map_scopes(scopes, provider=DEFAULT_PROVIDER):
    """Return the list of OAuth scopes found in ``scopes``.

    ``scopes`` is a whitespace-separated string. Each scope is translated using
    the provider's scope map (unmapped scopes pass through unchanged), and the
    translated results are then de-duplicated keeping the first occurrence in
    its original order. Two different input scopes that map to the same result
    therefore appear only once.

    Empty or whitespace-only input yields an empty list.

    Raises:
        ValueError: if ``provider`` is not a supported provider.
        TypeError: if ``scopes`` is not a string.
    """
    if not isinstance(scopes, str):
        raise TypeError(
            "scopes must be a string, got {}".format(type(scopes).__name__)
        )

    provider = normalize_provider(provider)
    scope_map = SCOPE_MAPS[provider]

    seen = set()
    ordered = []
    for scope in scopes.split():
        mapped = scope_map.get(scope, scope)
        if mapped not in seen:
            seen.add(mapped)
            ordered.append(mapped)
    return ordered


def normalize_provider(provider):
    """Return the canonical (trimmed, lowercased) provider name.

    Raises:
        ValueError: with the message "unsupported provider: <name>" if the
            provider is not one of SUPPORTED_PROVIDERS.
    """
    name = provider.strip().lower() if isinstance(provider, str) else provider
    if name not in SUPPORTED_PROVIDERS:
        raise ValueError("unsupported provider: {}".format(name))
    return name


def read_scopes(path):
    """Read UTF-8 text from ``path`` and return its contents."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        raise ScopeMapperError("input file not found: {}".format(path))
    except IsADirectoryError:
        raise ScopeMapperError("input file is a directory: {}".format(path))
    except PermissionError:
        raise ScopeMapperError("input file is not readable: {}".format(path))
    except OSError as exc:
        raise ScopeMapperError(
            "could not read input file {}: {}".format(path, exc.strerror or exc)
        )
    except UnicodeDecodeError:
        raise ScopeMapperError(
            "input file {} is not valid UTF-8 text".format(path)
        )


def build_parser():
    parser = argparse.ArgumentParser(
        prog="scope_mapper.py",
        description="Map OAuth scopes from a file to a JSON array of strings.",
    )
    parser.add_argument(
        "--provider",
        default=DEFAULT_PROVIDER,
        help="OAuth provider the scopes belong to (default: %(default)s)",
    )
    parser.add_argument("input_file", help="file containing whitespace-separated scopes")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        provider = normalize_provider(args.provider)
        text = read_scopes(args.input_file)
        scopes = map_scopes(text, provider=provider)
    except ValueError as exc:
        # Friendly, provider-specific hint; the raw ValueError stays internal.
        print(
            "scope_mapper.py: error: {} (choose one of: {})".format(
                exc, ", ".join(SUPPORTED_PROVIDERS)
            ),
            file=sys.stderr,
        )
        return EXIT_USER_ERROR
    except ScopeMapperError as exc:
        print("scope_mapper.py: error: {}".format(exc), file=sys.stderr)
        return EXIT_USER_ERROR

    json.dump(scopes, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

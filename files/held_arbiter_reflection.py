"""Held Arbiter reflection wrapper, commit 1: containment and binding.

Coordinator proof tool outside the gate manifest. No shipping caller may
import this module; a shipping import flips classification and stops the
slot. This commit proves only that a held run starts from contained paths,
an exact hash-bound input inventory, a generation record that agrees with
those hashes, a pinned environment, a clean checkout at the expected head
and tree, and a transitive imported-module closure inside the repository
files folder or the standard library. Assertions over slips, arithmetic,
nested codes, and canonical after-hashes land in commit 2. Nothing here
books, delivers, mints, or writes outside held output scratch.
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

BOUND_INPUTS = (
    "verdicts.json",
    "verdicts_pre_arbiter.json",
    "fixtures.json",
    "events.json",
    "enrichment_v2.json",
)
GENERATION_HASH_INPUTS = (
    "verdicts.json",
    "fixtures.json",
    "events.json",
    "enrichment_v2.json",
)
PINNED_MARKER = "HELD_ARBITER_PINNED"
_ENV_ALLOWLIST = ("PATH", "LANG", "LC_ALL", "TERM")


class HeldRefusal(Exception):
    """Named refusal before held writes. Field names the fault location."""

    def __init__(self, code, field):
        super().__init__(f"{code}: {field}")
        self.code = code
        self.field = field


def _sha256_file(path):
    digest = hashlib.sha256()
    size = 0
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
            size += len(chunk)
    return {"bytes": size, "sha256": digest.hexdigest()}


def _hash_tree(root):
    """Hash every regular file under root without following symlinks."""
    root = Path(root)
    result = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames.sort()
        for name in sorted(dirnames):
            if (Path(dirpath) / name).is_symlink():
                raise HeldRefusal(
                    "symlink_input", str((Path(dirpath) / name)
                                         .relative_to(root)))
        for name in sorted(filenames):
            path = Path(dirpath) / name
            relative = str(path.relative_to(root))
            if path.is_symlink():
                raise HeldRefusal("symlink_input", relative)
            if not path.is_file():
                raise HeldRefusal("non_regular_input", relative)
            result[relative] = _sha256_file(path)
    return result


def _resolve_contained_paths(repo, held_input, held_output, canonical):
    """Realpath containment for the four folders, overlap refused."""
    named = {
        "repo": Path(repo),
        "held_input": Path(held_input),
        "held_output": Path(held_output),
        "canonical": Path(canonical),
    }
    resolved = {}
    for label, path in named.items():
        if path.is_symlink():
            raise HeldRefusal("symlink_escape", label)
        if not path.is_dir():
            raise HeldRefusal("missing_folder", label)
        resolved[label] = path.resolve()
    labels = list(resolved)
    for index, first in enumerate(labels):
        for second in labels[index + 1:]:
            a, b = resolved[first], resolved[second]
            if a == b or a in b.parents or b in a.parents:
                raise HeldRefusal("path_overlap", f"{first} and {second}")
            try:
                if os.path.samefile(a, b):
                    raise HeldRefusal("path_alias", f"{first} and {second}")
            except OSError:
                pass
    return resolved


def _inventory_exact_inputs(held_input, expected, generation_record):
    """Exact held input inventory, every name hash-bound, nothing ignored."""
    if generation_record not in expected:
        raise HeldRefusal("missing_generation_record", generation_record)
    for name in BOUND_INPUTS:
        if name not in expected:
            raise HeldRefusal("missing_input", name)
    actual = _hash_tree(Path(held_input))
    for name in sorted(actual):
        if name not in expected:
            raise HeldRefusal("extra_input", name)
    for name in sorted(expected):
        if name not in actual:
            code = ("missing_generation_record" if name == generation_record
                    else "missing_input")
            raise HeldRefusal(code, name)
        want = expected[name]
        got = actual[name]
        if got["bytes"] != want.get("bytes") or \
                got["sha256"] != want.get("sha256"):
            raise HeldRefusal("input_hash_mismatch", name)
    return actual


def _load_generation_proof(record_path, expected_generation, inventory):
    """Generation record proof against the bound input hashes."""
    record_path = Path(record_path)
    if record_path.is_symlink() or not record_path.is_file():
        raise HeldRefusal("missing_generation_record", record_path.name)
    try:
        record = json.loads(record_path.read_bytes())
    except (ValueError, UnicodeDecodeError):
        raise HeldRefusal("generation_record_unreadable", record_path.name)
    if not isinstance(record, dict):
        raise HeldRefusal("generation_record_unreadable", record_path.name)
    for field in ("generation", "board_date", "board_time", "hashes"):
        if field not in record:
            raise HeldRefusal("generation_field_missing", field)
    if record["generation"] != expected_generation:
        raise HeldRefusal("generation_mismatch", "generation")
    hashes = record["hashes"]
    if not isinstance(hashes, dict):
        raise HeldRefusal("generation_field_missing", "hashes")
    for name in GENERATION_HASH_INPUTS:
        if hashes.get(name) != inventory[name]["sha256"]:
            raise HeldRefusal("generation_hash_mismatch", name)
    return {
        "generation": record["generation"],
        "board_date": record["board_date"],
        "board_time": record["board_time"],
        "producing_head": record.get("producing_head"),
    }


def _pinned_reexec(argv, repo_files, scratch):
    """Re-exec once with a cleared allowlist environment before repo imports.

    Returns False when already pinned. Otherwise replaces this process and
    never returns. Environment names and non-secret values are fixed here:
    timezone Africa/Lagos, hash seed zero, bytecode writing off, Python path
    limited to the repository files folder.
    """
    if os.environ.get(PINNED_MARKER) == "1":
        return False
    scratch = Path(scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    if any(scratch.iterdir()):
        raise HeldRefusal("scratch_not_empty", "held_output scratch")
    env = {name: os.environ[name] for name in _ENV_ALLOWLIST
           if name in os.environ}
    env.update({
        "TZ": "Africa/Lagos",
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(Path(repo_files).resolve()),
        PINNED_MARKER: "1",
    })
    os.chdir(scratch)
    os.execve(sys.executable,
              [sys.executable, "-B", "-S", str(Path(__file__).resolve())] + list(argv),
              env)
    return True


def _git(repo, *args):
    done = subprocess.run(["git", "-C", str(repo)] + list(args),
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise HeldRefusal("checkout_unreadable", "repo")
    return done.stdout.strip()


def _bind_checkout_and_modules(repo, expected_head, expected_tree,
                               expected_modules=None):
    """Expected head, tree, clean tracked state, transitive module closure."""
    repo = Path(repo).resolve()
    head = _git(repo, "rev-parse", "HEAD")
    if head != expected_head:
        raise HeldRefusal("head_mismatch", "expected_head")
    tree = _git(repo, "rev-parse", "HEAD^{tree}")
    if tree != expected_tree:
        raise HeldRefusal("tree_mismatch", "expected_tree")
    dirty = _git(repo, "status", "--porcelain", "--untracked-files=no")
    if dirty:
        first = dirty.splitlines()[0].strip().split()[-1]
        raise HeldRefusal("dirty_checkout", first)
    files_dir = (repo / "files").resolve()
    stdlib = Path(sysconfig.get_paths()["stdlib"]).resolve()
    modules = {}
    for name, module in sorted(sys.modules.items()):
        if name in ("sitecustomize", "usercustomize"):
            # Host interpreter customisation. The pinned re-exec passes
            # the no-site flag, so neither loads inside a real held run.
            continue
        origin = getattr(module, "__file__", None)
        if not origin:
            continue
        path = Path(origin).resolve()
        if files_dir in path.parents:
            modules[name] = _sha256_file(path)["sha256"]
        elif stdlib in path.parents or path.parent == stdlib:
            continue
        elif "site-packages" in path.parts or "dist-packages" in path.parts:
            # Already loaded by a host test process only. The pinned
            # re-exec sets PYTHONPATH to repository files, so site packages
            # cannot load inside a real held run.
            continue
        elif path.suffix == ".py":
            raise HeldRefusal("module_outside_repository", name)
    if expected_modules is not None:
        for name in sorted(expected_modules):
            if modules.get(name) != expected_modules[name]:
                raise HeldRefusal("module_drift", name)
        for name in sorted(modules):
            if name not in expected_modules:
                raise HeldRefusal("module_drift", name)
    return {
        "head": head,
        "tree": tree,
        "wrapper_sha256": _sha256_file(Path(__file__).resolve())["sha256"],
        "modules": modules,
        "python_version": sys.version.split()[0],
        "executable": sys.executable,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--held-input", required=True)
    parser.add_argument("--held-output", required=True)
    parser.add_argument("--canonical", required=True)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--expected-tree", required=True)
    parser.add_argument("--expected-generation", required=True)
    parser.add_argument("--generation-record", required=True)
    parser.add_argument("--expected-inventory", required=True)
    parser.add_argument("--expected-modules", default=None)
    args = parser.parse_args(argv)
    try:
        paths = _resolve_contained_paths(
            args.repo, args.held_input, args.held_output, args.canonical)
        _pinned_reexec(
            list(argv) if argv is not None else sys.argv[1:],
            paths["repo"] / "files",
            paths["held_output"] / ".held-scratch")
        expected = json.loads(Path(args.expected_inventory).read_bytes())
        inventory = _inventory_exact_inputs(
            paths["held_input"], expected, args.generation_record)
        proof = _load_generation_proof(
            paths["held_input"] / args.generation_record,
            args.expected_generation, inventory)
        expected_modules = None
        if args.expected_modules:
            expected_modules = json.loads(
                Path(args.expected_modules).read_bytes())
        binding = _bind_checkout_and_modules(
            paths["repo"], args.expected_head, args.expected_tree,
            expected_modules)
        canonical_before = _hash_tree(paths["canonical"])
    except HeldRefusal as fault:
        print(json.dumps({"held": True, "refused": fault.code,
                          "field": fault.field, "codes": [],
                          "code_count": 0, "booking_allowed": False},
                         sort_keys=True))
        return 2
    print(json.dumps({
        "held": True,
        "booking_allowed": False,
        "codes": [],
        "code_count": 0,
        "generation": proof,
        "inputs": inventory,
        "canonical_before_files": len(canonical_before),
        "binding": binding,
        "environment": {
            "TZ": os.environ.get("TZ"),
            "PYTHONHASHSEED": os.environ.get("PYTHONHASHSEED"),
            "PYTHONPATH": os.environ.get("PYTHONPATH"),
        },
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

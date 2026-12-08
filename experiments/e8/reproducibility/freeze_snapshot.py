#!/usr/bin/env python3
"""Record and verify an explicit artifact list; never run the experiment."""

from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import tempfile
from datetime import datetime, timezone


SCHEMA_VERSION = "1.0"
TOOL_VERSION = "1.0.0"
STATUSES = {"present", "unspecified", "missing", "rejected", "error"}


class FormatError(ValueError):
    pass


class UnsafePathError(ValueError):
    pass


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise FormatError(f"Duplicate JSON member: {key!r}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise FormatError(f"Non-finite JSON number is not allowed: {value}")


def parse_json(text):
    try:
        return json.loads(text, object_pairs_hook=_unique_object,
                          parse_constant=_invalid_constant)
    except json.JSONDecodeError as exc:
        raise FormatError(f"Invalid JSON: {exc}") from exc


def read_json_file(path):
    # The manifest and lock are explicit CLI inputs, not recursively discovered.
    path = Path(path).absolute()
    _check_plain_chain(path, final_directory=False)
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise FormatError(f"{path.name} must be UTF-8 JSON") from exc
    return raw, text, parse_json(text.lstrip("\ufeff"))


def validate_manifest(manifest):
    if not isinstance(manifest, dict):
        raise FormatError("Manifest must be a JSON object")
    if manifest.get("schema_version") != SCHEMA_VERSION:
        raise FormatError("Manifest schema_version must be '1.0'")
    for name in ("experiment", "version"):
        if not isinstance(manifest.get(name), str) or not manifest[name].strip():
            raise FormatError(f"Manifest {name} must be a nonempty string")
    if not isinstance(manifest.get("parameters"), dict):
        raise FormatError("Manifest parameters must be an object; use null for unknown values")
    entries = manifest.get("artifacts")
    if not isinstance(entries, list):
        raise FormatError("Manifest artifacts must be an array")
    ids = set()
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise FormatError(f"Artifact {index} must be an object")
        identifier = entry.get("id")
        if not isinstance(identifier, str) or not identifier.strip():
            raise FormatError(f"Artifact {index} needs a nonempty id")
        if identifier in ids:
            raise FormatError(f"Duplicate artifact id: {identifier!r}")
        ids.add(identifier)
        if not isinstance(entry.get("role"), str) or not entry["role"].strip():
            raise FormatError(f"Artifact {identifier!r} needs a nonempty role")
        if type(entry.get("required")) is not bool:
            raise FormatError(f"Artifact {identifier!r} must explicitly set required to true or false")
        if entry.get("path") is not None and not isinstance(entry["path"], str):
            raise FormatError(f"Artifact {identifier!r}: path must be a string or null")
    return entries


def relative_parts(path):
    """Accept portable root-relative names; reject traversal and drive/ADS paths."""
    if not isinstance(path, str) or not path or "\x00" in path:
        raise UnsafePathError("Path must be a nonempty relative filename")
    portable = path.replace("\\", "/")
    if portable.startswith("/") or PureWindowsPath(path).drive or ":" in portable:
        raise UnsafePathError("Absolute, drive-qualified, UNC, and colon paths are rejected")
    parts = portable.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise UnsafePathError("Empty, '.' and '..' path components are rejected")
    if any(part.rstrip(" .") != part for part in parts):
        raise UnsafePathError("Trailing dots or spaces in path components are rejected")
    return parts


def _is_link(info):
    reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & reparse)


def _check_plain_chain(path, final_directory):
    path = Path(os.path.abspath(path))
    current = Path(path.anchor)
    parts = path.parts[1:]
    if not parts:
        if not final_directory:
            raise UnsafePathError("Expected a regular file, not a filesystem root")
        return path
    for index, component in enumerate(parts):
        current = current / component
        info = current.lstat()
        if _is_link(info):
            raise UnsafePathError(f"Symbolic link or reparse point is rejected: {current}")
        want_directory = index < len(parts) - 1 or final_directory
        if want_directory and not stat.S_ISDIR(info.st_mode):
            raise UnsafePathError(f"Expected a directory: {current}")
        if not want_directory and not stat.S_ISREG(info.st_mode):
            raise UnsafePathError(f"Expected a regular file: {current}")
    return path


def _identity(info):
    return info.st_dev, info.st_ino


def _state(info):
    return (_identity(info), info.st_size, info.st_mtime_ns, info.st_ctime_ns)


class RootReader:
    """Read only regular files below a non-symlink root."""

    def __init__(self, root):
        self.root = _check_plain_chain(Path(root).expanduser(), final_directory=True)
        self.root_fd = None
        self.fd_walk = (os.name == "posix" and os.open in os.supports_dir_fd
                        and hasattr(os, "O_NOFOLLOW") and hasattr(os, "O_DIRECTORY"))

    def __enter__(self):
        if self.fd_walk:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            fd = os.open(self.root.anchor, flags)
            try:
                for component in self.root.parts[1:]:
                    next_fd = os.open(component, flags, dir_fd=fd)
                    os.close(fd)
                    fd = next_fd
            except BaseException:
                os.close(fd)
                raise
            self.root_fd = fd
        return self

    def __exit__(self, *_):
        if self.root_fd is not None:
            os.close(self.root_fd)

    def _open(self, parts):
        read_flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
        if self.fd_walk:
            directory = os.dup(self.root_fd)
            try:
                for component in parts[:-1]:
                    next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                                      dir_fd=directory)
                    os.close(directory)
                    directory = next_fd
                before = os.stat(parts[-1], dir_fd=directory, follow_symlinks=False)
                if _is_link(before) or not stat.S_ISREG(before.st_mode):
                    raise UnsafePathError("Artifact must be a regular file, not a link or directory")
                fd = os.open(parts[-1], read_flags | os.O_NOFOLLOW, dir_fd=directory)
            finally:
                os.close(directory)
        else:
            target = self.root.joinpath(*parts)
            _check_plain_chain(target, final_directory=False)
            before = target.lstat()
            fd = os.open(target, read_flags | getattr(os, "O_NOFOLLOW", 0))
        after_open = os.fstat(fd)
        if not stat.S_ISREG(after_open.st_mode) or _identity(before) != _identity(after_open):
            os.close(fd)
            raise UnsafePathError("Artifact changed while opening or is not a regular file")
        return fd

    def fingerprint(self, path):
        parts = relative_parts(path)
        fd = self._open(parts)
        digest = hashlib.sha256()
        total = 0
        with os.fdopen(fd, "rb") as handle:
            before = os.fstat(handle.fileno())
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                total += len(chunk)
                digest.update(chunk)
            after = os.fstat(handle.fileno())
        if _state(before) != _state(after) or total != before.st_size:
            raise OSError("Artifact changed during hashing; retry with a stable input tree")
        if not self.fd_walk:
            target = self.root.joinpath(*parts)
            _check_plain_chain(target, final_directory=False)
            if _state(target.lstat()) != _state(after):
                raise OSError("Artifact changed during hashing; retry with a stable input tree")
        return {"sha256": digest.hexdigest(), "bytes": total}


def unknown_parameters(value, prefix="/parameters"):
    result = []
    if value is None:
        return [prefix]
    if isinstance(value, dict):
        for key, child in value.items():
            escaped = key.replace("~", "~0").replace("/", "~1")
            result.extend(unknown_parameters(child, prefix + "/" + escaped))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            result.extend(unknown_parameters(child, prefix + "/" + str(index)))
    return result


def inspect_artifact(reader, entry):
    record = {key: entry.get(key) for key in ("id", "path", "role", "required")}
    record.update({"status": "unspecified", "sha256": None, "bytes": None})
    if record["path"] is None:
        record["detail"] = "Path is unknown; no file was read"
        return record
    try:
        record.update(reader.fingerprint(record["path"]))
        record["status"] = "present"
    except FileNotFoundError:
        record.update(status="missing", detail="Declared file or parent directory does not exist")
    except UnsafePathError as exc:
        record.update(status="rejected", detail=str(exc))
    except OSError as exc:
        rejected = exc.errno in {errno.ELOOP, errno.ENOTDIR}
        record.update(status="rejected" if rejected else "error", detail=str(exc))
    return record


def snapshot_flags(records, parameters):
    missing_required = [r["id"] for r in records if r["required"] and r["status"] != "present"]
    rejected_or_error = [r["id"] for r in records if r["status"] in {"rejected", "error"}]
    return {
        "missing_required": missing_required,
        "rejected_or_error": rejected_or_error,
        "unrecorded_optional": [r["id"] for r in records if not r["required"] and r["status"] != "present"],
        "unknown_parameter_paths": unknown_parameters(parameters),
        "ready": not missing_required and not rejected_or_error,
    }


def write_lock(path, lock, protected_paths):
    path = Path(os.path.abspath(path))
    if path in protected_paths:
        raise UnsafePathError("Output lock must not overwrite the manifest or a declared artifact")
    _check_plain_chain(path.parent, final_directory=True)
    if path.exists() or path.is_symlink():
        _check_plain_chain(path, final_directory=False)
        for protected in protected_paths:
            if protected.exists() and os.path.samefile(path, protected):
                raise UnsafePathError("Output lock must not overwrite the manifest or a declared artifact")
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(lock, handle, ensure_ascii=True, indent=2, allow_nan=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def make_snapshot(args):
    raw, source_text, manifest = read_json_file(args.manifest)
    entries = validate_manifest(manifest)
    with RootReader(args.root) as reader:
        protected = {Path(os.path.abspath(args.manifest))}
        for entry in entries:
            if entry.get("path") is not None:
                try:
                    protected.add(reader.root.joinpath(*relative_parts(entry["path"])))
                except UnsafePathError:
                    pass  # The artifact record below reports this rejection.
        records = [inspect_artifact(reader, entry) for entry in entries]
    flags = snapshot_flags(records, manifest["parameters"])
    lock = {
        "schema_version": SCHEMA_VERSION,
        "kind": "explicit-artifact-snapshot",
        "tool_version": TOOL_VERSION,
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "manifest": {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                     "raw_utf8": source_text},
        "metadata": {key: value for key, value in manifest.items() if key != "artifacts"},
        "artifacts": records,
        "ready": flags.pop("ready"),
        "flags": flags,
        "scope": "Required-artifact inventory and byte integrity only; no experiment was run.",
    }
    write_lock(args.out, lock, protected)
    print_json({"command": "snapshot", "lock": str(Path(args.out).absolute()),
                "ready": lock["ready"], "recorded_files": sum(r["status"] == "present" for r in records),
                "flags": flags, "scope": lock["scope"]})
    return 0 if lock["ready"] else 1


def validate_lock(lock):
    if not isinstance(lock, dict) or lock.get("schema_version") != SCHEMA_VERSION:
        raise FormatError("Unsupported or invalid lock schema")
    if lock.get("kind") != "explicit-artifact-snapshot":
        raise FormatError("Not an explicit-artifact-snapshot lock")
    captured = lock.get("manifest")
    if not isinstance(captured, dict) or not isinstance(captured.get("raw_utf8"), str):
        raise FormatError("Lock is missing the captured manifest bytes")
    raw = captured["raw_utf8"].encode("utf-8")
    if type(captured.get("bytes")) is not int or captured["bytes"] != len(raw):
        raise FormatError("Captured manifest byte count does not match")
    if captured.get("sha256") != hashlib.sha256(raw).hexdigest():
        raise FormatError("Captured manifest SHA-256 does not match")
    manifest = parse_json(captured["raw_utf8"].lstrip("\ufeff"))
    entries = validate_manifest(manifest)
    metadata = {key: value for key, value in manifest.items() if key != "artifacts"}
    if lock.get("metadata") != metadata:
        raise FormatError("Lock metadata does not match the captured manifest")
    records = lock.get("artifacts")
    if not isinstance(records, list) or len(records) != len(entries):
        raise FormatError("Lock artifact list does not match the captured manifest")
    for entry, record in zip(entries, records):
        if not isinstance(record, dict):
            raise FormatError("Invalid artifact record")
        if any(record.get(key) != entry.get(key) for key in ("id", "path", "role", "required")):
            raise FormatError("Lock artifact identity does not match the captured manifest")
        if record.get("status") not in STATUSES:
            raise FormatError("Unknown artifact status in lock")
        if record["status"] == "present":
            relative_parts(record["path"])
            if not isinstance(record.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"]):
                raise FormatError("Invalid recorded SHA-256")
            if type(record.get("bytes")) is not int or record["bytes"] < 0:
                raise FormatError("Invalid recorded byte count")
    flags = snapshot_flags(records, manifest["parameters"])
    ready = flags.pop("ready")
    if type(lock.get("ready")) is not bool or lock["ready"] != ready or lock.get("flags") != flags:
        raise FormatError("Lock readiness or flags do not match its artifact records")
    return records


def verify_snapshot(args):
    _, _, lock = read_json_file(args.lock)
    records = validate_lock(lock)
    results = []
    with RootReader(args.root) as reader:
        for record in records:
            if record["status"] != "present":
                results.append({"id": record["id"], "status": "not_recorded",
                                "snapshot_status": record["status"], "required": record["required"]})
                continue
            current = inspect_artifact(reader, record)
            result = {"id": record["id"], "status": current["status"]}
            if current["status"] == "present":
                same = all(current[key] == record[key] for key in ("sha256", "bytes"))
                result["status"] = "match" if same else "mismatch"
                if not same:
                    result["expected"] = {key: record[key] for key in ("sha256", "bytes")}
                    result["actual"] = {key: current[key] for key in ("sha256", "bytes")}
            else:
                result["detail"] = current.get("detail", "File could not be verified")
            results.append(result)
    matched = all(r["status"] in {"match", "not_recorded"} for r in results)
    ok = lock["ready"] and matched
    print_json({"command": "verify", "ok": ok, "snapshot_ready": lock["ready"],
                "results": results, "unknown_parameter_paths": lock["flags"]["unknown_parameter_paths"],
                "scope": "Recorded-file byte integrity only; no experiment was run or reproduced."})
    return 0 if ok else 1


def print_json(value, stream=sys.stdout):
    print(json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False), file=stream)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=TOOL_VERSION)
    commands = parser.add_subparsers(dest="command", required=True)
    snapshot = commands.add_parser("snapshot", help="Record only explicitly listed regular files")
    snapshot.add_argument("--manifest", required=True, help="UTF-8 JSON manifest")
    snapshot.add_argument("--root", required=True, help="Artifact root directory; links are rejected")
    snapshot.add_argument("--out", required=True, help="Output lock; its parent directory must exist")
    snapshot.set_defaults(run=make_snapshot)
    verify = commands.add_parser("verify", help="Compare recorded files with their SHA-256 and sizes")
    verify.add_argument("--lock", required=True, help="Previously created lock JSON")
    verify.add_argument("--root", required=True, help="Current artifact root directory")
    verify.set_defaults(run=verify_snapshot)
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (FormatError, UnsafePathError, OSError, UnicodeError) as exc:
        print_json({"command": args.command, "ok": False, "error": str(exc)}, stream=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

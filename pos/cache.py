"""Resumable local inference. Revalidate saved raw outputs without a model."""

import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

from .local import ask
from .pilot import unique_fields


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(pack(value).encode()).hexdigest()


class RequestChanged(ValueError):
    """An existing claim belongs to a different payload or decoder constraint."""


def arguments(parser):
    parser.add_argument("cache", type=Path, help="SQLite file for one prompt/model configuration")
    parser.add_argument("--socket", type=Path, help="local llama-server Unix socket (default offline)")
    parser.add_argument("--model", help="exact weights and runtime identifier, required for inference")
    parser.add_argument("--limit", type=int, default=0, help="maximum number of NEW calls, default 0")
    parser.add_argument("--retry-failed", action="store_true",
                        help="explicitly retry interrupted or invalid responses, retaining history")


class Cache:
    def __init__(self, args, task, system, max_tokens, *, initialize=False):
        if args.limit < 0 or (args.limit and not (args.socket and args.model)):
            raise ValueError("A positive --limit requires --socket and --model")
        self.args = args
        self.stats = Counter()
        self.system = system
        self.max_tokens = max_tokens
        new = not args.cache.exists()
        if new and initialize and not args.model:
            raise ValueError("Specify --model for future requests when initializing a cache")
        if new and not args.limit and not initialize:
            raise FileNotFoundError(f"No inference cache at {args.cache}")
        self.db = sqlite3.connect(args.cache, timeout=30)
        try:
            with self.db:
                self.db.execute("CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, spec TEXT)")
                self.db.execute("""CREATE TABLE IF NOT EXISTS attempts(
                    id TEXT, attempt INTEGER, request_hash TEXT, input TEXT, state TEXT,
                    raw TEXT, finish TEXT, usage TEXT, error TEXT,
                    PRIMARY KEY(id, attempt))""")
                spec = dict(task=task, system=system, max_tokens=max_tokens, model=args.model,
                            temperature=0, seed=17)
                if new:
                    self.db.execute("INSERT INTO config VALUES (1, ?)", (pack(spec),))
                row = self.db.execute("SELECT spec FROM config WHERE id=1").fetchone()
                if not row:
                    raise ValueError("Missing cache configuration")
                self.spec = json.loads(row[0])
                if not args.model:
                    spec["model"] = self.spec["model"]
                if self.spec != spec:
                    raise ValueError("Cache configuration changed. Use a separate file or replay the original version.")
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.db.close()

    def original(self, key):
        """Return the frozen input, including optional corpus hints, for offline joins."""
        row = self.db.execute("SELECT input FROM attempts WHERE id=? ORDER BY attempt LIMIT 1",
                              (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def response(self, key):
        """Read after resolve() has revalidated this exact attempt."""
        row = self.db.execute("SELECT raw FROM attempts WHERE id=? ORDER BY attempt DESC LIMIT 1",
                              (key,)).fetchone()
        return json.loads(row[0], object_pairs_hook=unique_fields)

    def resolve(self, key, data, schema, decode, *, length_retry=None):
        """Returns (validated result, issue). Failures cannot silently become labels."""
        fingerprint = digest([data, schema])
        row = self.db.execute("""SELECT attempt,request_hash,state,raw,finish,error FROM attempts
            WHERE id=? ORDER BY attempt DESC LIMIT 1""", (key,)).fetchone()
        if row:
            attempt, old, state, raw, finish, error = row
            if old != fingerprint:
                raise RequestChanged(f"Request changed for {key}. No automatic re-inference.")
            if finish == "stop":
                try:
                    result = decode(json.loads(raw, object_pairs_hook=unique_fields))
                except ValueError as exc:
                    error = str(exc)
                else:
                    if state == "failed":
                        # An offline validator fix can recover a complete response.
                        # Preserve the original error alongside its raw answer.
                        with self.db:
                            self.db.execute("UPDATE attempts SET state='done' WHERE id=? AND attempt=?",
                                            (key, attempt))
                    self.stats["reused"] += 1
                    return result, None
            if not self.args.retry_failed:
                self.stats["blocked"] += 1
                return None, error or state
            if state == "failed" and finish == "length" and length_retry is not None:
                # The exact earlier request was checked above. Record the more
                # constrained grammar as a new attempt without editing the first.
                schema = length_retry(data)
                fingerprint = digest([data, schema])
        else:
            attempt = 0
        if self.stats["calls"] >= self.args.limit:
            self.stats["pending"] += 1
            return None, "pending"

        # Commit the claim before the RPC. A crash cannot silently repeat an expensive call.
        attempt += 1
        with self.db:
            self.db.execute("""INSERT INTO attempts(id,attempt,request_hash,input,state)
                VALUES (?,?,?,?,'started')""", (key, attempt, fingerprint, pack(data)))
        self.stats["calls"] += 1
        raw = finish = error = result = None
        usage = {}
        try:
            raw, finish, usage = ask(self.args.socket, self.system, data, schema,
                                     max_tokens=self.max_tokens)
            for field in ("prompt_tokens", "completion_tokens"):
                self.stats[field] += usage[field]
            if finish != "stop":
                raise ValueError(f"Incomplete response: {finish}")
            result = decode(json.loads(raw, object_pairs_hook=unique_fields))
        except ValueError as exc:
            error = str(exc)
            self.stats["invalid"] += 1
        except (OSError, KeyError, IndexError, TypeError) as exc:
            error = str(exc)
            raise
        finally:
            with self.db:
                self.db.execute("""UPDATE attempts SET raw=?,finish=?,usage=?,error=?,state=?
                    WHERE id=? AND attempt=?""",
                    (raw, finish, pack(usage), error, "done" if result is not None else "failed",
                     key, attempt))
        return result, error

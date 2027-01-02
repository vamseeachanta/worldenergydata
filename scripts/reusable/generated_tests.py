#!/usr/bin/env python3
"""Generate offline pytest modules from reviewed YAML lists.

Run from the checkout with the test extra. Generating never imports targets or
records their answers. Treat project callables as code to review before pytest.
See tests/fixtures/generated_tests for complete input examples.

* frozen-inputs: factory(tmp_path) prepares inputs in argument order. The
  generator takes those Paths and an output directory. The hook is a name
  in its module. Digest keys are dotted paths in the published JSON sidecar.
* mcp-parity: call(payload, **dependencies). A dependency is a zero-argument
  factory or $key in the JSON fixture. Compare the entire JSON response.
  For a separate refused list of {input, field} rows, declare exception.
* download-budgets: call(cache_arg=tmp_path, **constructor), then method with
  kwargs and budget. Responses match URL suffixes or request parameters.
  Map each protected cache file to its expected body or binary fixture.
  For metadata with timestamps, declare stable JSON fields by dotted path.
  Use body for text or fixture for binary data. Interrupts inject InterruptedError.
* numeric-refusals: numeric_columns.yml and numeric_inputs.yml share baseline,
  substitution and rejection checks. Factories return frames or record lists.
  A method selects an instance method on a no-argument constructor.
  Accepted NumPy values must give the same result as the plain integer.
  For fractional baselines specify a valid integer control for that parameter.

Unquoted numbers must be plain decimals and flags true or false: 12:30, 010,
1_000, 0x10, .inf, .nan and yes are refused instead of becoming numbers.
A column factory must return at least one row with the declared field.

Output embeds the reviewed rows and references the original MCP fixtures.
To change a test, review the input and generate to a fresh path.
"""

from __future__ import annotations

import argparse
import ast
import builtins
import hashlib
import importlib
import io
import json
import math
import re
import socket
import sys
from dataclasses import fields, is_dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    TypeAdapter,
)

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = (
    "uv run --extra test python scripts/reusable/generated_tests.py mcp-parity "
    "tests/fixtures/generated_tests/mcp_tools.yml -o tests/test_generated_mcp.py --dry"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(
            isinstance(key, str) and key not in result,
            f"invalid or duplicate key {key!r}",
        )
        result[key] = value
    return result


# YAML 1.1 turns 12:30 into 750, 010 into 8, 1_000 into 1000 and yes into True.
# Reviewed numbers and flags must read the same to a person and to the loader.
PLAIN = {
    "int": re.compile(r"[-+]?(?:0|[1-9][0-9]*)"),
    "float": re.compile(
        r"[-+]?(?:(?:0|[1-9][0-9]*)\.[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?"
    ),
    "bool": re.compile(r"true|false"),
}


class ReviewLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return unique(self.construct_pairs(node, deep=deep))

    def compose_node(self, parent, index):
        require(not self.check_event(yaml.AliasEvent), "YAML aliases are unsupported")
        return super().compose_node(parent, index)

    def construct_plain(self, node):
        kind = node.tag.rsplit(":", 1)[-1]
        require(
            PLAIN[kind].fullmatch(node.value),
            f"ambiguous YAML {kind} {node.value!r}: quote it as text or write it"
            " as a plain decimal or true/false",
        )
        return getattr(super(), f"construct_yaml_{kind}")(node)


for _kind in PLAIN:
    ReviewLoader.add_constructor(
        f"tag:yaml.org,2002:{_kind}", ReviewLoader.construct_plain
    )


def relative(value):
    require(
        re.fullmatch(r"[\w./-]+", value)
        and not Path(value).is_absolute()
        and not {"", ".", ".."}.intersection(value.split("/")),
        f"unsafe path {value!r}",
    )
    return value


@lru_cache
def declarations(module):
    """Check project references without executing a manifest during generation."""
    path = Path(*module.split(".")).with_suffix(".py")
    roots = [ROOT, ROOT / "src", *sorted(ROOT.glob("packages/*/src"))]
    for root in roots:
        source = root / path
        if source.is_file() and source.resolve().is_relative_to(ROOT):
            return {
                node.name: node
                for node in ast.parse(source.read_bytes()).body
                if isinstance(node, (ast.ClassDef, ast.FunctionDef))
            }
    raise ValueError(f"missing project module {module}")


def reference(value):
    require(
        re.fullmatch(
            r"(?:scripts|tests|worldenergydata)(?:\.(?!__)[a-zA-Z_]\w*)+:(?!__)[a-zA-Z_]\w*",
            value,
        ),
        f"invalid project reference {value!r}",
    )
    module, name = value.split(":")
    require(name in declarations(module), f"missing callable {value}")
    return value


def resolve(value):
    module, name = value.split(":")
    return getattr(importlib.import_module(module), name)


def exception_name(value):
    if ":" in value:
        module, name = reference(value).split(":")
        require(
            isinstance(declarations(module)[name], ast.ClassDef),
            "expected exception class",
        )
    else:
        cls = getattr(builtins, value, None)
        require(
            isinstance(cls, type)
            and issubclass(cls, Exception)
            and cls is not Exception,
            f"invalid exception {value}",
        )
    return value


def exception(value):
    cls = resolve(value) if ":" in value else getattr(builtins, value)
    require(issubclass(cls, Exception) and cls is not Exception, value)
    return cls


Name = Annotated[str, Field(pattern=r"^(?:[a-zA-Z]|_[a-zA-Z0-9])\w*$")]
File = Annotated[str, AfterValidator(relative)]
Target = Annotated[str, AfterValidator(reference)]
Error = Annotated[str, AfterValidator(exception_name)]
Text = Annotated[str, Field(min_length=1, pattern=r"\S")]


class Model(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Case(Model):
    id: Name
    call: Target


class Refusal(Case):
    exception: Error
    match: Text

    def rejects(self):
        import pytest

        return pytest.raises(exception(self.exception), match=re.escape(self.match))


class Frozen(Refusal):
    factory: Target | None = None
    inputs: list[File]
    hook: Name
    mutate: File
    outputs: list[File]
    sidecar: File
    digests: dict[Text, File]

    def variants(self):
        files = self.inputs + self.outputs
        require(
            len(files) == len(set(files)), "input and output names must be distinct"
        )
        require(
            self.mutate in self.inputs and self.sidecar in self.outputs,
            "mutation or sidecar missing from inputs/outputs",
        )
        require(
            self.mutate in self.digests.values()
            and set(self.digests.values()) <= set(self.inputs + self.outputs),
            "declare digests for the original input and only known files",
        )
        if not self.factory:
            for file in self.inputs:
                fixture(file)
        return ["publication"]

    def check(self, variant, tmp_path, monkeypatch):
        inputs = [tmp_path / path for path in self.inputs]
        if self.factory:
            resolve(self.factory)(tmp_path)
        else:
            for name, path in zip(self.inputs, inputs):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(fixture(name).read_bytes())
        original = {name: path.read_bytes() for name, path in zip(self.inputs, inputs)}
        out = tmp_path / "published"
        build = resolve(self.call)
        build(*inputs, out)
        published = {name: (out / name).read_bytes() for name in self.outputs}
        contents = original | published
        sidecar = json.loads(published[self.sidecar], object_pairs_hook=unique)
        for key, name in self.digests.items():
            recorded = sidecar
            for part in key.split("."):
                recorded = recorded[part]
            assert recorded == hashlib.sha256(contents[name]).hexdigest(), key

        # Distinct previous bytes detect an erroneous re-publication of identical output.
        previous = {name: b"previous:" + body for name, body in published.items()}
        for name, body in previous.items():
            (out / name).write_bytes(body)
        module = importlib.import_module(self.call.split(":")[0])
        render = getattr(module, self.hook)
        path = tmp_path / self.mutate

        def mutate(*args, **kwargs):
            result = render(*args, **kwargs)
            path.write_bytes(original[self.mutate] + b"changed")
            return result

        monkeypatch.setattr(module, self.hook, mutate)
        with self.rejects():
            build(*inputs, out)
        assert path.read_bytes() == original[self.mutate] + b"changed"
        assert {name: (out / name).read_bytes() for name in previous} == previous


def fixture(value):
    path = ROOT / relative(value)
    require(
        path.resolve().is_relative_to(ROOT) and path.is_file(),
        f"missing or unsafe fixture {value}",
    )
    return path


def compare(actual, expected, *, rel, abs_tol, path="$"):
    """Only floating results have tolerances. Counts, booleans and keys are exact."""
    if isinstance(expected, float) and type(actual) in (float, int):
        assert math.isclose(actual, expected, rel_tol=rel, abs_tol=abs_tol), (
            path,
            actual,
            expected,
        )
        return
    assert type(actual) is type(expected), (path, actual, expected)
    if isinstance(expected, dict):
        assert actual.keys() == expected.keys(), (path, actual.keys() ^ expected.keys())
        pairs = expected.items()
    elif isinstance(expected, list):
        assert len(actual) == len(expected), path
        pairs = enumerate(expected)
    else:
        assert actual == expected, (path, actual, expected)
        return
    for key, value in pairs:
        exact = key in ("source", "provenance", "error")
        compare(
            actual[key],
            value,
            rel=0 if exact else rel,
            abs_tol=0 if exact else abs_tol,
            path=f"{path}.{key}",
        )


class Parity(Case):
    fixture: File
    dependencies: dict[Name, str]
    rel: float = Field(ge=0)
    abs_tol: float = Field(ge=0)
    exception: Error | None = None

    def document(self):
        doc = json.loads(fixture(self.fixture).read_bytes(), object_pairs_hook=unique)
        json.dumps(doc, allow_nan=False)
        require(
            isinstance(doc, dict) and doc.get("tool") == self.id, "wrong fixture tool"
        )
        return doc

    def variants(self):
        doc = self.document()
        for dep in self.dependencies.values():
            if dep.startswith("$"):
                require(dep[1:] in doc, f"missing dependency {dep}")
            else:
                reference(dep)
        refused = doc.get("refused", [])
        require(
            isinstance(refused, list) and bool(refused) == (self.exception is not None),
            "declare an exception exactly when the fixture has refused cases",
        )
        for row in refused:
            require(
                isinstance(row, dict)
                and set(row) == {"input", "field"}
                and isinstance(row["input"], dict)
                and isinstance(row["field"], str)
                and row["field"].strip(),
                "refused rows require input and field",
            )
        rows = doc.get("cases", [doc])
        require(isinstance(rows, list) and rows, "empty MCP cases")
        for row in rows:
            require(
                isinstance(row, dict)
                and ("expected" in row) != ("expected_output" in row)
                and isinstance(row.get("input"), dict)
                and isinstance(row.get("expected", row.get("expected_output")), dict),
                "each MCP case needs an input and expected JSON object",
            )
        return rows + refused

    def check(self, variant, tmp_path, monkeypatch):
        import pytest

        doc = self.document()
        deps = {
            key: doc[value[1:]] if value.startswith("$") else resolve(value)()
            for key, value in self.dependencies.items()
        }
        tool = resolve(self.call)
        if set(variant) == {"input", "field"}:
            with pytest.raises(exception(self.exception)) as error:
                tool(variant["input"], **deps)
            assert error.value.field == variant["field"]
            assert variant["field"] in str(error.value)
            return
        actual = tool(variant["input"], **deps)
        compare(
            json.loads(json.dumps(actual, allow_nan=False)),
            variant.get("expected", variant.get("expected_output")),
            rel=self.rel,
            abs_tol=self.abs_tol,
        )


class Numeric(Refusal):
    method: Name | None = None

    def invoke(self):
        target = resolve(self.call)
        return getattr(target(), self.method) if self.method else target


class Column(Numeric):
    factory: Target
    args: list[JsonValue]
    field: Text
    prohibit_separators: bool

    def variants(self):
        require(self.prohibit_separators, "column must explicitly prohibit separators")
        return ["grouped"]

    def check(self, variant, tmp_path, monkeypatch):
        factory = resolve(self.factory)
        load = self.invoke()
        load(factory(*self.args))
        records = factory(*self.args)
        # An empty or column-less baseline leaves no value to mutate: the
        # review is wrong, not the loader, so say so instead of IndexError.
        require(
            len(records) > 0,
            f"{self.id}: factory {self.factory} returned no rows to mutate;"
            " supply at least one row in args",
        )
        columns = records[0] if isinstance(records, list) else records.columns
        require(
            self.field in columns,
            f"{self.id}: factory {self.factory} returned no {self.field} column",
        )
        if isinstance(records, list):
            records[0][self.field] = "1,234"
        else:
            records[self.field] = records[self.field].astype(object)
            records.at[records.index[0], self.field] = "1,234"
        with self.rejects():
            load(records)


def compare_result(actual, expected):
    """Compare scalar, array, dataclass and DataFrame results exactly.

    On either side, dataclasses, dicts, lists and tuples require the same
    type, keys or length, and recursively equal values. A sequence cannot
    stand in for an array. Arrays must match in shape and dtype. Scalars
    must share a dtype kind, treating signed and unsigned integers alike.
    Masked entries fail on either side. Matching NaNs are allowed.
    DataFrame object columns and object arrays are compared cell by cell.
    """
    import numpy as np
    import pandas as pd

    # Converting a sequence to an array can drop masks or turn bools into numbers.
    containers = (dict, list, tuple)
    if isinstance(actual, containers) or isinstance(expected, containers):
        assert type(actual) is type(expected), (actual, expected)

    if is_dataclass(expected):
        assert type(actual) is type(expected)
        for field in fields(expected):
            compare_result(getattr(actual, field.name), getattr(expected, field.name))
    elif isinstance(expected, pd.DataFrame):
        pd.testing.assert_frame_equal(actual, expected, check_exact=True)
        # Object cells compare by ==, so True passes for 1.0 and a fully
        # masked array for its data; recheck each object cell.
        for column in expected.columns[expected.dtypes == object]:
            for item, want in zip(actual[column], expected[column]):
                compare_result(item, want)
    elif isinstance(expected, dict):
        # NumPy's assert_equal recurses into containers without strict=True
        # or the mask check, so compare each item here instead.
        assert actual.keys() == expected.keys(), (actual, expected)
        for key in expected:
            compare_result(actual[key], expected[key])
    elif isinstance(expected, (list, tuple)):
        assert len(actual) == len(expected), (actual, expected)
        for item, want in zip(actual, expected):
            compare_result(item, want)
    else:
        # NumPy equality ignores masked positions, even in strict mode.
        assert not np.ma.is_masked(actual), "masked actual result"
        assert not np.ma.is_masked(expected), "masked expected result"
        # NumPy's dtype kind keeps a bool, complex or timedelta64 from
        # standing in for an integer; signed and unsigned ints are one kind.
        kinds = [
            np.asarray(value).dtype.kind.replace("u", "i")
            for value in (actual, expected)
        ]
        assert kinds[0] == kinds[1], (actual, expected)
        if kinds[1] == "O" and np.ndim(expected):
            # Object arrays compare cells by ==, which lets True pass for
            # 1.0; check the shape, then compare each cell.
            assert np.shape(actual) == np.shape(expected), (actual, expected)
            for item, want in zip(np.ravel(actual), np.ravel(expected)):
                compare_result(item, want)
        else:
            # strict=True refuses broadcasting: an empty array or a repeated
            # array must not pass as the expected scalar (NumPy >= 2.0).
            np.testing.assert_equal(actual, expected, strict=True)


class Duration(Numeric):
    baseline: dict[Name, JsonValue]
    parameter: Name
    accepted: list[
        Literal[
            "int8",
            "int16",
            "int32",
            "int64",
            "uint8",
            "uint16",
            "uint32",
            "uint64",
            "float32",
            "float64",
        ]
    ] = Field(min_length=1)
    control: int | None = None

    def variants(self):
        baseline = self.baseline.get(self.parameter)
        require(type(baseline) in (int, float), "provide a numeric baseline")
        require(
            type(baseline) is int or self.control is not None,
            "declare an integer control",
        )
        require(len(self.accepted) == len(set(self.accepted)), "duplicate control type")
        require(
            any("int" in dtype for dtype in self.accepted),
            "include a NumPy integer control",
        )
        return ["D", "s", "ns", "NaT", *self.accepted]

    def check(self, variant, tmp_path, monkeypatch):
        import numpy as np

        call = self.invoke()
        expected = call(**self.baseline)
        value = (
            self.control if self.control is not None else self.baseline[self.parameter]
        )
        if variant in self.accepted:
            if self.control is not None:
                expected = call(**{**self.baseline, self.parameter: value})
            actual = call(
                **{**self.baseline, self.parameter: getattr(np, variant)(value)}
            )
            compare_result(actual, expected)
        else:
            duration = (
                np.timedelta64("NaT")
                if variant == "NaT"
                else np.timedelta64(value, variant)
            )
            with self.rejects():
                call(**{**self.baseline, self.parameter: duration})


class Content(Model):
    body: Text | None = None
    fixture: File | None = None

    def bytes(self):
        require(
            (self.body is None) != (self.fixture is None),
            "declare a body or binary fixture",
        )
        return (
            fixture(self.fixture).read_bytes() if self.fixture else self.body.encode()
        )


class Response(Content):
    request: Text | dict[Name, JsonValue] = Field(min_length=1)


class Metadata(Model):
    fields: dict[Text, JsonValue] = Field(min_length=1)


class Reply(io.BytesIO):
    """Offline stream supporting both urllib and requests."""

    status = 200

    def __init__(self, body, headers, interrupt):
        super().__init__(body)
        self.headers = headers
        self.interrupt = interrupt
        self.sizes = []

    def raise_for_status(self):
        pass

    def read(self, size=-1):
        self.sizes.append(size)
        if self.interrupt:
            if self.tell():
                raise InterruptedError("interrupted test response")
            size = 1
        return super().read(size)

    def iter_content(self, chunk_size):
        while chunk := self.read(chunk_size):
            yield chunk


class Download(Case):
    constructor: dict[Name, JsonValue] = {}
    cache_arg: Name
    cache: dict[File, Content | Metadata] = Field(min_length=1)
    method: Name
    kwargs: dict[Name, JsonValue]
    budget: Name
    transport: Literal["urlopen", "requests"]
    chunk: int = Field(gt=0)
    headers: dict[str, str] = {}
    responses: list[Response] = Field(min_length=2)
    exception: Error
    interrupted: Error

    def variants(self):
        require(
            self.budget not in self.kwargs and self.cache_arg not in self.constructor,
            "duplicate budget or cache argument",
        )
        lengths = [len(item.bytes()) for item in self.responses]
        for expected in self.cache.values():
            if isinstance(expected, Content):
                require(
                    expected.bytes() not in (b"", b"previous"), "invalid cache body"
                )
        require(
            all(lengths) and lengths[-1] > 1,
            "use nonempty bodies and a final reply over one byte",
        )
        return [
            "exact",
            "overrun",
            "overrun-cold",
            "spent",
            "zero",
            "interrupted",
            "oversized",
        ]

    def check(self, variant, tmp_path, monkeypatch):
        import pytest

        lengths = [len(item.bytes()) for item in self.responses]
        cold = variant == "overrun-cold"
        if cold:
            variant = "overrun"
        total = sum(lengths)
        budget = {
            "exact": total,
            "overrun": total - 1,
            "spent": total - lengths[-1],
            "zero": 0,
            "interrupted": total,
            "oversized": sys.maxsize + 1,
        }[variant]
        replies = []

        def get(request, **kwargs):
            index = len(replies)
            item = self.responses[index]
            if isinstance(item.request, str):
                url = getattr(request, "full_url", request)
                assert url.endswith(item.request)
            else:
                assert item.request.items() <= kwargs["params"].items()
            if self.transport == "requests":
                assert kwargs["stream"] is True
            partial = variant == "interrupted" and index == len(lengths) - 1
            reply = Reply(item.bytes(), self.headers, partial)
            replies.append(reply)
            return reply

        module = importlib.import_module(self.call.split(":")[0])
        if self.transport == "requests":
            monkeypatch.setattr(module.requests, "get", get)
        else:
            monkeypatch.setattr(module, "urlopen", get)

        paths = {tmp_path / name: expected for name, expected in self.cache.items()}
        if not cold:
            for path in paths:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"previous")
        client = resolve(self.call)(**self.constructor, **{self.cache_arg: tmp_path})
        download = getattr(client, self.method)
        args = {**self.kwargs, self.budget: budget}
        if variant in ("exact", "oversized"):
            download(**args)
            for path, expected in paths.items():
                data = path.read_bytes()
                if isinstance(expected, Content):
                    assert data == expected.bytes(), path
                else:
                    metadata = json.loads(data, object_pairs_hook=unique)
                    for key, value in expected.fields.items():
                        actual = metadata
                        for part in key.split("."):
                            actual = actual[part]
                        compare(actual, value, rel=0, abs_tol=0, path=key)
        else:
            error = self.interrupted if variant == "interrupted" else self.exception
            with pytest.raises(exception(error)):
                download(**args)
            for path in paths:
                if cold:
                    assert not path.exists()
                else:
                    assert path.read_bytes() == b"previous"
        count = {"zero": 0, "spent": len(lengths) - 1}.get(variant, len(lengths))
        assert len(replies) == count
        remaining = budget
        for index, reply in enumerate(replies):
            assert reply.closed
            assert reply.sizes[0] == min(self.chunk, remaining + 1)
            remaining -= lengths[index]


COMMANDS = {
    "frozen-inputs": (Frozen, "frozen_inputs.yml"),
    "mcp-parity": (Parity, "mcp_tools.yml"),
    "download-budgets": (Download, "download_clients.yml"),
    "numeric-refusals": (
        Column | Duration,
        "numeric_columns.yml or numeric_inputs.yml",
    ),
}


def cases(command, rows):
    require(isinstance(rows, list) and rows, "expected a non-empty list of cases")
    adapter = TypeAdapter(COMMANDS[command][0])
    ids = set()
    for row in rows:
        case = adapter.validate_python(row)
        require(case.id not in ids, f"duplicate case {case.id}")
        ids.add(case.id)
        for index, variant in enumerate(case.variants()):
            label = variant.get("name", index) if isinstance(variant, dict) else variant
            yield f"{case.id}-{label}", case, variant


def parameters(command, rows):
    import pytest

    return [
        pytest.param(case, variant, id=label)
        for label, case, variant in cases(command, rows)
    ]


def offline(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("generated tests cannot use the network")

    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)


def render(command, source):
    require(
        source.is_file() and not source.is_symlink(),
        f"missing or unsafe input {source}",
    )
    rows = yaml.load(source.read_text(encoding="utf-8"), Loader=ReviewLoader)
    data = json.dumps(rows, allow_nan=False, sort_keys=True, indent=2)
    list(cases(command, rows))
    return f'''"""Generated by scripts/reusable/generated_tests.py from reviewed inputs."""

import json

import pytest

from scripts.reusable.generated_tests import offline, parameters

ROWS = json.loads(
    r"""{data}"""
)


@pytest.mark.parametrize("case,variant", parameters("{command}", ROWS))
def test_{command.replace("-", "_")}(case, variant, tmp_path, monkeypatch):
    offline(monkeypatch)
    case.check(variant, tmp_path, monkeypatch)
'''


def write(target, body, dry):
    require(
        re.fullmatch(r"test_[a-zA-Z0-9_]+\.py", target.name)
        and ".." not in target.parts
        and target.parent.is_dir()
        and not target.is_symlink()
        and not any(parent.is_symlink() for parent in target.parents),
        "choose a safe test_*.py path in an existing directory",
    )
    data = body.encode("utf-8")
    if target.exists():
        require(
            target.is_file() and target.read_bytes() == data,
            f"refusing to replace {target}",
        )
    elif not dry:
        with target.open("xb") as stream:
            stream.write(data)
    if dry:
        sys.stdout.write(body)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Example\n  " + EXAMPLE,
    )
    commands = parser.add_subparsers(required=True, dest="command")
    for name, (_, example) in COMMANDS.items():
        sub = commands.add_parser(name, help=example)
        sub.add_argument("source", type=Path, help=example)
        sub.add_argument("-o", "--output", type=Path, required=True)
        sub.add_argument(
            "--dry", action="store_true", help="validate and print without writing"
        )
    args = parser.parse_args(argv)
    try:
        write(args.output, render(args.command, args.source), args.dry)
    except (
        ValueError,
        TypeError,
        OSError,
        yaml.YAMLError,
        RecursionError,
        SyntaxError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

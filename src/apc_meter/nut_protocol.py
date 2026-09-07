from __future__ import annotations

from dataclasses import dataclass

from apc_meter.exceptions import UpsProtocolError


def tokenize_nut_line(line: str) -> list[str]:
    tokens: list[str] = []
    current: list[str] = []
    in_quotes = False
    index = 0
    length = len(line)
    while index < length:
        char = line[index]
        if in_quotes:
            index = _append_quoted_char(line, index, char, current, tokens)
            if _closed_quote(line, index, char):
                in_quotes = False
            continue
        if char == '"':
            in_quotes = True
            index += 1
            continue
        if char.isspace():
            _flush_token(tokens, current)
            index += 1
            continue
        current.append(char)
        index += 1
    if in_quotes:
        raise UpsProtocolError("unterminated quoted value")
    _flush_token(tokens, current)
    return tokens


def _append_quoted_char(
    line: str,
    index: int,
    char: str,
    current: list[str],
    tokens: list[str],
) -> int:
    if char == "\\" and index + 1 < len(line):
        current.append(line[index + 1])
        return index + 2
    if char == '"':
        tokens.append("".join(current))
        current.clear()
        return index + 1
    current.append(char)
    return index + 1


def _closed_quote(line: str, index: int, char: str) -> bool:
    return char == '"' and (index == 0 or line[index - 1] != "\\")


def _flush_token(tokens: list[str], current: list[str]) -> None:
    if current:
        tokens.append("".join(current))
        current.clear()


@dataclass(frozen=True)
class NutResponse:
    lines: tuple[list[str], ...]

    def first_token(self) -> str | None:
        if not self.lines or not self.lines[0]:
            return None
        return self.lines[0][0]

    def raise_if_error(self) -> None:
        if self.first_token() != "ERR":
            return
        detail = " ".join(self.lines[0][1:]) if self.lines[0][1:] else "unknown NUT error"
        raise UpsProtocolError(detail)


def parse_response_lines(raw_lines: list[str]) -> NutResponse:
    tokens = tuple(tokenize_nut_line(line.rstrip("\r\n")) for line in raw_lines if line.strip())
    return NutResponse(lines=tokens)


def is_list_complete(command_tokens: list[str], response: NutResponse) -> bool:
    if not response.lines:
        return False
    last = response.lines[-1]
    return last[:2] == ["END", "LIST"] and last[2:] == command_tokens[1:]


def expect_ok(response: NutResponse) -> None:
    response.raise_if_error()
    if response.first_token() != "OK":
        raise UpsProtocolError("expected OK from NUT")


def extract_command_names(response: NutResponse) -> tuple[str, ...]:
    response.raise_if_error()
    names: list[str] = []
    for tokens in response.lines:
        if not tokens or tokens[0] != "CMD":
            continue
        if len(tokens) < 3:
            raise UpsProtocolError("invalid CMD line")
        names.append(tokens[2])
    return tuple(names)


def extract_named_values(response: NutResponse, kind: str) -> dict[str, str]:
    response.raise_if_error()
    values: dict[str, str] = {}
    for tokens in response.lines:
        parsed = _parse_named_line(tokens, kind)
        if parsed is None:
            continue
        name, value = parsed
        values[name] = value
    return values


def _parse_named_line(tokens: list[str], kind: str) -> tuple[str, str] | None:
    if not tokens or tokens[0] != kind:
        return None
    if kind == "UPS":
        if len(tokens) < 3:
            raise UpsProtocolError("invalid UPS line")
        return tokens[1], tokens[2]
    if kind == "VAR":
        if len(tokens) < 4:
            raise UpsProtocolError("invalid VAR line")
        return tokens[2], tokens[3]
    raise UpsProtocolError(f"unsupported list kind {kind}")

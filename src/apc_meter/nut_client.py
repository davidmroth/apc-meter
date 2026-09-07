from __future__ import annotations

import socket
from typing import Protocol

from apc_meter.exceptions import UpsProtocolError, UpsReadError
from apc_meter.nut_protocol import (
    extract_named_values,
    is_list_complete,
    parse_response_lines,
    tokenize_nut_line,
)


class LineTransport(Protocol):
    def exchange(self, command: str) -> list[str]:
        """Send one command and return response lines without newlines."""


class NutTcpTransport:
    def __init__(self, host: str, port: int, timeout_sec: float) -> None:
        self._host = host
        self._port = port
        self._timeout_sec = timeout_sec

    def exchange(self, command: str) -> list[str]:
        try:
            with socket.create_connection((self._host, self._port), self._timeout_sec) as conn:
                conn.settimeout(self._timeout_sec)
                conn.sendall(f"{command}\n".encode("utf-8"))
                return _read_command_response(conn, command)
        except OSError as exc:
            raise UpsReadError(f"NUT connection failed: {exc}") from exc


def _read_command_response(conn: socket.socket, command: str) -> list[str]:
    command_tokens = tokenize_nut_line(command)
    buffer = b""
    lines: list[str] = []
    while True:
        chunk = conn.recv(4096)
        if not chunk:
            break
        buffer += chunk
        buffer, new_lines = _split_complete_lines(buffer)
        lines.extend(new_lines)
        parsed = parse_response_lines(lines)
        if parsed.first_token() == "ERR":
            return lines
        if command_tokens and command_tokens[0] == "LIST":
            if is_list_complete(command_tokens, parsed):
                return lines
            continue
        if lines:
            return lines
    if not lines:
        raise UpsProtocolError("NUT closed the connection without a response")
    return lines


def _split_complete_lines(buffer: bytes) -> tuple[bytes, list[str]]:
    text = buffer.decode("utf-8", errors="replace")
    if "\n" not in text:
        return buffer, []
    *complete, remainder = text.split("\n")
    lines = [line.strip("\r") for line in complete if line.strip()]
    return remainder.encode("utf-8"), lines


class NutQueryClient:
    def __init__(self, transport: LineTransport) -> None:
        self._transport = transport

    def list_ups(self) -> dict[str, str]:
        response = parse_response_lines(self._transport.exchange("LIST UPS"))
        return extract_named_values(response, "UPS")

    def list_vars(self, ups_name: str) -> dict[str, str]:
        response = parse_response_lines(self._transport.exchange(f"LIST VAR {ups_name}"))
        return extract_named_values(response, "VAR")

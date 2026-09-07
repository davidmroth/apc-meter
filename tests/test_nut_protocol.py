import pytest

from apc_meter.exceptions import UpsProtocolError
from apc_meter.nut_protocol import (
    expect_ok,
    extract_command_names,
    extract_named_values,
    is_list_complete,
    parse_response_lines,
    tokenize_nut_line,
)


def test_it_tokenizes_quoted_values_with_spaces():
    tokens = tokenize_nut_line('VAR apc ups.model "Back-UPS RS 1500"')
    assert tokens == ["VAR", "apc", "ups.model", "Back-UPS RS 1500"]


def test_it_unescapes_quotes_inside_values():
    tokens = tokenize_nut_line(r'UPS apc "He said \"ok\""')
    assert tokens == ["UPS", "apc", 'He said "ok"']


def test_it_rejects_unterminated_quotes():
    with pytest.raises(UpsProtocolError, match="unterminated"):
        tokenize_nut_line('VAR apc ups.model "oops')


def test_it_extracts_var_map_from_list_response():
    response = parse_response_lines(
        [
            "BEGIN LIST VAR apc",
            'VAR apc battery.charge "97"',
            'VAR apc ups.status "OL CHRG"',
            "END LIST VAR apc",
        ]
    )
    values = extract_named_values(response, "VAR")
    assert values == {"battery.charge": "97", "ups.status": "OL CHRG"}
    assert is_list_complete(["LIST", "VAR", "apc"], response) is True


def test_it_extracts_ups_names():
    response = parse_response_lines(
        [
            "BEGIN LIST UPS",
            'UPS apc "Rack UPS"',
            "END LIST UPS",
        ]
    )
    assert extract_named_values(response, "UPS") == {"apc": "Rack UPS"}


def test_it_raises_on_nut_error_response():
    response = parse_response_lines(["ERR UNKNOWN-UPS"])
    with pytest.raises(UpsProtocolError, match="UNKNOWN-UPS"):
        extract_named_values(response, "VAR")


def test_it_extracts_instant_command_names():
    response = parse_response_lines(
        [
            "BEGIN LIST CMD apc",
            "CMD apc beeper.mute",
            "CMD apc load.off",
            "END LIST CMD apc",
        ]
    )
    assert extract_command_names(response) == ("beeper.mute", "load.off")
    assert is_list_complete(["LIST", "CMD", "apc"], response) is True


def test_it_rejects_truncated_command_line():
    response = parse_response_lines(["CMD apc"])
    with pytest.raises(UpsProtocolError, match="invalid CMD line"):
        extract_command_names(response)


def test_it_accepts_ok_and_rejects_other_success_tokens():
    expect_ok(parse_response_lines(["OK"]))
    with pytest.raises(UpsProtocolError, match="expected OK"):
        expect_ok(parse_response_lines(["BEGIN LIST CMD apc"]))


def test_it_rejects_truncated_var_line():
    response = parse_response_lines(["VAR apc battery.charge"])
    with pytest.raises(UpsProtocolError, match="invalid VAR line"):
        extract_named_values(response, "VAR")

import socket
import threading

from apc_meter.nut_client import NutQueryClient, NutTcpTransport, _split_complete_lines


def test_it_splits_complete_lines_and_keeps_remainder():
    remainder, lines = _split_complete_lines(b"BEGIN LIST UPS\nUPS apc \"A\"\nEND")
    assert lines == ["BEGIN LIST UPS", 'UPS apc "A"']
    assert remainder == b"END"


def start_nut_stub(replies):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    host, port = server.getsockname()

    def serve():
        conn, _ = server.accept()
        with conn:
            command = conn.recv(1024).decode("utf-8").strip()
            body = "".join(f"{line}\n" for line in replies[command])
            conn.sendall(body.encode("utf-8"))
        server.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return host, port, thread


def test_tcp_client_reads_a_complete_var_list():
    host, port, thread = start_nut_stub(
        {
            "LIST VAR apc": [
                "BEGIN LIST VAR apc",
                'VAR apc battery.charge "55"',
                "END LIST VAR apc",
            ]
        }
    )
    client = NutQueryClient(NutTcpTransport(host, port, timeout_sec=2))
    values = client.list_vars("apc")
    thread.join(timeout=2)
    assert values == {"battery.charge": "55"}

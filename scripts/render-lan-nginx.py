"""Render the LAN HTTPS edge from the supported frontend Nginx configuration."""

import argparse
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path


LAN_RANGES = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8")))


def replace_directive(config: str, expected: str, replacement: str) -> str:
    if config.count(expected) != 1:
        raise ValueError(f"Expected one frontend Nginx directive or field: {expected}")
    return config.replace(expected, replacement)


def render(config: str, bind_ip: str, port: int, allowed_lan: str) -> str:
    host = IPv4Address(bind_ip)
    network = IPv4Network(allowed_lan)
    if host not in network or not any(network.subnet_of(lan) for lan in LAN_RANGES):
        raise ValueError("The bind address must belong to an explicit private IPv4 network.")
    if not 1 <= port <= 65535:
        raise ValueError("The HTTPS port must be between 1 and 65535.")

    config = replace_directive(
        config,
        "  listen 80;",
        "  listen 443 ssl;\n"
        "  ssl_certificate /etc/nginx/test-tls/server.pem;\n"
        "  ssl_certificate_key /etc/nginx/test-tls/server.key;\n"
        "  ssl_protocols TLSv1.2 TLSv1.3;",
    )
    config = replace_directive(
        config,
        "  server_name _;",
        f"  server_name {host};\n"
        f"  if ($host != {host}) {{ return 421; }}\n"
        f"  allow {network};\n"
        "  deny all;\n"
        "  # Keep startup diagnostics and use the sanitized access log for requests.\n"
        "  error_log /dev/null;",
    )
    config = replace_directive(config, ',"client_ip":"$remote_addr"', "")
    config = replace_directive(
        config,
        "    proxy_set_header Host $host;",
        f"    proxy_set_header Host {host}:{port};\n"
        '    proxy_set_header Forwarded "";\n'
        '    proxy_set_header X-Forwarded-Host "";',
    )
    return replace_directive(
        config,
        "  # Reject source maps before static serving or the SPA fallback.",
        "  # The exact security.txt location remains public within the LAN.\n"
        "  location ~ /\\. { return 404; }\n\n"
        "  # Reject source maps before static serving or the SPA fallback.",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ip", required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--lan", required=True)
    args = parser.parse_args()
    try:
        config = render(args.template.read_text(encoding="utf-8"), args.ip, args.port, args.lan)
    except ValueError as exc:
        parser.error(str(exc))
    args.output.write_text(config, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()

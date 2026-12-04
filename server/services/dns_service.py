"""DNS stays a separate process so port 53 is not tied to the game loop.

Run ``python -m network.dns.server`` with the server directory on ``PYTHONPATH``,
or ``python scripts/run_dns.py`` from the gateway root.
"""


def main() -> None:
    from network.dns.server import main as run_dns

    run_dns()


if __name__ == "__main__":
    main()

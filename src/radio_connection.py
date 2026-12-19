"""
Connection to the Meshtastic radio.

The monitor talks to the radio through meshtasticd, the Linux-native Meshtastic
daemon, over its TCP API (port 4403 by default). meshtasticd owns the LoRa HAT
on the Pi's SPI bus; the monitor is just another client of it, like the phone
app or the web client.

A USB/serial radio is still supported for testing, with CONNECTION_TYPE=serial.

Environment variables:
    CONNECTION_TYPE   tcp (default) or serial
    MESHTASTIC_HOST   meshtasticd host name or IP (default: localhost).
                      TCP_SERVER is still read as a fallback for old setups.
    MESHTASTIC_PORT   meshtasticd TCP API port (default: 4403)
    SERIAL_PORT       serial device for CONNECTION_TYPE=serial (default: /dev/ttyUSB0)
"""

import logging
import os
import socket
import time

DEFAULT_TCP_PORT = 4403


class RadioConnectionConfig:
    def __init__(self, env=None):
        env = os.environ if env is None else env
        self.connection_type = env.get("CONNECTION_TYPE", "tcp").strip().lower()
        if self.connection_type not in ("tcp", "serial"):
            raise ValueError(f"CONNECTION_TYPE must be 'tcp' or 'serial', not '{self.connection_type}'")
        self.host = env.get("MESHTASTIC_HOST") or env.get("TCP_SERVER") or "localhost"
        self.port = int(env.get("MESHTASTIC_PORT", DEFAULT_TCP_PORT))
        self.serial_port = env.get("SERIAL_PORT", "/dev/ttyUSB0")

    def describe(self):
        if self.connection_type == "serial":
            return f"serial {self.serial_port}"
        return f"meshtasticd at {self.host}:{self.port}"


def tcp_port_open(host, port, timeout=3.0):
    """Return True if something is accepting TCP connections on host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def open_interface(config):
    """Open one interface to the radio. Raises on failure."""
    if config.connection_type == "serial":
        import meshtastic.serial_interface
        return meshtastic.serial_interface.SerialInterface(devPath=config.serial_port)

    import meshtastic.tcp_interface
    # Check the port first: TCPInterface otherwise blocks for a long time when
    # meshtasticd is still starting or the HAT failed to initialise.
    if not tcp_port_open(config.host, config.port):
        raise ConnectionError(f"Nothing listening on {config.host}:{config.port} (is meshtasticd running?)")
    return meshtastic.tcp_interface.TCPInterface(hostname=config.host, portNumber=config.port)


def connect_with_retry(config, initial_delay=5, max_delay=60):
    """
    Keep trying to open an interface until one succeeds, backing off between
    attempts up to max_delay seconds.
    """
    delay = initial_delay
    attempt = 1
    while True:
        logging.info(f"Connecting to {config.describe()} (attempt {attempt})")
        try:
            interface = open_interface(config)
            logging.info(f"Connected to {config.describe()}")
            return interface
        except Exception as e:
            logging.error(f"Could not connect to {config.describe()}: {e}. Retrying in {delay}s")
        time.sleep(delay)
        delay = min(delay * 2, max_delay)
        attempt += 1

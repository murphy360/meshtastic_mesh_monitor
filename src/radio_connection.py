"""
Connection to the Meshtastic radio.

The radio is a LoRa HAT driven by meshtasticd, the Linux-native Meshtastic
daemon. meshtasticd serves one TCP API client at a time, and that client is
MeshMonitor (the map/dashboard). The monitor connects to MeshMonitor's Virtual
Node server (port 4404 by default), which speaks the same TCP API and lets many
clients share the one radio connection.

To skip MeshMonitor and talk to meshtasticd directly, set MESHTASTIC_PORT=4403.

A USB/serial radio is still supported for testing, with CONNECTION_TYPE=serial.

Environment variables:
    CONNECTION_TYPE   tcp (default) or serial
    MESHTASTIC_HOST   Virtual Node / meshtasticd host name or IP (default: localhost).
                      TCP_SERVER is still read as a fallback for old setups.
    MESHTASTIC_PORT   TCP API port (default: 4404, MeshMonitor's Virtual Node;
                      4403 is meshtasticd itself)
    SERIAL_PORT       serial device for CONNECTION_TYPE=serial (default: /dev/ttyUSB0)
"""

import logging
import os
import socket
import time

DEFAULT_TCP_PORT = 4404  # MeshMonitor Virtual Node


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
        return f"TCP API at {self.host}:{self.port}"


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
        raise ConnectionError(f"Nothing listening on {config.host}:{config.port} (is MeshMonitor's Virtual Node, or meshtasticd, running?)")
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
            # It keeps retrying, so a failed attempt is a warning. The daily log
            # review only files errors.
            logging.warning(f"Could not connect to {config.describe()}: {e}. Retrying in {delay}s")
        time.sleep(delay)
        delay = min(delay * 2, max_delay)
        attempt += 1

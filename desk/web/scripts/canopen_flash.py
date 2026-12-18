#!/usr/bin/env python3
# Copyright (c) 2020 Vestas Wind Systems A/S
# Copyright (c) 2025 FCS
#
# SPDX-License-Identifier: Apache-2.0

"""
Standalone CANopen firmware flasher for Zephyr DSP 302-3 program download.

Extracted from the Zephyr west runner (canopen_program.py).
Outputs JSON-structured progress lines to stdout for machine parsing.
"""

import argparse
import json
import os
import sys
import time

try:
    import canopen
except ImportError:
    print(json.dumps({"event": "error", "message": "python-canopen not installed: pip install canopen"}))
    sys.exit(1)

# Object dictionary indexes
H1F50_PROGRAM_DATA = 0x1F50
H1F51_PROGRAM_CTRL = 0x1F51
H1F56_PROGRAM_SWID = 0x1F56
H1F57_FLASH_STATUS = 0x1F57

# Program control commands
PROGRAM_CTRL_STOP = 0x00
PROGRAM_CTRL_START = 0x01
PROGRAM_CTRL_RESET = 0x02
PROGRAM_CTRL_CLEAR = 0x03
PROGRAM_CTRL_ZEPHYR_CONFIRM = 0x80

# Defaults — match board_runner_args from fcs-controller-firmware
DEFAULT_PROGRAM_NUMBER = 1
DEFAULT_DOWNLOAD_BUFFER_SIZE = 1024
DEFAULT_TIMEOUT = 25.0
DEFAULT_SDO_TIMEOUT = 5.0
DEFAULT_SDO_RETRIES = 3


def emit(event: str, **kwargs):
    """Print a JSON event line to stdout."""
    msg = {"event": event, **kwargs}
    print(json.dumps(msg), flush=True)


def create_object_dictionary():
    """Create a synthetic CANopen object dictionary for program download."""
    objdict = canopen.objectdictionary.ObjectDictionary()

    array = canopen.objectdictionary.Array("Program data", 0x1F50)
    member = canopen.objectdictionary.Variable("", 0x1F50, subindex=1)
    member.data_type = canopen.objectdictionary.DOMAIN
    array.add_member(member)
    objdict.add_object(array)

    array = canopen.objectdictionary.Array("Program control", 0x1F51)
    member = canopen.objectdictionary.Variable("", 0x1F51, subindex=1)
    member.data_type = canopen.objectdictionary.UNSIGNED8
    array.add_member(member)
    objdict.add_object(array)

    array = canopen.objectdictionary.Array("Program software ID", 0x1F56)
    member = canopen.objectdictionary.Variable("", 0x1F56, subindex=1)
    member.data_type = canopen.objectdictionary.UNSIGNED32
    array.add_member(member)
    objdict.add_object(array)

    array = canopen.objectdictionary.Array("Flash error ID", 0x1F57)
    member = canopen.objectdictionary.Variable("", 0x1F57, subindex=1)
    member.data_type = canopen.objectdictionary.UNSIGNED32
    array.add_member(member)
    objdict.add_object(array)

    return objdict


class CANopenFlasher:
    """CANopen program downloader with JSON progress output."""

    def __init__(self, channel: str, node_id: int, program_number: int = DEFAULT_PROGRAM_NUMBER,
                 sdo_retries: int = DEFAULT_SDO_RETRIES, sdo_timeout: float = DEFAULT_SDO_TIMEOUT,
                 download_buffer_size: int = DEFAULT_DOWNLOAD_BUFFER_SIZE,
                 block_transfer: bool = False):
        self.node_id = node_id
        self.channel = channel
        self.program_number = program_number
        self.download_buffer_size = download_buffer_size
        self.block_transfer = block_transfer

        self.network = canopen.Network()
        self.node = self.network.add_node(self.node_id, create_object_dictionary())
        self.data_sdo = self.node.sdo[H1F50_PROGRAM_DATA][self.program_number]
        self.ctrl_sdo = self.node.sdo[H1F51_PROGRAM_CTRL][self.program_number]
        self.swid_sdo = self.node.sdo[H1F56_PROGRAM_SWID][self.program_number]
        self.flash_sdo = self.node.sdo[H1F57_FLASH_STATUS][self.program_number]

        self.node.sdo.MAX_RETRIES = sdo_retries
        self.node.sdo.RESPONSE_TIMEOUT = sdo_timeout

    def connect(self):
        emit("status", message=f"Connecting to {self.channel}...")
        try:
            self.network.connect(interface="socketcan", channel=self.channel)
        except Exception as err:
            raise RuntimeError(f"Unable to connect to CAN network on {self.channel}: {err}") from err
        emit("status", message=f"Connected to {self.channel}, node {self.node_id}")

    def disconnect(self):
        try:
            self.network.disconnect()
        except Exception:
            pass

    def enter_pre_operational(self):
        emit("status", message="Entering pre-operational mode")
        self.node.nmt.state = "PRE-OPERATIONAL"

    def _ctrl_program(self, cmd):
        try:
            self.ctrl_sdo.raw = cmd
        except Exception as err:
            raise RuntimeError(f"Unable to write control command 0x{cmd:02x}") from err

    def stop_program(self):
        emit("status", message="Stopping program")
        self._ctrl_program(PROGRAM_CTRL_STOP)

    def start_program(self):
        emit("status", message="Starting program")
        self._ctrl_program(PROGRAM_CTRL_START)

    def clear_program(self):
        emit("status", message="Clearing program")
        self._ctrl_program(PROGRAM_CTRL_CLEAR)

    def zephyr_confirm_program(self):
        emit("status", message="Confirming program")
        self._ctrl_program(PROGRAM_CTRL_ZEPHYR_CONFIRM)

    def swid(self):
        try:
            swid = self.swid_sdo.raw
        except Exception as err:
            raise RuntimeError("Failed to read software identification") from err
        emit("swid", value=f"0x{swid:08x}")
        return swid

    def flash_status(self):
        """Read flash status, returns None on transient SDO error."""
        try:
            return self.flash_sdo.raw
        except Exception:
            return None

    def wait_for_flash_status_ok(self, timeout: float):
        emit("status", message="Waiting for flash status OK")
        end_time = time.time() + timeout
        while True:
            status = self.flash_status()
            if status == 0:
                return 0
            if time.time() > end_time:
                if status is None:
                    raise RuntimeError("Flash status read timed out (SDO errors)")
                return status
            # Don't flood the bus — wait between polls
            time.sleep(0.5)

    def download(self, bin_file: str):
        size = os.path.getsize(bin_file)
        emit("status", message=f"Downloading {os.path.basename(bin_file)} ({size} bytes, "
                                f"{'block' if self.block_transfer else 'segmented'} transfer)")

        infile = open(bin_file, "rb")
        outfile = self.data_sdo.open("wb", buffering=self.download_buffer_size,
                                      size=size, block_transfer=self.block_transfer)
        bytes_sent = 0
        try:
            while True:
                chunk = infile.read(self.download_buffer_size // 2)
                if not chunk:
                    break
                outfile.write(chunk)
                bytes_sent += len(chunk)
                emit("progress", bytes_sent=bytes_sent, bytes_total=size)
        finally:
            infile.close()
            outfile.close()

    def wait_for_bootup(self, timeout: float):
        emit("status", message="Waiting for boot-up message...")
        try:
            self.node.nmt.wait_for_bootup(timeout=timeout)
        except Exception as err:
            raise RuntimeError("Timeout waiting for boot-up message") from err


def flash(args):
    """Full flash sequence: connect, download, start, confirm."""
    flasher = CANopenFlasher(
        channel=args.channel,
        node_id=args.node_id,
        block_transfer=args.block_transfer,
        sdo_timeout=args.sdo_timeout,
        sdo_retries=args.sdo_retries,
    )

    try:
        flasher.connect()

        status = flasher.wait_for_flash_status_ok(args.timeout)
        if status == 0:
            flasher.swid()
        else:
            emit("status", message=f"Flash status 0x{status:02x}, skipping software identification")

        flasher.enter_pre_operational()

        if args.confirm_only:
            flasher.zephyr_confirm_program()
            flasher.disconnect()
            emit("done")
            return

        if not args.bin:
            raise RuntimeError("No binary file specified")

        flasher.stop_program()
        flasher.clear_program()
        flasher.wait_for_flash_status_ok(args.timeout)
        flasher.download(args.bin)

        status = flasher.wait_for_flash_status_ok(args.timeout)
        if status != 0:
            raise RuntimeError(f"Program download failed: flash status 0x{status:02x}")

        flasher.swid()
        flasher.start_program()
        flasher.wait_for_bootup(args.timeout)
        flasher.swid()

        if args.confirm:
            flasher.enter_pre_operational()
            flasher.zephyr_confirm_program()

        flasher.disconnect()
        emit("done")

    except Exception as err:
        emit("error", message=str(err))
        flasher.disconnect()
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="CANopen firmware flasher (DSP 302-3)")
    parser.add_argument("--channel", default="can0", help="CAN interface (default: can0)")
    parser.add_argument("--node-id", type=int, default=12, help="CANopen node ID (default: 12)")
    parser.add_argument("--bin", help="Path to .bin firmware file")
    parser.add_argument("--confirm", action=argparse.BooleanOptionalAction, default=True,
                        help="Confirm after starting (default: yes)")
    parser.add_argument("--confirm-only", action="store_true", default=False,
                        help="Confirm only, no program download")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help=f"Timeout in seconds (default: {DEFAULT_TIMEOUT})")
    parser.add_argument("--block-transfer", action=argparse.BooleanOptionalAction, default=True,
                        help="Use SDO block transfers (default: yes)")
    parser.add_argument("--sdo-timeout", type=float, default=DEFAULT_SDO_TIMEOUT,
                        help=f"SDO response timeout (default: {DEFAULT_SDO_TIMEOUT})")
    parser.add_argument("--sdo-retries", type=int, default=DEFAULT_SDO_RETRIES,
                        help=f"SDO request retries (default: {DEFAULT_SDO_RETRIES})")
    args = parser.parse_args()

    flash(args)


if __name__ == "__main__":
    main()
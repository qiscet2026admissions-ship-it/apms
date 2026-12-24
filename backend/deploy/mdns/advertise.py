"""Publish apms.local on the specified Windows LAN adapters."""

import argparse
import time
from ipaddress import IPv4Address

import ifaddr
from zeroconf import IPVersion, ServiceInfo, Zeroconf


def advertise(addresses):
    publishers = {}
    try:
        while True:
            # An adapter can come up after the service starts or reconnect independently.
            active = addresses.intersection(ip.ip for adapter in ifaddr.get_adapters() for ip in adapter.ips)
            for address in publishers.keys() - active:
                publishers.pop(address).close()
            for address in active - publishers.keys():
                # A shared publisher would return both addresses on each network.
                publisher = Zeroconf(interfaces=[address], ip_version=IPVersion.V4Only)
                publishers[address] = publisher
                publisher.register_service(
                    ServiceInfo(
                        "_http._tcp.local.",
                        "APMS._http._tcp.local.",
                        parsed_addresses=[address],
                        port=80,
                        server="apms.local.",
                    )
                )
            time.sleep(15)
    finally:
        for publisher in publishers.values():
            publisher.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("addresses", nargs="+", type=IPv4Address)
    advertise({str(ip) for ip in parser.parse_args().addresses})

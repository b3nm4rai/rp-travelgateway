# Security and privacy

## Reporting a security issue

Use the repository host's private vulnerability reporting feature if available. If there is no private channel, open a public issue asking the maintainer to establish one. Omit the technical details until you have a private channel. Never send real credentials, keys, live profiles or unredacted diagnostics.

Include the affected release, OS and NetworkManager versions, expected behavior, observed impact and a minimal reproduction on an isolated test network. Use invented device names and synthetic addresses. State whether you observed the issue on hardware or in a simulation.

## What stays on the gateway

| Location | Sensitive contents |
|---|---|
| `/etc/travel-gateway/` | TLS key, session secret, password hash, optional authenticator and recovery material, trusted subnet, VPN profiles, saved devices, preferences and usage |
| `/etc/NetworkManager/system-connections/` | Saved access points, Wi-Fi credentials and network identifiers |
| `/run/`, DHCP leases and system journal | Current routes, client addresses, service events and temporary network state |
| `/var/backups/travel-gateway/` | Private snapshots that can contain credentials and keys, including previous values |

Protect physical access to the Pi, its storage and backups. An encrypted backup also leaves a local unencrypted archive. Store the passphrase separately. See [backup and recovery](docs/guide.md#backup-recovery-and-removal).

The browser stores the theme and named presets locally. The console can display devices, a Wi-Fi QR code and authenticator enrollment material. Treat screenshots, exported presets, downloaded diagnostics, clipboard contents and browser recordings as private. Sign out after use and clear site data on shared devices.

## Outbound connections

| Trigger | Destination and purpose |
|---|---|
| Automatic connectivity checks | The Pi uses uplink DNS and HTTP/HTTPS requests to `connectivitycheck.gstatic.com/generate_204` to distinguish a portal from internet access. These probes run outside the VPN and can consume data. |
| Open portal | The client browser visits `http://neverssl.com/` so the upstream network can redirect it. Complete login only on the provider's page. |
| Network diagnostics | Includes a lookup of `example.org` through the gateway and can repeat connectivity checks. |
| Manual speed test | The Pi contacts `speed.cloudflare.com` and pings `1.1.1.1` on the selected physical uplink. |
| DNS, tethering and VPN | Queries use the selected DNS service. Optional AdGuard presets send queries to that provider. WireGuard contacts the endpoint in your profile. The Pi resolves the endpoint outside the tunnel. |

Remote services can observe the source address and request timing. The Raspberry Pi OS installation and package manager have their own network behavior. The console serves its HTML, scripts and styles locally.

## Before connecting to an unfamiliar network

- Verify the console certificate fingerprint through a trusted channel. Do not expose port 8443 through public port forwarding.
- The default standalone Ethernet policy permits console access from the directly connected IPv4 subnet. [Review the firewall](docs/guide.md#firewall-and-administration) and configure Ethernet WAN **before** plugging into an untrusted jack. Automatic mode can bridge a silent or slow DHCP network.
- A VPN protects selected forwarded traffic. The Pi's own traffic, devices set to Direct, and the interval before automatic VPN activation have different behavior. Review [VPN limitations](docs/guide.md#wireguard-vpn) and verify tunnel loss on a controlled network.
- For a suspected leak, disconnect from the untrusted network, regain trusted local access and replace exposed credentials. Removing a public file cannot recall copies already downloaded.

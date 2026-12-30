# Travel Gateway for Raspberry Pi

Turn a Raspberry Pi into a portable IPv4 router with a private Wi-Fi access point, Ethernet sharing and a local HTTPS console. NetworkManager handles saved Wi-Fi networks, DHCP, DNS and NAT. The gateway adds uplink priorities, firewall controls, optional WireGuard and a mobile-friendly interface.

**4.3.0** · [Install](#install) · [Operator guide](docs/guide.md) · [Recovery](docs/guide.md#backup-recovery-and-removal) · [Security and privacy](SECURITY.md) · [Tests](TESTS.md) · [MIT license](LICENSE)

In the usual setup, a USB Wi-Fi adapter joins the hotel network. The Pi's built-in Wi-Fi serves your devices. You complete any captive portal login in a browser on one of those devices. The Pi does not need a cloud account.

> **Use a dedicated Pi on a trusted wired network for installation.** Setup changes the host firewall, NetworkManager sharing, Ethernet behavior and system services. Keep a local keyboard and display or a tested recovery path available. Never connect the default travel bridge to a public wall jack. Read [Ethernet modes](docs/guide.md#lan-settings-and-automatic-ethernet) first.

## What you need

| Component | Requirements and tested configuration |
|---|---|
| Board and OS | Tested on Raspberry Pi 3 Model B with Raspberry Pi OS (Debian 13, arm64), systemd and NetworkManager 1.52.1. Use a reliable power supply for the board and USB devices. |
| Local network | Setup expects wired `eth0` and uses the built-in `brcmfmac` Wi-Fi adapter for the first access point. Set the Wi-Fi country for your location in Raspberry Pi OS. |
| Internet uplink | For simultaneous Wi-Fi access point and Wi-Fi uplink, use two radios. The tested USB adapter is the TP-Link TL-WN722N **V1** (AR9271, `ath9k_htc`). Other revisions can use different chipsets. [Wired and USB tethering options](docs/guide.md#internet-sources-and-travel-profiles) are also available. |
| Administration | A local user with sudo, an interactive terminal and a browser. Use a trusted wired connection with internet access for OS packages. No Node.js or frontend build is needed on the Pi. |

This is an IPv4 gateway. Travel profiles disable IPv6. The current Wi-Fi controls support open, OWE and personal WPA networks. Enterprise authentication is outside the supported setup. WireGuard is optional and requires your own profile.

## Install

### 1. Prepare the Pi

Start from a clean Raspberry Pi OS installation. Make a private backup before changing networking. Check that the wired network uses a private IPv4 subnet with a prefix of /16 or longer and does not overlap `192.168.253.0/24`. Setup records that wired subnet for trusted administration. Resolve any conflict with other DHCP, firewall or network management services before proceeding.

Run these checks on the Pi. Keep the output private.

```sh
ip -4 addr show dev eth0
ip -4 route
nmcli --version
nmcli device status
systemctl is-active NetworkManager
python3 -c 'import dbus'
sudo nft list ruleset
sudo sshd -T >/dev/null
command -v wpa_cli vcgencmd
```

`prepare.sh` uses nftables, Python D-Bus and the OpenSSH server configuration **before** its package installation step. If these are missing, install the prerequisites from the OS repositories first. On the tested image, use `sudo apt update` followed by `sudo apt install nftables python3-dbus openssh-server wpasupplicant` as needed. Installing OpenSSH may start the SSH service. Review its settings on the trusted LAN. Check that `/etc/nftables.conf` and `/etc/ssh/sshd_config.d/` exist for the backup, and repeat the checks. Use Raspberry Pi OS tools for `vcgencmd`.

### 2. Get the source

Extract the source archive into a new directory on the Pi, or use a clean checkout of the version you reviewed. From a development machine with a committed checkout, you can transfer just the tracked source over trusted SSH. Replace the example login and hostname.

```sh
git archive --format=tar.gz --prefix=travel-gateway/ -o travel-gateway.tar.gz HEAD
scp travel-gateway.tar.gz operator@gateway.local:
```

For that transfer, run `tar -xzf travel-gateway.tar.gz` on the Pi in an empty working directory containing the archive. Enter the extracted folder containing `prepare.sh` and `install.sh`. Keep all subdirectories intact.

### 3. Run setup

```sh
sudo bash prepare.sh
sudo bash install.sh
```

The first script backs up networking under `/var/backups/travel-gateway/`, installs the firewall before enabling Wi-Fi and installs OS packages. Its output can include nearby Wi-Fi networks. The second installs the app under `/opt/travel-gateway/`, creates the service account and TLS certificate, and starts the services. Settings live under `/etc/travel-gateway/`. NetworkManager manages connection profiles.

Record the printed SHA-256 certificate fingerprint privately. Choose **two different passwords** when prompted. The web administrator password takes 12–128 characters. The initial `tg1` access point passphrase takes 8–63 bytes. There are no bundled credentials. If either script fails, keep the wired connection and check [troubleshooting](docs/guide.md#troubleshooting) before retrying.

### 4. Connect and verify

1. Join **tg1** from a phone or laptop. Expect a DHCP address from `192.168.253.100` through `192.168.253.200`, with gateway and DNS at `192.168.253.1` on `br-travel`.
2. Visit [https://192.168.253.1:8443/](https://192.168.253.1:8443/). Compare the self-signed certificate fingerprint with the one from setup before entering the web password. Stop if it differs.
3. In **Uplink → Connect**, choose the free adapter, scan and join the upstream network. Check **Uplink → Priorities** and **Health**. The private AP radio is reserved.
4. If a portal appears, use **Home → Open portal** on the connected device. Complete the provider's login in that browser. Verify DNS and an ordinary HTTPS website from the device with other connections temporarily disabled.
5. Before travelling, verify the management connection, review [firewall access](docs/guide.md#firewall-and-administration), and make a [private backup](docs/guide.md#backup-recovery-and-removal). A working dashboard alone does not establish client forwarding.

## Operation and maintenance

The [operator guide](docs/guide.md) covers [uplink priorities](docs/guide.md#internet-sources-and-travel-profiles), [Wi-Fi and Ethernet](docs/guide.md#lan-settings-and-automatic-ethernet), [device controls](docs/guide.md#device-controls), [WireGuard](docs/guide.md#wireguard-vpn), [two-factor login](docs/guide.md#administrator-security), [Windows SSH helpers](docs/guide.md#optional-windows-ssh-helpers) and [removal](docs/guide.md#backup-recovery-and-removal).

For an update, back up first and use a clean copy of the new source. Run `sudo bash install.sh` from its root on the trusted management path. Existing credentials and NetworkManager profiles are retained. Plan a maintenance reboot to load changes in long-running services. Repeat the client checks above. See the [test record](TESTS.md#hardware-acceptance-record) for hardware checks still outstanding.

## Repository layout

Run `prepare.sh` and `install.sh` from the repository root. Keep the directory structure intact when copying the source to a Pi.

| Directory | Contents |
|---|---|
| [gateway/](gateway/) | Flask console, privileged control service, network management and monitoring |
| [gateway/web/](gateway/web/) | HTML, CSS and JavaScript served by Flask |
| [deploy/](deploy/) | Bridge setup, [network configuration](deploy/network/) and [systemd units](deploy/systemd/) |
| [scripts/](scripts/) | Backup, administrator and removal tools, plus [Windows SSH helpers](scripts/windows/) |
| [tests/](tests/) | Pi integration tests and [browser checks](tests/ui/) |
| [docs/](docs/) | Operator guide and recovery procedures |

See [Contributing](CONTRIBUTING.md) for the architecture and local development workflow. Read [Security and privacy](SECURITY.md) before reporting a problem. This independent project is available under the [MIT License](LICENSE).

Raspberry Pi is a trademark of Raspberry Pi Ltd. This project is not affiliated with or endorsed by Raspberry Pi Ltd.

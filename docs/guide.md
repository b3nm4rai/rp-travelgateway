# Travel Gateway operator guide

Start with [installation and first login](../README.md). See [security and privacy](../SECURITY.md) before sharing any diagnostic information.

[Uplinks](#internet-sources-and-travel-profiles) · [LAN and Ethernet](#lan-settings-and-automatic-ethernet) · [Firewall](#firewall-and-administration) · [Hotel Wi-Fi](#architecture-and-hotel-use) · [Devices](#device-controls) · [VPN](#wireguard-vpn) · [Usage](#trip-data-and-health) · [Admin](#administrator-security) · [Troubleshooting](#troubleshooting) · [Recovery](#backup-recovery-and-removal)

## Internet sources and travel profiles

Use **Uplink → Connect** for scans, hidden SSIDs, saved networks, reconnect preferences and joining an upstream hotspot. Use **Wi-Fi** for your private access point and QR code. **LAN** manages the Ethernet port, subnet, DHCP range and leases.

Open **Uplink → Priorities** to rank up to four interfaces. For a single Wi-Fi uplink, select the USB radio first and leave the other positions empty. The Pi inventories radios at service startup and refreshes the list during operation. Labels include the bus, driver and current Linux interface name. The saved identifier is the permanent MAC, so interface renaming and randomized connection addresses do not change the selection. A missing configured adapter triggers a warning across the signed-in console. Reattach it or change the affected priorities, AP or saved profile. An absent radio is skipped for routing. The next ranked available link can take over.

Both radios are listed. The one serving the private AP is reserved. To rank both radios, first maintain another administration path such as trusted Ethernet, then disable the AP and confirm. Rank the two radios separately and join a network on each under **Connect**. With both ranked, each can keep one auto-join profile and only one route is selected for clients. Keep the integrated AP enabled if it is your only management path.

**Uplink → Health** shows the current path, gateway, DHCP-provided DNS probe, HTTP and HTTPS outcomes, and tunnel state. Under **Priorities**, a preset fills the form. Review the order, click **Test for two minutes** and confirm from a working connection. An unconfirmed change is discarded. Local only disables internet forwarding for travel devices while leaving the Pi online.

| Priority option | How to use it |
|---|---|
| Hotel | Join the hotel SSID under Uplink → Connect. Leave DNS automatic until sign-in succeeds. |
| Wired hotel | First join the Pi’s private AP. Disconnect the travel cable and close all SSH sessions, including any PC tunnel. Apply and confirm Ethernet WAN **before** plugging into an untrusted wall jack. The Ethernet port stays a DHCP client with no SSH or web access. Wi-Fi is the second choice. |
| Mobile | Enable USB tethering on the phone and connect a data cable. NetworkManager must supply an IPv4 default route. Supported device detection includes rndis_host, ipheth and several CDC drivers. The Pi cannot pair a phone or enable tethering on it. Some USB Ethernet devices can report the same drivers. Check the displayed interface. |
| Travel backup | Wi-Fi first, phone second. Enabling this can use cellular data and incur roaming charges. A phone is never chosen for travel forwarding unless included in the list. The Pi’s own software follows its normal host routes and may use a phone connected to NetworkManager independently. |
| VPN after login | Requires an imported profile. Direct traffic is possible while waiting for an internet check. Choose an always-on tunnel or VPN-only device rules when this is unacceptable. |
| Local only | No client forwarding. Keep the LAN for local devices and administration. |

Disconnect public Ethernet before removing the WAN role. The default local Ethernet access rules return when it is removed. With WAN selected, the LAN tab’s cable preferences are overridden. A physical port cannot be a bridge member and an uplink at the same time.

The dispatcher handles link changes. The travel-watch service checks connectivity roughly every 40 seconds. An absent route yields to the next eligible one. If health-based switching is enabled, three failed checks cause failover and two successes allow return to a recovered source. A suspected portal keeps its place so that you can sign in. Existing connections may break when the external IP changes. Background checks can cost data. Recovery retries an inactive, configured radio or bridge after two checks, with a five-minute retry interval. It never reboots the Pi or signs in to a portal. The most recent 40 events are shown in Settings.

**My presets** saves up to 16 profiles in this browser. Download an encrypted file to transfer them between devices. It contains priorities, DNS, recovery and automatic VPN options. It excludes credentials and keys. The browser uses [Web Crypto](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/deriveKey) with a fresh salt and IV, PBKDF2-SHA256 at 600,000 iterations and AES-256-GCM. Import adds new names for review and leaves the active network unchanged.

**DNS** accepts up to three IPv4 addresses. The optional [AdGuard public DNS presets](https://adguard-dns.io/en/public-dns.html) send queries to that provider and offer ad or family filtering. These use ordinary DNS. A VPN uses its own resolvers inside the tunnel. Clients using independent encrypted DNS may ignore DNS filtering. For a hotel portal, try Automatic DNS and close other apps before temporarily disabling the VPN.

## LAN settings and automatic Ethernet

In **Wi-Fi → Wi-Fi access point**, choose enablement, adapter, SSID, 2.4 GHz channel 1/6/11 and a new 8–63 byte WPA passphrase. Leave the password field empty to retain the current one. After a change rejoin and confirm within five minutes. Use trusted Ethernet management before disabling the only AP. To exchange radio roles, disable the AP, confirm, rank the other radio under Uplink → Priorities, join from Uplink → Connect, then enable the AP on the freed radio. One physical adapter cannot be used simultaneously for both jobs. **Share private Wi-Fi** makes a one-minute QR from the password you type over local HTTPS. The Pi does not read the saved passphrase back to the browser or compare it. Check for typos. Treat the image as a password. **Isolate Wi-Fi clients** asks the AP driver to isolate stations. Physical isolation has not been verified. Wired devices and gateway administration remain separate considerations.

Use **Suggest free subnet** to fill a conflict-free /24 from the routes currently known to the Pi. Check reservations and any statically addressed AP first. **Settings → Recovery access point** tests tg1 on the integrated adapter on channel 1, using the existing password and isolation setting. It requires a working admin connection and an available integrated radio. Rejoin and confirm within five minutes. It never opens an unauthenticated rescue network.

The AP profile uses RSN with CCMP. The tested Broadcom adapter advertised both PSK and SAE.

In **Ethernet port**, save the policy for the next physical cable connection or boot. Saving does not interrupt an existing connection.

| Mode | On a new link |
|---|---|
| Automatic (default) | NetworkManager requests an IPv4 lease. Wait 15 seconds by default, configurable from 8 to 90. If no lease arrives, a second DHCP check takes about six seconds. Only a clear no-lease result enables the bridge port. |
| DHCP client only | Keep the port separate and keep trying for DHCP. Use this on an existing LAN if a slow server is possible. |
| Travel LAN | Skip the long wait and perform the short DHCP safety check first. An existing DHCP server keeps the cable out of the bridge. |

The service retains a current Ethernet address on startup, preserves manual addresses and watches carrier changes. A real DHCP connection stays separate from the travel LAN. The host can use its wired default route while travel clients use the selected uplink via rule 10453 and table 4253. The bridge firewall admits only the selected uplink or the VPN. A link loss closes the wired bridge port. The decision is repeated at reconnection. There is no continuous test for new DHCP servers appearing on an already bridged link. A silent or very slow server can be mistaken for an isolated cable. Use DHCP-only before attaching to a shared network. Do not cable the bridge into an untrusted public LAN or a network loop.

For the TL-WR902AC, choose **AP/Rng Ext/Client** on models with that switch, then **Access Point** in Quick Setup. Configure private Wi-Fi and a separate strong administrator password. Disable WPS and DHCP, including any fallback DHCP. Use Smart IP as a client or assign the AP 192.168.253.2/24 outside the lease pool. Connect its Ethernet port only to the Pi. See the [TP-Link AP guide](https://www.tp-link.com/us/support/faq/1503/). You can leave the Pi AP enabled or disable it after confirming access through the external AP.

To check the console certificate from the Pi or a trusted SSH connection, run `sudo openssl x509 -in /etc/travel-gateway/tls.crt -noout -fingerprint -sha256`. New certificates cover the default travel address and loopback. Another IP may cause a name warning. Investigate unexpected changes before entering credentials.

## Firewall and administration

**Firewall** controls HTTPS on TCP 8443. The defaults enable private Wi-Fi, bridged Ethernet and standalone physical Ethernet for clients on each directly connected IPv4 subnet. These are separate switches even though the AP and travel cable share one gateway IP. Each request must arrive through an allowed interface and use the matching Pi address. Wireless uplinks, VPN and IPv6 cannot reach the web console. The local loopback endpoint remains available through an established SSH tunnel. Private Wi-Fi and bridged Ethernet clients share a LAN and can normally communicate with each other.

* Treat a new wired connection as trusted only after you check it. For travel, consider restricting separate Ethernet to **Trusted home subnet only** or **Blocked** before plugging into unfamiliar equipment. Default standalone wired access follows any DHCP lease. Never attach the travel bridge to a public network.
* Limit access by entering up to eight IPv4 addresses or network prefixes, separated by commas or spaces. A blank list admits clients from the selected local subnets. **Use this client IP** uses your current address, which can change when DHCP renews.
* Apply the test, verify from an allowed device and keep the settings within two minutes. If access fails, wait for the trial to expire and refresh. Only confirmed web rules persist in `/etc/travel-gateway/network/web.json`. Separate SSH switches control new connections on the private LAN and trusted home Ethernet. Established SSH sessions are preserved. DHCP and forwarding remain independent. Never rely on an IP address as your only security check.
* The root-owned file `/etc/travel-gateway/trusted-ethernet` records the trusted wired subnet for trusted-only mode and wired SSH. A subnet match cannot prove the identity of the network. The travel bridge is also trusted for SSH. The Wi-Fi uplink is blocked from SSH and administration even when targeting other Pi IPs.
* From trusted SSH, cancel a pending trial with `sudo python3 /opt/travel-gateway/lan.py revert`. To restore web defaults after a confirmed lockout, move `/etc/travel-gateway/network/web.json` aside as root, then run `sudo python3 /opt/travel-gateway/lan.py publish`. Keep the backup private. The [nftables reference](https://manpages.debian.org/trixie/nftables/nft.8.en.html) describes the firewall syntax.

## Architecture and hotel use

```text
Hotel AP → chosen USB or integrated Wi-Fi → NetworkManager on Pi
           → IPv4 masquerade → br-travel → tg1 and optional isolated eth0 → clients
```

NetworkManager owns the Wi-Fi profiles, automatic reconnection, IPv4 sharing, NAT and its private dnsmasq process. There is no separate DHCP daemon. The [NetworkManager connection settings](https://networkmanager.dev/docs/api/latest/nm-settings-nmcli.html) include the DHCP range. IPv6 is disabled on travel profiles. An independent nftables table filters ingress and forwarding before NetworkManager's sharing rules. The web access rules apply independently from the DHCP and NAT service. The SSH server retains its existing authentication settings. Use a hotel wall socket only after confirming Ethernet WAN mode.

* **Uplink → Connect** lists adapters by driver, interface and permanent hardware address. On the tested Pi 3, ath9k_htc identifies the USB stick and brcmfmac the integrated device. Both operate at 2.4 GHz. Scan, select the desired network and check the mode. **Hidden network** accepts a manually entered SSID. Select by SSID and security. NetworkManager may roam between matching BSSIDs.
* Open and OWE require no password. On new joins you can choose the device address, a stable private address per SSID or random addresses. NetworkManager and the driver determine support. Changing addresses can require a new hotel login. Auto-join can expire after 1, 3, 7, 14 or 30 days. The watchdog disables automatic reconnection when it notices expiry. This depends on the system clock and does not disconnect a current session. A boot-time join may occur before the first check. Prefer OWE on a transition network. The OWE selection requests encryption and never automatically falls back to plain open. Use Open explicitly only if you intend an unencrypted connection. WPA2 and mixed personal networks use RSN PSK with optional protected management frames. WPA3 requires SAE and management frame protection. Driver support varies. Enterprise Wi-Fi and binary SSIDs are outside this version.
* Use **Reconnect automatically** on networks you trust. Open and OWE joins default to manual. Password-based joins default to automatic. With a single radio ranked, only one managed profile is preferred at a time. When both are ranked, preference is maintained separately for each. **Disconnect** also stops auto-join. Choose another saved profile to switch. Forget removes that profile. **Reconnect** activates the preferred profile again. During active setup keep the adapter plugged in. Forget public profiles you no longer use to prevent reconnection to other networks with the same name. OWE does not verify hotel identity.
* On the downstream phone or laptop disable other routes temporarily if needed. Open **Home → Open portal** to load an ordinary HTTP page. Finish the hotel's login yourself in that browser. Do not enter portal credentials in Travel Gateway. If the hotel requests a certificate exception, stop and check with hotel staff. The console sends no credentials to a captive portal.
* Association and DHCP are separate from internet checks. While the dashboard is open, it checks an HTTP and certificate-verified HTTPS 204 endpoint through the selected adapter approximately every 30 seconds. Redirects or replacement pages plus failed HTTPS suggest a portal. Filtering the check host can cause false negatives. The dashboard signal is dBm, scans show NetworkManager's percentage.
* **LAN** allows private IPv4 /16 through /29, checks known upstream routes and validates DHCP bounds. If the two networks overlap, choose a different range, for example 192.168.252.1/24 and 192.168.252.100–192.168.252.200. Adjust any static AP address too. Renew clients, reopen the new address on port 8443, sign in and confirm within five minutes. Pre-existing conflicts that block the console may require a local terminal or disconnecting the Wi-Fi adapter.
* **Settings → Network diagnostics** displays, copies or downloads interface state, routes, DNS, HTTP/HTTPS checks, filtered state transitions and firewall/NAT state. Reports contain network identifiers. **Settings** also has an offline travel guide and asks for confirmation before reboot, shutdown or restarting networking. Shut down before removing power. A halted Pi needs a power cycle to start.

## Device controls

**Home → Manage devices** covers leases, recently active clients and saved rules. Add a friendly name, reserve an IPv4 address, pause a client, apply a rate per direction in KB/s or change its routing. Limits drop excess traffic and are approximate. A rate of zero disables the rate cap. Device totals reset on rule or lease membership changes. Use a reserved DHCP lease for consistent download controls. Mobile devices with rotating private addresses can appear under a new identity. Hardware addresses can be imitated. This is a household convenience, not strong client identification.

* **Follow gateway** uses the active VPN when connected and blocks direct fallback while it is enabled.
* **VPN only** blocks direct forwarding and gateway DNS when the tunnel is off.
* **Direct** deliberately excludes that device from VPN protection, including during VPN failure. Gateway DNS still uses the tunnel while enabled. Remove this exception before relying on VPN protection for every device.
* **Pause** blocks routed traffic and gateway DNS for the device. It leaves local administration and other LAN peers available.

Reservations are applied using a [dnsmasq hosts file](https://manpages.debian.org/trixie/dnsmasq-base/dnsmasq.8.en.html). On upgrades, restart the bridge during a maintenance window or reboot to load a newly added hosts-file option. After that, a saved reservation reloads with SIGHUP. Renew the client lease. The Devices page reports readiness.

## WireGuard VPN

VPN is initially off. No subscription, account or remote peer is included. This is a client for travel devices. Complete any captive login first. Then open **VPN**, select a single-peer WireGuard configuration file from your provider, give it a name and import it. Choose **Connect VPN** and verify a recent handshake, increasing counters and normal access on a travel client.

* Use a file up to 10 KB with Interface PrivateKey and Address, Peer PublicKey, Endpoint and AllowedIPs including 0.0.0.0/0. Supply one to three IPv4 DNS servers in the file or the override field. Endpoints can be DNS names or IPv4. Optional preshared key, MTU 1280–1440 (default 1380) and PersistentKeepalive (default 25 seconds) are supported. The tunnel takes the first IPv4 address as a /32. IPv6 entries and fixed listen ports are ignored. Extra peers, scripts, custom tables, split tunnels and IPv6-only profiles are unsupported.
* The kernel interface `tg-vpn` uses policy routing. Rules 10449–10452, marks 4254 and 4256 and routing table 4255 are reserved for WireGuard. The outer traffic uses the uplink table 4253. The [WireGuard routing guide](https://www.wireguard.com/netns/) explains the use of marks. NetworkManager provides the existing LAN NAT. The travel DNS forwarder uses only the configured tunnel resolvers while enabled.
* Enabling the VPN persists across boots and blocks protected forwarded IPv4 traffic from falling back to direct internet, including on tunnel failure. Pi-originated traffic such as endpoint lookup, system services and Wi-Fi probes is outside the tunnel. A green Wi-Fi check measures the hotel uplink. A handshake confirms the peer answered. Neither one proves the provider can reach every destination.
* If sign-in is required again, close sensitive applications before turning the VPN off. Travel devices will then have direct wireless internet access. Sign in, test and turn it on again. If the endpoint changed, toggling the tunnel resolves it again.
* Up to eight profiles can be stored in root-only `/etc/travel-gateway/network/wireguard*.json` files. Disconnect before switching or importing. Turning VPN off clears the automatic VPN option. The app never returns stored keys. Deleting the profile leaves previous backups unchanged. Use only a trusted provider file and verify the HTTPS fingerprint before uploading a key.

## Trip data and health

**Home → Trip data** counts forwarded IPv4 bytes in both directions. Set a reminder in decimal MB or reset the trip. The default reminder does not cut off access. An optional auto-pause checks approximately every five seconds and blocks forwarded traffic at the limit. Expect overshoot. Local administration stays available to resume by raising or disabling the limit or resetting the counter. This estimate excludes Pi traffic, protocol overhead outside the forwarded packets and client-to-client transfers. It can differ from provider billing. Counters are sampled about once per minute in the background and saved about every five minutes. Power loss may lose recent data. **Settings** shows voltage flags, CPU temperature, disk space and the Pi clock. If the Pi clock is wrong after travel, HTTPS checks can fail until time synchronizes.

**Settings → Test speed** measures the physical uplink outside the VPN using Cloudflare, roughly 2.5 MB per attempt and a five-packet ping to 1.1.1.1. It is manual, uses fixed destinations, and may give low results on slow or filtered networks. **Refresh routing** updates DNS, firewall and client rules and resets device counters.

## Administrator security

The Flask/Gunicorn service runs as `travel-web` without sudo. A root service accepts a limited set of operations over a local Unix socket. NetworkManager receives Wi-Fi secrets through D-Bus and stores them in root-only files. Protect the SD card against physical access. The web password is stored as a salted scrypt hash. A loopback SSH tunnel is an administrative exception for local maintenance.

To reset the web password and invalidate existing sessions, run these commands at the Pi console or over a trusted SSH connection.

```sh
sudo python3 /opt/travel-gateway/password.py
sudo systemctl restart travel-gateway
```

Set **Settings → Administrator session → Sign out after** to 5, 15, 30 or 60 minutes. The default is one hour. This is a fixed interval from login and is enforced on the Pi. Changes apply to current and future sessions, so reducing the interval can sign you out immediately. The value persists under /etc/travel-gateway/auth/timeout. **Settings** supports a password change and optional [authenticator codes](https://pyauth.github.io/pyotp/). Enrollment is off by default. Check the Pi clock first. Use the existing administrator password, scan the pairing QR or use the manual key, save the six recovery codes somewhere private and verify a six-digit code. Pairing expires in five minutes. Sign in with a fresh code. Each recovery code works once with the regular password. A lost clock after an offline boot may make recovery codes essential.

From trusted SSH or the Pi console, an administrator locked out of the second factor can move the root-only `/etc/travel-gateway/auth/factor` to a protected location outside the app and restart travel-gateway. Re-enroll and invalidate any old recovery copies. A password reset alone retains the second factor. Protect physical access to the SD card and the backups.

## Optional Windows SSH helpers

Check the host fingerprint on the Pi with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. Verify it on your first interactive SSH connection before using either helper. Both require a known host. Run these commands from the source root. Replace the example hostname, login and key paths with your own.

```powershell
.\scripts\windows\initial-login.ps1 -PiHost gateway.local -UserName operator -PublicKeyFile "$HOME\.ssh\id_ed25519.pub"
.\scripts\windows\Open-Console.ps1 -PiHost gateway.local -UserName operator -IdentityFile "$HOME\.ssh\id_ed25519"
```

The first helper adds an Ed25519 public key using password authentication. It leaves SSH authentication settings unchanged. The second keeps an SSH tunnel open to [the loopback console](https://127.0.0.1:8443/). Close it with Ctrl+C.

## Troubleshooting

```sh
nmcli device status
nmcli -f NAME,DEVICE,AUTOCONNECT connection show
ip -br addr
ip route
sudo iw dev
sudo rfkill
sudo systemctl status NetworkManager travel-guard travel-control travel-gateway travel-ethernet travel-vpn travel-watch
sudo journalctl -b -u travel-ethernet -n 25
bridge link
ip rule
ip route show table 4253
ip route show table 4255  # Only when VPN is active
sudo wg show tg-vpn latest-handshakes
sudo nft list chain inet travel_guard web_access
sudo nft list table bridge travel_ports
sudo journalctl -b -u travel-control -u travel-gateway -n 40
sudo nft list table inet travel_guard
sudo nft list table ip nm-shared-br-travel
sudo cat /var/lib/NetworkManager/dnsmasq-br-travel.leases
getent ahostsv4 example.org
sudo vcgencmd get_throttled
```

DHCP leases can outlive a disconnected client. Home lists associated Wi-Fi stations and recently reachable neighbors. For actual negotiated security replace IFACE with the current adapter name and run `sudo wpa_cli -i IFACE status` and `sudo iw dev IFACE link`. If Wi-Fi is disabled check the regulatory country in Raspberry Pi OS for your location. Do not share full profiles or logs with third parties.

## Backup, recovery and removal

For a complete encrypted snapshot, run `sudo bash /opt/travel-gateway/private-backup.sh create` at a trusted interactive terminal. [GnuPG](https://gnupg.org/documentation/manuals/gnupg/Operational-GPG-Commands.html) prompts for a passphrase. Copy only the .gpg file to external storage. The normal root-only archive remains on the Pi. Use `sudo bash /opt/travel-gateway/private-backup.sh unpack FILE.gpg` to inspect a trusted snapshot in a private recovery directory. This does not overwrite live files. The archive may contain the authenticator seed and recovery hashes. Never share it. Restoring old backups can reactivate old credentials and used codes.

Run `sudo bash /opt/travel-gateway/backup.sh`. It includes Wi-Fi credentials, VPN keys if configured, the admin hash and TLS key. Keep the resulting archive in /var/backups/travel-gateway private and copy it to encrypted offline storage.

For recovery, use a local console or trusted wired management link. Inspect a backup with `sudo tar -tzf ARCHIVE` and extract into an empty root-only directory. Compare files first. Restore only the needed gateway files and Travel profiles, preserving root-only Wi-Fi profile permissions and root:travel-web ownership for web credentials. From the source root, reinstall with `sudo bash install.sh` after restoring the needed profiles and running `sudo nmcli connection reload`. Keep downstream interfaces isolated while restoring.

NetworkManager stores Travel Bridge, Travel AP and saved uplink profiles. Travel DHCP and Travel Ethernet are created on demand. The Ethernet policy lives in /etc/travel-gateway/network/ethernet.json, with automatic mode and 15 seconds as the default. The dispatcher refreshes trusted addresses, the Wi-Fi routing table and DNS servers. The NetworkManager shared dnsmasq snippet uses /run/travel-dns.servers. It affects other shared profiles on this dedicated gateway. Do not run competing sharing services.

To uninstall, first choose DHCP client only and attach a trusted management link. Verify Ethernet is separate from br-travel and you have wired SSH access. Then run `sudo bash /opt/travel-gateway/uninstall.sh --confirm`. It saves a backup, disables Wi-Fi, removes the gateway services, firewall tables, dispatcher hook, travel profiles and web user. It retains an active wired DHCP client profile, OS packages, backups, source folder and independently configured SSH/sudo access.

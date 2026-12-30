# Travel Gateway checks

## Local checks

Run from the repository root with Python 3.11 or newer, Node.js 20 or newer, and Bash. These checks do not need root, a Pi or a live network. The radio simulation supplies synthetic devices and uses an empty D-Bus module if the system binding is absent. It covers renaming, USB removal, reattachment, AP exclusion and route selection.

```sh
python3 -m compileall -q -l gateway tests
python3 -B tests/test-hardware.py
node --check gateway/web/ui.js
node --check gateway/web/extras.js
node --check tests/ui/tabs.cjs
for file in *.sh deploy/*.sh deploy/network/90-travel-gateway scripts/*.sh tests/*.sh
do
  bash -n "$file" || exit 1
done
```

For responsive UI checks, install Microsoft Edge on a development computer and run the following from the repository root. Node and Edge are only used for development.

```sh
cd tests/ui
npm ci
npm test
```

The test serves the files in `gateway/web/` through Playwright request interception. It uses synthetic API responses, blocks unrecognized requests and saves screenshots under `tests/ui/screenshots/`. It checks all seven pages at 320, 375, 800 and 1280 CSS pixels, AP settings, OWE selection, hardware priorities, the missing-radio warning and logout settings. It cannot verify authentication, real network changes or radio compatibility.

## Pi integration tests

Use a staging Pi with the gateway installed. Run from a clean source checkout. Inspect the scripts first. Protect the management path and take a backup before privileged tests. Keep live diagnostics and captures private.

| Command | Scope |
|---|---|
| `sudo python3 -B tests/test-auth.py` | Checks Flask asset delivery, authentication, second factor and session expiry with temporary credentials. |
| `sudo python3 -B tests/test-features.py` | Checks policy validation, failover decisions and gateway features using temporary settings. |
| `sudo python3 -B tests/test-isolation.py` | Creates Linux network namespaces and tests firewall rules, forwarding, DNS and WireGuard behavior. |
| `sudo bash tests/test-reservations.sh` | Checks dnsmasq reservations on an isolated DHCP link. |
| `sudo bash tests/test-ethernet.sh` | Adds a temporary virtual cable to the travel bridge. This can create a lease. |

`tests/test-radio.sh` changes the real Atheros connection and targets a lab SSID named `Test`. Run only with explicit coordination on a controlled network using a separate management path.

## Hardware acceptance record

The original Pi 3 deployment produced the following results through version 4.3.0. Repeat these checks after changes to networking or hardware.

| Check | Observed result and follow-up |
|---|---|
| Radios | Both brcmfmac and USB ath9k_htc were detected. Physical unplug and reattach still need a live test. |
| Open and pure OWE | The AR9271 associated and obtained IPv4 in both modes. Confirm negotiated key management with `sudo wpa_cli -i IFACE status` for each target AP. |
| DHCP, DNS and NAT | A virtual downstream Ethernet client received a lease with the Pi as router and DNS, resolved names and reached a portal redirect. Test physical Ethernet and the external access point separately. |
| Captive portal | HTTP redirected and the console detected the portal. Complete authentication in a downstream browser and verify HTTPS access after login. |
| Access controls | A namespace test denied upstream administration. Repeat from a separate physical upstream device against SSH and HTTPS. |
| Reboot and recovery | Services, private AP and OWE uplink recovered on reboot. Cycling Wi-Fi recovered the saved network. Repeat with a real AP outage. |
| VPN | Isolated WireGuard tests passed. Verify the intended provider, DNS path and loss of tunnel before relying on it. |
| Responsive layout | Headless Edge covered the four sizes listed above. Check touch interaction on a physical phone when available. |

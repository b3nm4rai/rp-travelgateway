# Working on Travel Gateway for Raspberry Pi

Read [README.md](README.md) for setup, the [operator guide](docs/guide.md) for network behavior and [TESTS.md](TESTS.md) for test scope. The repository root is the installation source. Keep `prepare.sh` and `install.sh` here. Update the explicit file lists in `install.sh` when adding runtime modules or assets. Python modules below live in `gateway/` and install directly into `/opt/travel-gateway/`. Maintenance scripts live in `scripts/` and checks in `tests/`.

## Architecture

- `app.py` serves the local Flask UI as `travel-web`. Preserve authentication, session expiry, CSRF and input validation. The privileged helper in `control.py` accepts specific operations over a Unix socket. Validate again at that boundary. Never give the web account sudo or pass arbitrary commands to a shell.
- `gateway/web/` contains the locally served `index.html`, `ui.css`, `ui.js` and `extras.js`. Keep dependencies small enough for a Pi 3. Wi-Fi manages the AP. Uplink manages joins, routing priorities and health. Session duration belongs in Settings.
- `radio.py`, `access.py`, `uplink.py`, `routes.py` and `watch.py` manage hardware and uplinks. Identify radios by permanent address, driver and bus. Interface names may change. Reserve the AP radio and surface missing configured devices.
- NetworkManager owns sharing and connection profiles. See `deploy/bridge.sh`, `lan.py`, `ethernet.py`, the dispatcher and DNS settings in `deploy/network/` and the units in `deploy/systemd/`. Preserve the DHCP safety check before bridging Ethernet.
- `deploy/network/travel.nft`, `webpolicy.py`, `clients.py` and `tunnel.py` enforce access, forwarding and VPN policies. Keep unsolicited upstream traffic blocked. Test DNS and tunnel failure paths. Leave captive portal login to the client browser.

## Change and deployment checks

1. Run the relevant local checks in TESTS.md. Distinguish simulated behavior from observed hardware results. Verify mobile layout after UI changes.
2. Coordinate live changes with the operator. Identify the management connection, take a private backup, and establish an alternate path or tested timed rollback before changing networking. Use an explicit interpreter for rollback files on noexec mounts.
3. Verify management, DHCP, DNS, routes, firewall and client forwarding before cancelling the rollback. Preserve unrelated profiles and desktop settings.
4. Keep credentials, private keys, backups, logs, status captures and device inventories out of Git and test fixtures. Inspect staged changes before committing. Keep working files private and deploy only the tracked tree.

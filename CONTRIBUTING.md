# Contributing

Start with the [installation overview](README.md) and [operator guide](docs/guide.md). Use the [security reporting process](SECURITY.md) for sensitive issues.

## Work locally

1. Make a branch from a clean checkout. Keep private profiles, captures and device inventories outside the checkout.
2. Run the [local checks](TESTS.md#local-checks). Python 3.11+, Node.js 20+ and Bash cover syntax and the simulated radio test. The browser suite uses Microsoft Edge and the npm lockfile under `tests/ui/`.
3. Use synthetic API data in `tests/ui/tabs.cjs` to exercise the UI without a router. The Flask application expects Pi-specific configuration, a Gunicorn socket and the local control service. Run integration tests only on an isolated staging Pi.
4. Include tests and update the documentation for observable behavior changes. For UI work, check the narrow phone layouts as well as desktop.

## Where changes belong

| Area | Source and responsibilities |
|---|---|
| Browser | `gateway/web/` contains the local interface. Wi-Fi controls the access point, Uplink controls internet sources, and Settings controls session duration. |
| Web service | `gateway/app.py` handles HTTPS requests under Gunicorn as `travel-web`. Preserve authentication, expiry, CSRF, origin checks and the asset allowlist. |
| Privileged operations | `gateway/control.py` dispatches specific requests on a Unix socket. Validate again here. Keep the web account unprivileged and use explicit command arguments. |
| Network lifecycle | `radio.py`, `access.py`, `routes.py`, `uplink.py` and `watch.py` in `gateway/` handle devices, policy and recovery. Hardware identity must survive renaming and reattachment. Reserve the AP radio. |
| LAN and policy | `gateway/lan.py` manages timed changes. `gateway/ethernet.py` checks for DHCP before bridging. Files under `deploy/network/` work with `webpolicy.py`, `clients.py` and `tunnel.py` to enforce access and forwarding. |
| Deployment | `prepare.sh` bootstraps the host. `install.sh` copies an explicit file list. Add new runtime files there. Service units live in `deploy/systemd/`. |

## Test network changes safely

Coordinate with the operator. Identify the management connection, take a private backup and arrange a separate management path or tested timed rollback before changing networking. Use an explicit interpreter for rollback files on noexec mounts. Verify management, DHCP, DNS, policy routes, firewall and client forwarding before cancelling the rollback. Include tunnel-loss checks for VPN or DNS changes. Preserve unrelated profiles and desktop settings.

## Send a change

Describe the problem, behavior change, tests run and any remaining hardware checks. Include only synthetic reproductions. Share a sanitized summary of failures in place of raw logs. Review `git diff --cached` and `git diff --cached --check` before committing. Check the author name and email that Git will publish. Contributions use the project's [MIT license](LICENSE).

## Prepare a source release

Review the tracked file list, staged content and any history you intend to publish. Check for personal identifiers as well as keys, passwords, private profiles and archives. Ignore rules do not remove previously tracked data. Build from the reviewed Git tree, never by compressing a development directory or a running installation.

For a committed release, run the following from the root. The tree object contains the source snapshot without commit metadata.

```sh
git archive --format=tar.gz --prefix=travel-gateway/ -o travel-gateway.tar.gz 'HEAD^{tree}'
tar -tzf travel-gateway.tar.gz
sha256sum travel-gateway.tar.gz
```

Extract into an empty directory and rerun the local checks. Verify that the license, documentation, tests, installer and all referenced files are present. Publishing a Git branch also publishes its reachable history. Review that history independently of the archive.

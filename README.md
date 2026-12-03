# Keystone add-on for Home Assistant

A Home Assistant OS add-on repository for [Keystone](https://github.com/seeARMS/keystone),
a free virtual AI Key and AI Port for UniFi Protect.

[![Add this repository to your Home Assistant][repo-badge]][repo-link]

## Install

1. In Home Assistant, go to **Settings → Add-ons → Add-on Store**. Newer versions call
   this section **Apps**. Open the **⋮** menu, choose **Repositories**, and add:

   ```
   https://github.com/kimelzy/keystone-ha-addon
   ```

   Or select the button above.
2. Install **Keystone**, set your UniFi Protect controller's IP on the
   **Configuration** tab, and start it.
3. Adopt the AI Key in **UniFi Protect → UniFi Devices**.

The add-on's [documentation](keystone/DOCS.md) covers requirements, ports and options.

## Add-ons

| Add-on | Architectures | Version |
| --- | --- | --- |
| [Keystone](keystone) | amd64, aarch64 | 0.1.1 |

## Updating Keystone

When Keystone releases a new version, change the image tag in
[`keystone/Dockerfile`](keystone/Dockerfile) and `version` in
[`keystone/config.yaml`](keystone/config.yaml) to match, and add a line to the changelog.
Home Assistant then offers the update.

## License

Apache-2.0, the same as Keystone. Keystone and its icon are by
[seeARMS](https://github.com/seeARMS/keystone). This repository only packages them for
Home Assistant. Keystone is an unofficial project and is not affiliated with Ubiquiti Inc.

[repo-badge]: https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg
[repo-link]: https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fkimelzy%2Fkeystone-ha-addon

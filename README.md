# Stargazer

<img src="stargazer/icons/local.stargazer.Stargazer.svg" width="96" align="right" alt="Stargazer icon">

See which apps on your PC connect where, live. A GNOME app for Linux in the dark
[Aura](https://github.com/daltonmenezes/aura-theme) colors. It never needs root.

> **About this project.** I made Stargazer for fun as a Linux
> version of a network monitor I had on Windows. Simple, just to see what is phoning home for future projects.
>
> This is the first public version (1.0.0). I may update it when a new Ubuntu release breaks something, but there's no schedule.

![Stargazer's Active tab](screenshots/active.png)

![Stargazer's Listening tab](screenshots/listening.png)

## Features

Three tabs:

- **Active:** every open connection, updated every second. You see the app with its icon,
  whether the connection goes out or comes in, the remote host and IP, its country, the port and
  what it's for, the download and upload speed, and how long it has been open. Each app is one
  row; click it to see its connections. On top there's a graph of the whole PC's speed for
  the last minute.
- **Recent:** connections that closed, kept for 5 days, grouped by day and by app. Stargazer
  records only while it's open and **Recording** (top right) is on. Gaps are marked as "Stargazer
  was closed" or "Recording paused".
- **Listening:** ports where an app waits for others to connect. A peach row means other devices
  on your network can try to connect to it; the rest only listen on your own PC.

Also: search, Outgoing/Incoming filter, "Hide local & LAN", sort by any column, and right-click
to copy an IP or hostname or to show only one app.

Country lookup works offline, from a database that comes with Stargazer. It can be updated
from the menu (**Update Country Database**).

## Requirements

- Linux with Python 3, GTK 4.12+ and libadwaita 1.8+ (GNOME 49 or newer), and `ss` (iproute2).
  On Ubuntu and Debian:

  ```sh
  sudo apt install python3-gi python3-gi-cairo gir1.2-adw-1
  ```

## Install

```sh
git clone https://github.com/tothestars1/stargazer.git
cd stargazer
./install.sh
```

The installer adds a `stargazer` command and an app grid entry with the icon. Everything stays
in your home folder. The command points back into this folder, so keep the folder where it is
(after moving it, run `./install.sh` again).

## Uninstall

```sh
./uninstall.sh
```

It removes what the installer added. Your Recent history and settings are kept.

## What it can't see without root

- **Apps run by root** show as "system" (for example the DHCP client, printing and DNS).
- **UDP speed:** Linux counts bytes per connection only for TCP. UDP connections (QUIC, which
  YouTube and many Google sites use, game voice chat, Discord calls) show "—".
- **Very short connections:** Stargazer looks once a second, so a connection that opens and
  closes in between is missed.
- **Hostnames** come from reverse DNS. Some addresses have none, and big clouds answer with
  generic names like `…bc.googleusercontent.com`.
- **The firewall:** a port marked as open to your network may still be blocked by it.

## Privacy

Everything stays on your PC. Stargazer only uses the network for two things: reverse DNS
lookups for hostnames (through your normal DNS server), and the country database download when
you choose **Update Country Database**. It never shows or saves an app's full command line, because
Windows games and launchers running under Wine or Proton can carry login tokens in it.

| What | Where |
|---|---|
| Recent history | `~/.local/share/stargazer/history.db` |
| Downloaded country database | `~/.local/share/stargazer/geo/` |
| Settings | `~/.config/stargazer/settings.json` |

## Tests

```sh
python3 -m unittest discover -s tests -t .
```

The window tests run on a hidden display (`xvfb-run`), so nothing shows on screen.

## Credits

- Code written by [Claude](https://claude.com/claude-code), Anthropic's AI. The ideas, decisions and testing are mine.
- IP to country data by [DB-IP](https://db-ip.com), licensed under
  [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The copy that comes with Stargazer
  is from November 2026.
- Colors from the [Aura theme](https://github.com/daltonmenezes/aura-theme) by Dalton Menezes.
- Built with [GTK 4](https://www.gtk.org/) and [libadwaita](https://gnome.pages.gitlab.gnome.org/libadwaita/).

## License

MIT: free to use, change and share, for anything. See [LICENSE](LICENSE).
The bundled DB-IP country data stays under CC BY 4.0.

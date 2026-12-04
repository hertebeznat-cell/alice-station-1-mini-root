# Station Mini Root — command-line edition

[Русский](README.md) · [Fork releases](https://github.com/SHAREN/alice-station-1-mini-root/releases) · [AI agent instructions](AGENTS.md) · [Upstream](https://github.com/hertebeznat-cell/alice-station-1-mini-root)

Gets ADB root on **Yandex Station Mini 1, YNDX-0004** and installs [Alice Homebrew](https://github.com/hertebeznat-cell/alice-homebrew). This fork adds a separate CLI with direct native WinUSB on Windows; WSL is used for image building, not USB forwarding. A complete installation was verified on one physical Mini 1.

Only the YNDX-0004 model is supported. Use on your own device at your own risk. Rooting disables known firmware update paths. Do not disconnect power or USB during writing and verification.

## Choose your approach

- **AI agent:** give [AGENTS.md](AGENTS.md) to an agent that can run terminal commands on your computer. The agent guides the process, but you still connect the cable and approve relevant system prompts.
- **Do it yourself:** follow the steps below. No programming knowledge is required. The [Russian README](README.md) contains an extended walkthrough and troubleshooting table.

> The changes are in [the upstream CLI/WinUSB pull request](https://github.com/hertebeznat-cell/alice-station-1-mini-root/pull/21). The fork's Windows build is prepared but not publicly released yet. The official upstream release does not contain this CLI. Use a published fork archive when available, or see [source build instructions](docs/BUILD.md).

## Windows: step by step

1. Check the label on the bottom of the speaker: **YNDX-0004**. You need Windows x64, Internet access, a data-capable USB cable and permission to set up WSL/drivers. Close other flashing tools.
2. When available, download the fork's Windows x64 ZIP from Releases → Assets (not the generated Source code ZIP). Extract it. Open the folder containing `StationMiniRootCLI.exe` and `AGENTS.md`.
3. In File Explorer, click the address bar, type `powershell` and press Enter. A terminal opens in the correct folder. Run `./StationMiniRootCLI.exe --version` (or use the PowerShell commands below).
4. Before connecting the speaker to USB, run dependency setup. Type `YES` when prompted. Approve expected Windows driver/WSL setup prompts. If a restart is requested, complete it and repeat setup. No firmware is written at this stage.

```powershell
.\StationMiniRootCLI.exe dependencies install
```

When you see `Native WinUSB: waiting for 1B8E:C003. Connect the speaker now.`, connect the speaker with the USB data cable, without holding buttons. Wait for `All dependencies are ready`. Then run:

```powershell
.\StationMiniRootCLI.exe doctor --json
```

Continue only when `ready` is `true`. `usb_backend` should be `native` on Windows. If setup is incomplete, fix the reported dependency first.

5. Run the following command and confirm with `YES`. If the bootloader is not held already, connect the speaker when the program asks.

```powershell
.\StationMiniRootCLI.exe root install
```

The program automatically makes an 80 MiB system backup, builds and validates an image from it, writes only system, reads all written bytes back and compares SHA-256, reboots, verifies ADB root and installs Homebrew.

**Do not disconnect USB or power, close the terminal or press Ctrl+C during writing and read-back.** A 100% write indicator is not the end of the read-back check. Wait for `Installation complete. Root and Homebrew verified.` and `root-and-homebrew-verified`.

6. Verify root:

```powershell
.\StationMiniRootCLI.exe root verify
```

Look for `uid=0(root)` and `root: true`. Open the Homebrew URL printed by the tool in a browser on the same trusted local network. The panel requires no login; do not expose port 8088 or ADB to the Internet.

7. Back up the entire working directory, normally `%LOCALAPPDATA%\StationMiniRoot\work` (the actual path is shown by doctor). It contains your stock backup, metadata, session.json and private ADB key. Never publish them. Use a separate `--workspace` for each speaker.

## Troubleshooting

- USB capture timeout: before writing, check the data cable, a direct USB port, driver prompts and whether another flashing tool is open. Connect on the waiting message. No usbipd forwarding is needed.
- WSL/dependencies not ready: finish setup and repeat doctor. Do not flash with `ready: false`.
- Unsupported firmware/OTA layout: stop; do not bypass the checks. The build stops before writing.
- Write or read-back error: keep power and USB connected; do not reboot or blindly flash again. Keep the backup, session and log and seek help.
- Written and verified, but ADB root not confirmed: diagnose ADB and use `root verify` with the same workspace, rather than flashing again.
- Root confirmed but Homebrew failed: retry `root install` in the same workspace on the same speaker or use `homebrew update`; the confirmed-root path does not reflash system.

Optional USB-only diagnostic:

```powershell
.\StationMiniRootCLI.exe capture --timeout 120 --hold 30
```

It holds the bootloader temporarily without reading or writing flash, then releases it. Reconnection may be needed on the next waiting message.

## Homebrew maintenance and restoring

On the same rooted speaker with the original workspace:

```powershell
.\StationMiniRootCLI.exe homebrew update
```

This does not rewrite system. To restore the original system, use the same speaker and its original workspace only:

```powershell
.\StationMiniRootCLI.exe root restore
```

Confirm with `YES` and follow the connection prompts. The tool checks the original backup and verifies the full read-back. Keep power and USB connected. Restoring system does not remove Homebrew files in `/data` and is not a factory reset. Hardware restore was not separately tested by this fork.

## Linux (Ubuntu / Debian)

If a compatible CLI binary is available, extract it, open a terminal in its directory and run the commands below. Confirm each modifying command with `YES`, connect the speaker when asked, and proceed to root only if doctor reports ready.

```bash
chmod +x StationMiniRootCLI
./StationMiniRootCLI dependencies install
./StationMiniRootCLI doctor --json
./StationMiniRootCLI root install
./StationMiniRootCLI root verify
```

Linux retains libusb; automatic dependencies target apt-based Ubuntu/Debian. The upstream Linux x86_64 build targets Ubuntu 24.04 (glibc 2.39). This fork's Linux CLI has not undergone a full hardware test. With Ubuntu Live, copy the workspace to persistent storage before shutting down.

## Further reading

- [CLI parameters and JSON output](docs/CLI.md)
- [Source builds](docs/BUILD.md)
- [Method](docs/METHOD.md), [firmware compatibility](docs/FIRMWARE.md), [validation](docs/VALIDATION.md)
- The existing `StationMiniRoot.exe` GUI is retained for compatibility and uses the original libusb transport. Use the CLI for native WinUSB.

Only system is rewritten. Bootloader, boot and nv are not written; Homebrew is installed into `/data`. Known OTA entry points are blocked, so security updates will not install automatically. Unknown layouts stop the build before writing.

## Licenses

The original application is source-available under [proprietary terms](LICENSE), not open source. Redistribution and modified versions require the copyright holder's written permission. Third-party components retain their own licenses ([THIRD_PARTY.md](THIRD_PARTY.md), `licenses/`, `native/upstream/`). Yandex firmware images, personal keys and dumps are not distributed.

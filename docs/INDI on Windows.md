# INDI on Windows: running it in Docker as an alternative to an Alpaca bridge

*Feasibility evaluation, 28 November 2026. Based on documentation and source review. **Nothing here has been tested with astronomy hardware.***

## Verdict

**Feasible, but not yet suitable as the recommended or supported route for Windows users.**

- `indiserver` in a Linux container, with Galileo on Windows connecting to `localhost:7624`, needs no change to Galileo's protocol support.
- USB devices **can** reach the container, but only indirectly, by forwarding them over USB/IP into the Linux virtual machine that Docker Desktop runs. Docker Desktop has no direct USB passthrough.
- The weak points are the USB layer, not INDI: re-attaching after unplugs and reboots, camera firmware loading, and unproven camera reliability.
- For people who want INDI on the same Windows PC, **a WSL 2 Linux distribution without Docker is likely the better choice** (see [Alternatives](#alternatives)).
- ASCOM Remote (Alpaca) should remain the default advice for USB equipment on Windows.

| Equipment | Expected feasibility |
|---|---|
| Network devices (Wi-Fi mounts, network focusers and so on) | Good. No USB forwarding needed |
| USB-serial mounts, focusers, wheels, dew heaters (FTDI, CH341, CP210x, PL2303, CDC-ACM) | Probably good. The kernel has the drivers; port naming needs care |
| ZWO and similar cameras with fixed firmware | Uncertain. Needs a soak test |
| QHY and others that load firmware at plug-in | Poor without extra scripting |
| UVC webcams | Possible in principle, untested |
| Devices with only a Windows driver | Not possible. Keep ASCOM/Alpaca |

## How the pieces fit

```
Windows 11
  Galileo ──TCP 7624──► published container port
  usbipd-win (shares USB devices, TCP 3240)
        │ USB/IP
        ▼
  WSL 2 virtual machine (Docker Desktop backend, Linux kernel)
        └─ container: indiserver + core and third-party drivers
                      /dev/bus/usb, /dev/ttyUSB*, /dev/ttyACM*, /dev/hidraw*
```

Galileo already has its own pure-Python INDI client ([indi_client.py](../galileo/adapters/indi_client.py)), so it needs only a host and port. Images arrive as INDI BLOBs over that TCP connection, so no shared folder is needed.

## USB access

### What is available

[usbipd-win](https://github.com/dorssel/usbipd-win) is the Windows side. It needs Windows 10 or later (x64 or ARM64) and installs with `winget install usbipd`.

```powershell
usbipd list
usbipd bind --busid 2-3          # once per device, as Administrator; survives reboots
usbipd attach --wsl --busid 2-3  # no admin needed; does NOT survive reboots or replugs
```

There are two ways to get the device from there into a container.

1. **Attach to WSL.** All WSL 2 distributions share one kernel, so a device attached this way should be visible to Docker's containers. This relies on community reports ([example](https://gist.github.com/moritz-meier/dfe6b8169e63770b430377ff1e3c8584)), not official documentation. usbipd may also need an ordinary WSL distribution installed and running; Docker Desktop's own internal distribution may not be enough.
2. **Attach from inside Docker's VM.** [Docker's USB/IP page](https://docs.docker.com/desktop/features/usbip/) describes running a privileged container with `--pid=host`, entering the VM with `nsenter -t 1 -m`, and running `usbip attach -r host.docker.internal`. That container must keep running. Docker's example uses a demonstration USB/IP server, not usbipd-win, and says it "can't guarantee every possible USB device works".

Route 1 is simpler. Neither has been verified here.

### Kernel support

Microsoft's [WSL kernel configuration](https://github.com/microsoft/WSL2-Linux-Kernel/blob/linux-msft-wsl-6.18.y/arch/x86/configs/config-wsl) (6.18 branch) includes the USB/IP client, FTDI, CH341, CP210x, PL2303, CDC-ACM, HIDRAW and UVC. Most are loadable modules, so check they load on first attach. No custom kernel should be needed. The USB/IP controller has 8 ports per bus speed, enough for a typical rig.

### Problems to solve

**1. Attachment does not persist.** A reboot, unplug, power cycle or device reset detaches the device. `usbipd attach --wsl --auto-attach --busid <id>` re-attaches, but it is a process that must be left running for each device. An unattended observatory needs a startup task that starts these, then Docker, then the container. Bus IDs follow the physical port, so moving a cable breaks the setup.

**2. No udev in the container.** On a normal Linux system, udev rules prepare devices as they appear. In a container they do not run.

- ZWO's [rules file](https://github.com/indilib/indi-3rdparty/blob/master/libasi/99-asi.rules) raises `usbfs_memory_mb` to 1024 and sets permissions. The container start script must do this itself (it needs a privileged container), or large frames are likely to fail.
- QHY's [rules file](https://github.com/indilib/indi-3rdparty/blob/master/libqhy/85-qhyccd.rules) runs `fxload` to upload firmware. The camera then reappears as a new USB device with a different ID, which Windows and usbipd see as a different device. It must be bound once under both identities, attached twice on each power-up, and the upload must be triggered by script.
- Stable names such as `/dev/serial/by-id/...` are not available, so a mount may be `/dev/ttyUSB0` one night and `ttyUSB1` the next.

**3. Devices that appear after the container starts.** `--device` maps only what exists at start. To cope with re-attachment, run `--privileged -v /dev:/dev` (or use device cgroup rules). This gives the container full control of the Docker VM.

**4. Camera data reliability.** USB/IP adds latency to every transfer. [usbipd-win issue #581](https://github.com/dorssel/usbipd-win/issues/581), still open, reports a camera whose bulk transfers failed after the first one. It was not an astronomy camera, and I found one [forum report](https://indilib.org/forum/general/14409-instructions-to-run-kstars-ekos-indi-under-windows-wsl.html) of a ZWO ASI178MM taking a test frame through WSL. Neither says anything about all-night reliability or large USB 3 sensors. **This is the largest unknown.**

**5. Exclusive use.** While attached to Linux, a device is unavailable to Windows programs (vendor tools, ASCOM drivers, SharpCap).

## Container

I did not find an official INDI image, and INDI's [download page](https://indilib.org/download.html) mentions neither Windows nor Docker. The community images found are old or bundle much more than a server, so Galileo would need its own.

An untested outline:

```dockerfile
FROM ubuntu:24.04
RUN apt-get update && apt-get install -y software-properties-common usbutils \
 && add-apt-repository -y ppa:mutlaqja/ppa \
 && apt-get update && apt-get install -y indi-full
EXPOSE 7624
CMD ["indiserver", "-v", "indi_simulator_telescope", "indi_simulator_ccd"]
```

```powershell
docker build -t galileo-indi .
docker run -d --name indi --restart unless-stopped --privileged -v /dev:/dev -p 127.0.0.1:7624:7624 galileo-indi
```

Then set each device in Galileo to **INDI**, host `localhost`, port `7624`.

- Third-party drivers (ZWO, QHY and others) are separate packages; confirm the ones needed are installed.
- INDI has no authentication. Keep the `127.0.0.1:` prefix unless another computer must connect.
- Choosing drivers means editing the command. Running [INDI Web Manager](https://github.com/knro/indiwebmanager) in the container would give a web page for it. Galileo's INDI server plugin does not support Windows.

## Operating concerns

- Docker Desktop is [free](https://docs.docker.com/subscription/desktop-license/) for personal use, education, non-commercial open source and small businesses (under 250 employees and under US$10 million revenue). Others pay.
- Docker Desktop normally starts after a user signs in, which matters for a remote observatory that reboots.
- Windows sleep, USB selective suspend and Docker's resource saver should be turned off for imaging.
- The WSL 2 VM takes memory from the imaging PC.
- PHD2 must be able to reach the same camera and mount. If they belong to the container, PHD2 has to use them through INDI; confirm the Windows build of PHD2 can.
- Setup involves virtualisation, WSL, Docker, usbipd, an elevated prompt and firewall rules. Troubleshooting needs Linux knowledge. This is a high bar compared with installing ASCOM Remote.

## Alternatives

| Option | For | Against |
|---|---|---|
| **ASCOM Remote (current advice)** | Uses vendor Windows drivers; no USB forwarding | Depends on ASCOM drivers and their Alpaca coverage |
| **WSL 2 Ubuntu with INDI, no Docker** ([setup](#setting-up-indi-in-wsl-2-without-docker)) | Same usbipd mechanism, but systemd and udev can run, so firmware rules and stable names should work; no Docker licence | Still depends on usbipd; WSL must be kept running |
| **Raspberry Pi or Linux mini PC at the mount** | Native USB, the standard INDI setup, most reliable | Extra hardware |
| **Linux VM with USB passthrough (VirtualBox, VMware)** | Full Linux with udev | Heavier; USB 3 camera passthrough has its own problems |

Docker's usual advantage, a reproducible install, is mostly lost here because the hard part (USB) is configured on the Windows host.

## Suggested test plan

Stop at the first failure that cannot be worked around.

1. **Protocol only.** Run the container with simulator drivers; connect Galileo and take frames. Expected to pass.
2. **One serial device.** Forward a mount or focuser; connect, move, unplug, replug and reboot.
3. **One camera.** Several hundred full-resolution frames, with downloads timed against native Windows.
4. **Whole rig.** Camera, guide camera with PHD2, mount, focuser and wheel for at least one full night's duration.
5. **Recovery.** Cold boot to a connected rig with no manual steps.

Run steps 2 to 5 in plain WSL 2 as well, so Docker's contribution can be judged.

## Recommendation

1. Do not advertise or support Docker INDI on Windows yet.
2. If there is demand, spend a short spike on test steps 1 to 3 with real hardware.
3. If they pass, document **WSL 2 without Docker** first, as an advanced option. Package a Docker image only if users ask for it.
4. Keep ASCOM Remote and a Raspberry Pi as the documented routes.

## Setting up INDI in WSL 2 without Docker

> **Untested.** These steps are assembled from the documentation linked below and have not been run end to end or with hardware. USB forwarding has the same persistence and camera reliability limits described above.

### You need

- Windows 11 on x64 or ARM64 (INDI package availability on ARM64 was not checked).
- A current WSL. [Mirrored networking](https://learn.microsoft.com/en-us/windows/wsl/networking), if wanted for step 8, needs Windows 11 22H2 or later.
- Administrator rights for installing and for sharing each USB device.

Commands marked **PowerShell** run on Windows; those marked **Ubuntu** run in the WSL terminal.

### 1. Install Ubuntu

**PowerShell** (as Administrator):

```powershell
wsl --update
wsl --install -d Ubuntu-24.04
```

Restart if asked, then create the Linux user when Ubuntu first opens.

### 2. Turn on systemd

systemd runs both udev (device rules) and the INDI service.

**Ubuntu:** open `/etc/wsl.conf` with `sudo nano /etc/wsl.conf` and make sure it contains the following, keeping anything else already there:

```ini
[boot]
systemd=true
```

**PowerShell:** `wsl --shutdown`, then reopen Ubuntu. Check with `systemctl status` ([Microsoft's instructions](https://learn.microsoft.com/en-us/windows/wsl/systemd)).

### 3. Install INDI

**Ubuntu**, using the [INDI package archive](https://indilib.org/download/ubuntu.html):

```bash
sudo apt-add-repository ppa:mutlaqja/ppa
sudo apt-get update
sudo apt-get install indi-full gsc usbutils
sudo usermod -aG dialout,plugdev $USER
```

`indi-full` includes the third-party drivers on Ubuntu 22.04 to 24.04. On 26.04 or later, install `indi-3rdparty-drivers` instead. Close and reopen Ubuntu so the group change applies.

Install INDI **before** attaching devices: udev rules must be in place when a device appears ([usbipd-win's WSL notes](https://github.com/dorssel/usbipd-win/wiki/WSL-support)). If a device is already attached, detach it and attach it again.

### 4. Share and attach the USB devices

**PowerShell** (as Administrator):

```powershell
winget install --interactive --exact dorssel.usbipd-win
```

Open a new Administrator PowerShell, plug in and power the equipment, then:

```powershell
usbipd list                  # note the BUSID of each astronomy device
usbipd bind --busid 2-3      # repeat for each; remembered across reboots
```

Then, with an Ubuntu window open (no Administrator needed):

```powershell
usbipd attach --wsl --busid 2-3
```

**Ubuntu**, check what arrived:

```bash
lsusb
ls -l /dev/serial/by-id/ /dev/ttyUSB* /dev/ttyACM*
cat /sys/module/usbcore/parameters/usbfs_memory_mb   # ZWO cameras: expect 1024
```

- Use the `/dev/serial/by-id/` name for a serial mount or focuser if one is listed, so the port does not change between sessions.
- If a CH340/CH341 serial adapter appears and then vanishes, check whether `brltty` is installed; it is known to claim these adapters on Ubuntu. Remove it with `sudo apt-get remove brltty`.
- A QHY camera that loads firmware will reappear under a new USB ID. Run `usbipd list` again and bind the new identity as well.
- If a USB device does not respond to udev rules, try `sudo udevadm control --reload`, then re-attach it.

### 5. Run INDI as a service

First try it by hand, naming the drivers you need:

```bash
indiserver -v indi_asi_ccd indi_asi_wheel indi_eqmod_telescope
```

Stop it with Ctrl+C. To start it automatically (**Ubuntu**; change the driver list to match):

```bash
sudo tee /etc/systemd/system/indiserver.service > /dev/null <<EOF
[Unit]
Description=INDI server
After=network.target

[Service]
User=$USER
ExecStart=/usr/bin/indiserver -v indi_asi_ccd indi_asi_wheel indi_eqmod_telescope
Restart=on-failure

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now indiserver
journalctl -u indiserver -f      # watch the log
```

To test without hardware, use `indi_simulator_telescope indi_simulator_ccd` as the driver list.

### 6. Connect Galileo

Under Equipment, set each device's protocol to **INDI**, host `localhost`, port `7624`. In WSL's default networking mode, Windows programs [reach WSL servers on `localhost`](https://learn.microsoft.com/en-us/windows/wsl/networking). For a serial device, set its port in the INDI driver to the path found in step 4.

### 7. Keep it running and start it after a reboot

WSL shuts down idle distributions, and [systemd services do not keep one alive](https://learn.microsoft.com/en-us/windows/wsl/systemd). A Windows process must hold it open, and each USB device needs its own auto-attach process.

Save this as `Start-Indi.ps1`, with your own bus IDs:

```powershell
$busIds = '2-3', '2-4'

# Hold the distribution open (this also starts the indiserver service)
Start-Process wsl.exe -WindowStyle Hidden -ArgumentList '-d Ubuntu-24.04 --exec sleep infinity'
Start-Sleep -Seconds 10

# One watcher per device; re-attaches after a replug or reset
foreach ($id in $busIds) {
    Start-Process usbipd.exe -WindowStyle Hidden -ArgumentList "attach --wsl --auto-attach --busid $id"
}
```

In Task Scheduler, create a task that runs at log on:

- Program: `powershell.exe`
- Arguments: `-ExecutionPolicy Bypass -File C:\path\to\Start-Indi.ps1`

In the task's settings, turn off the option that stops it after a time limit. An unattended PC also needs automatic sign-in or another way to run this after a restart. Check after a cold boot that the processes stay running and the devices reappear.

WSL also has [idle timeout settings](https://learn.microsoft.com/en-us/windows/wsl/wsl-config) (`instanceIdleTimeout`, `vmIdleTimeout`) in `%UserProfile%\.wslconfig`. That file applies to all of WSL, including Docker Desktop.

### 8. Optional: access from other computers

Not needed when Galileo runs on the same PC. INDI has no authentication, so do this only on a trusted network. On Windows 11 22H2 or later, set `networkingMode=mirrored` under `[wsl2]` in `%UserProfile%\.wslconfig`, run `wsl --shutdown`, and allow inbound TCP 7624 through the Hyper-V firewall as described in [Microsoft's networking page](https://learn.microsoft.com/en-us/windows/wsl/networking).

### Giving a device back to Windows

```powershell
usbipd detach --busid 2-3    # stop its auto-attach process first
usbipd unbind --busid 2-3    # Administrator; stops sharing it altogether
```

## Confidence and gaps

- **Checked against primary sources:** kernel driver options, the ZWO and QHY udev rules, usbipd's `--auto-attach` option, usbipd attach and bind behaviour, Docker's USB/IP procedure, Docker's licence terms.
- **Inferred, not tested:** everything about udev behaviour in containers, container visibility of WSL-attached devices on current versions, port naming, and the Dockerfile and commands above.
- **Not checked:** the kernel actually running on any particular PC, PHD2's INDI support on Windows, per-vendor driver behaviour over USB/IP, and Windows on ARM.

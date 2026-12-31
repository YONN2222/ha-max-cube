<div align="center">

  <img src="custom_components/max_cube_local/brand/icon@2x.png" alt="MAX! Cube Local" width="128" />

  <h1>MAX! Cube Local</h1>

  <p><strong>Home Assistant for your eQ-3 MAX! thermostats, without locking out the MAX! app.</strong></p>

  <p>
    <img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/Home%20Assistant-41BDF5?style=for-the-badge&logo=homeassistant&logoColor=white" alt="Home Assistant" />
    <img src="https://img.shields.io/badge/HACS-Custom-41BDF5?style=for-the-badge" alt="HACS" />
    <img src="https://img.shields.io/badge/MIT-blue?style=for-the-badge" alt="License" />
  </p>
</div>

<br />

> MAX! Cube Local is a small, open-source Home Assistant integration for the eQ-3 MAX! Cube. It talks to the Cube over your local network, no cloud, no account, and you decide whether the official MAX! app keeps working next to it.

## 1. Overview

The MAX! Cube only talks to one client at a time. An integration that keeps its connection open blocks the MAX! app for as long as Home Assistant runs. So you can choose between two modes:

| Mode | How it works | New values | MAX! app |
|------|--------------|------------|----------|
| App mode (default) | connects, reads everything, hangs up | every 5 minutes, can be changed | keeps working |
| Live mode | one open connection, small questions | every 30 seconds | only after pressing **Free for the MAX! app**, for 10 minutes |

On every new connection the Cube sends everything it knows about all devices, and many users report that a Cube that gets connected to all the time crashes, or forgets its rooms and devices. That is why the app mode waits so long between two polls. In live mode the Cube only sends the live values and the settings of one device per poll. Nobody outside eQ-3 knows the exact cause, so neither mode is a guarantee.

The button also works in app mode, it then pauses the polls. When the app is connected during a poll, the last values stay visible. When the Cube stops answering, it is left alone for longer and longer, up to 15 minutes.

## 2. Features

- **App mode and live mode**: keep the MAX! app usable, or get new values every 30 seconds.
- **Radiator thermostats, wall thermostats, window contacts and Eco buttons**: every device type the Cube knows.
- **Real climate entities**: set the temperature, switch between auto, heat and off, use the eco, comfort and boost presets.
- **Vacation mode**: hold a temperature until a date and time with the `max_cube_local.set_vacation` action. The thermostat then shows the `away` preset and the end as an attribute.
- **Weekly programs**: the program of every thermostat is an attribute of its climate entity, and the `max_cube_local.set_week_program` action rewrites one or more days.
- **Temperature settings**: comfort, eco, minimum and maximum temperature are number entities.
- **Plug adapters**: the radiator plug adapter gets an on/off switch.
- **Buttons**: restart the Cube, or leave it free for the MAX! app for 10 minutes.
- **Notices lost devices**: a sensor counts the paired devices. Devices that are no longer paired become unavailable, and their last settings are kept in `max_cube_state.json.before_loss` in your config folder.
- **Repairs a lost device list**: when the Cube forgets only the names and rooms, the saved list is written back.
- **Extra sensors**: valve position, battery, link problems, and diagnostics for the Cube itself (firmware, radio duty cycle).
- **Set up in the UI**: enter the IP address of your Cube, or let Home Assistant try to find it.
- **Careful with your Cube**: it never pairs or unpairs a device, and it only writes rooms to repair a lost list.
- **Local only**: no cloud, no tracking, no data leaves your network.
- **German and English** translations.

## 3. Installation

**With HACS**

[![Open your Home Assistant instance and open this repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=YONN2222&repository=ha-max-cube&category=integration)

Or add it by hand: HACS, three dot menu, **Custom repositories**, paste `https://github.com/YONN2222/ha-max-cube`, category **Integration**. Download it and restart Home Assistant.

**Manually**

Copy `custom_components/max_cube_local` into the `custom_components` folder of your Home Assistant config and restart.

## 4. Usage

1. Close the MAX! app for a moment.
2. In Home Assistant go to **Settings, Devices & services, Add integration** and search for **MAX! Cube Local**.
3. Pick the Cube it found, or type its IP address.
4. Your thermostats show up as devices, sorted into the rooms from the MAX! app.

Under the integration's **Configure** button you can turn on the live mode, or change the update interval of the app mode. The default is 300 seconds, the minimum is 60.

**Using the MAX! app**

In live mode press **Free for the MAX! app** first. The Cube is then free for 10 minutes, and Home Assistant connects again by itself. During that time it shows the last values and cannot change anything.

**When the Cube forgot its devices**

The sensor **Paired devices** drops and the devices become unavailable. No program can restore the pairing over the network as far as we know, so every device has to be paired again: start pairing in the MAX! app, then hold the boost button of the thermostat for more than 3 seconds. The settings from before are in `max_cube_state.json.before_loss`.

**Updating from 1.0**

The app mode polls every 5 minutes instead of every 15 seconds. Shorter intervals than 60 seconds are raised to 60.

## 5. Development

```bash
git clone https://github.com/YONN2222/ha-max-cube.git
cd ha-max-cube
python3.14 -m venv .venv && source .venv/bin/activate
pip install pytest pytest-asyncio ruff pytest-homeassistant-custom-component
pip install habluetooth -c "$(python -c 'import homeassistant; print(homeassistant.__path__[0])')/package_constraints.txt"
pytest
ruff check .
```

<details>
<summary><h2 style="display:inline;">6. Technical details</h2></summary>

### Tech Stack

| Component   | Stack                                                                    |
|-------------|--------------------------------------------------------------------------|
| Integration | Python, Home Assistant custom integration, `DataUpdateCoordinator`       |
| Cube client | `asyncio` TCP client, one connection per call, or one that stays       |
| Discovery   | UDP broadcast on port 23272                                              |
| Tests       | pytest with a fake Cube server, `pytest-homeassistant-custom-component`  |

### Repository Structure

```text
ha-max-cube/
├── custom_components/max_cube_local/
│   ├── client/
│   │   ├── client.py        # async Cube client, short or open connection
│   │   ├── protocol.py      # parses H, M, C, L and S messages, builds commands
│   │   ├── discovery.py     # finds Cubes on the network
│   │   └── models.py        # devices, rooms and the Cube state
│   ├── config_flow.py       # setup, reconfigure and options
│   ├── coordinator.py       # polling and sending commands
│   ├── recorder.py          # event log and the last known state as files
│   ├── entity.py            # shared entity base classes
│   ├── climate.py           # thermostats, vacation and weekly program actions
│   ├── number.py            # comfort, eco, minimum and maximum temperature
│   ├── switch.py            # on/off switch for plug adapters
│   ├── button.py            # restart the Cube, free it for the MAX! app
│   ├── sensor.py            # valve position, temperature, Cube diagnostics
│   ├── binary_sensor.py     # battery, link, window, Eco button
│   └── diagnostics.py       # downloadable diagnostics with private values hidden
└── tests/                   # includes a fake Cube for the client tests
```

</details>

### Note

- Radiator thermostats only report their measured temperature when the valve moves, so that value can be a while old. That is how the hardware works, not something this integration can change. Wall thermostats report regularly.
- The Cube is allowed to send only a limited number of radio commands per hour. If it refuses a command, Home Assistant shows an error instead of pretending it worked.
- In live mode the Cube only reports its radio duty cycle and free command slots on connecting and after a command. After an hour without news both sensors are unknown.
- Rooms and pairing stay in the MAX! app.
- Two files in your config folder belong to the integration: `max_cube_state.json` with the last known settings, and `max_cube_log.jsonl` with connection problems, commands and restarts. Both contain the serial numbers of your devices.
- A new weekly program or new temperature settings travel over radio, so a thermostat can take a few minutes to show them.

## About

MAX! Cube Local is written by [YONN2222](https://github.com/YONN2222) as a free, open-source project. It is not affiliated with eQ-3 or ELV.

---

<div align="center">
  <sub>Licensed under <a href="LICENSE">MIT</a>.</sub>
</div>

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

> MAX! Cube Local is a small, open-source Home Assistant integration for the eQ-3 MAX! Cube. It talks to the Cube over your local network, no cloud, no account, and the official MAX! app keeps working next to it.

## 1. Overview

The MAX! Cube only talks to one client at a time. An integration that keeps its connection open blocks the MAX! app for as long as Home Assistant runs.

This integration takes a different route: it connects, asks for the current state, and disconnects again, by default every 15 seconds. Between two polls the Cube is free, so the app can still connect. Changes made by hand on a thermostat reach Home Assistant with the next poll, plus the time the Cube needs to hear about it over radio.

## 2. Features

- **Radiator thermostats, wall thermostats, window contacts and Eco buttons**: every device type the Cube knows.
- **Real climate entities**: set the temperature, switch between auto, heat and off, use the eco, comfort and boost presets.
- **Vacation mode**: hold a temperature until a date and time with the `max_cube_local.set_vacation` action. The thermostat then shows the `away` preset and the end as an attribute.
- **Weekly programs**: the program of every thermostat is an attribute of its climate entity, and the `max_cube_local.set_week_program` action rewrites one or more days.
- **Temperature settings**: comfort, eco, minimum and maximum temperature are number entities.
- **Plug adapters**: the radiator plug adapter gets an on/off switch.
- **Restart button**: reboots the Cube from Home Assistant.
- **Extra sensors**: valve position, battery, link problems, and diagnostics for the Cube itself (firmware, radio duty cycle).
- **Short connections only**: the MAX! app keeps working.
- **Set up in the UI**: enter the IP address of your Cube, or let Home Assistant try to find it.
- **Careful with your Cube**: it never touches rooms or pairing, and it never unpairs a device.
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

You can change the update interval under the integration's **Configure** button. The default is 15 seconds, the minimum is 5.

## 5. Development

```bash
git clone https://github.com/YONN2222/ha-max-cube.git
cd ha-max-cube
python3 -m venv .venv && source .venv/bin/activate
pip install pytest pytest-asyncio ruff pytest-homeassistant-custom-component
pytest
ruff check .
```

<details>
<summary><h2 style="display:inline;">6. Technical details</h2></summary>

### Tech Stack

| Component   | Stack                                                                    |
|-------------|--------------------------------------------------------------------------|
| Integration | Python, Home Assistant custom integration, `DataUpdateCoordinator`       |
| Cube client | `asyncio` TCP client, one short connection per update or command         |
| Discovery   | UDP broadcast on port 23272                                              |
| Tests       | pytest with a fake Cube server, `pytest-homeassistant-custom-component`  |

### Repository Structure

```text
ha-max-cube/
├── custom_components/max_cube_local/
│   ├── client/
│   │   ├── client.py        # async Cube client, short connections, retries
│   │   ├── protocol.py      # parses H, M, C, L and S messages, builds commands
│   │   ├── discovery.py     # finds Cubes on the network
│   │   └── models.py        # devices, rooms and the Cube state
│   ├── config_flow.py       # setup, reconfigure and options
│   ├── coordinator.py       # polling and sending commands
│   ├── entity.py            # shared entity base classes
│   ├── climate.py           # thermostats, vacation and weekly program actions
│   ├── number.py            # comfort, eco, minimum and maximum temperature
│   ├── switch.py            # on/off switch for plug adapters
│   ├── button.py            # restart button for the Cube
│   ├── sensor.py            # valve position, temperature, Cube diagnostics
│   ├── binary_sensor.py     # battery, link, window, Eco button
│   └── diagnostics.py       # downloadable diagnostics with private values hidden
└── tests/                   # includes a fake Cube for the client tests
```

</details>

### Note

- Radiator thermostats only report their measured temperature when the valve moves, so that value can be a while old. That is how the hardware works, not something this integration can change. Wall thermostats report regularly.
- The Cube is allowed to send only a limited number of radio commands per hour. If it refuses a command, Home Assistant shows an error instead of pretending it worked.
- If the MAX! app happens to be connected at the exact moment of a poll, the thermostats are briefly unavailable and come back on the next poll.
- Rooms and pairing stay in the MAX! app.
- A new weekly program or new temperature settings travel over radio, so a thermostat can take a few minutes to show them.

## About

MAX! Cube Local is written by [YONN2222](https://github.com/YONN2222) as a free, open-source project. It is not affiliated with eQ-3 or ELV.

---

<div align="center">
  <sub>Licensed under <a href="LICENSE">MIT</a>.</sub>
</div>

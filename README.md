# chimera-commandersk

Chimera plugin for the Control Techniques (Emerson) Commander SK drive, over
Modbus/TCP through its SM-Ethernet module. `CSKFan` runs a fan motor from the
drive.

This is a plugin for the [Chimera observatory control system](https://github.com/astroufsc/chimera).

![Commander SK](docs/controller.jpg)

## Installation

```bash
pip install -U git+https://github.com/astroufsc/chimera-commandersk.git
```

## Configuration Example

```yaml
fans:
  - name: domefan
    type: CSKFan
    sk_host: 192.168.1.30   # required (or device:)
    sk_port: 502
    unit_id: 0              # Modbus unit id (default 0, as pymodbus 1.x sent)
    preset_speed: 10        # Pr 01.21 written at start, in 0.1 Hz
```

At start `CSKFan` reads the drive's basic parameters (Pr 00.01 to 00.42),
logs a warning naming any that differ from the config (`min_speed`,
`max_speed`, `acc_rate`, ...; register values, defaults are the installed
ones), and puts the drive under control-word command from preset 1. It never
writes the basic parameters. If the drive does not answer at start, the
error is logged and the next command retries.

`switch_on()` runs forward (control word 131) or in reverse (137), following
`set_direction()`; `switch_off()` stops (129). `get_rotation()` reads the
output frequency (Pr 05.01) in Hz, negative in reverse, and
`is_switched_on()` is true while it is not zero. `set_rotation(hz)` writes
preset 1 in Hz, within `get_range()` (`min_speed` to `max_speed`, 0 to
60 Hz by default). The drive holds frequencies in 0.1 Hz: 30 Hz is written
as 300.

Two `CSKFan` with the same `sk_host` drive the same motor.

### Drive maintenance

Without chimera:

```bash
python -m chimera_commandersk.instruments.skdrv 192.168.1.30 check
python -m chimera_commandersk.instruments.skdrv 192.168.1.30 rotation
```

Commands: `check`, `rotation`, `forward`, `stop`, `reverse`, `setup`, `ip`,
`model`, `save` (saves the parameters and resets the drive), `reset`.

## Tested Hardware

The Python 2 version ran on a Commander SK SKBD200110 (version 01.09.00) with
an SM-Ethernet module (version 02.00.02). This version is tested only
against a pymodbus simulator (`tests/`), not against a drive.

## Development

### Setup Development Environment

```bash
# Clone the repository
git clone https://github.com/astroufsc/chimera-commandersk.git
cd chimera-commandersk

# Install dependencies
uv sync

# Install pre-commit hooks
uv run pre-commit install --install-hooks
```

### Running Tests

```bash
uv run pytest
```

### Code Quality

This project uses:
- [Ruff](https://docs.astral.sh/ruff/) for linting and formatting
- [pre-commit](https://pre-commit.com/) for automated checks

```bash
# Run linter
uv run ruff check

# Run formatter
uv run ruff format

# Run all pre-commit hooks
uv run pre-commit run --all-files
```

## License

GPL-2.0-or-later

## Contact

For more information, contact us on chimera's discussion list:
https://groups.google.com/forum/#!forum/chimera-discuss

Bug reports and patches are welcome and can be sent over our GitHub page:
https://github.com/astroufsc/chimera-commandersk

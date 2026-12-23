"""List audio devices: python -m ivaren.devices_cli"""
from ivaren.audio.devices import list_devices

if __name__ == "__main__":
    print(list_devices())
    print('\nPut part of a name (e.g. "Realtek") or an index in config.toml [audio].')

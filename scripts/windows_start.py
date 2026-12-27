"""Offline launcher for the bundled read-only Windows probe."""

if __package__:
    from . import check_device
else:
    import check_device


def start():
    return check_device.main(["--wait", "180", "--show-paths"])


if __name__ == "__main__":
    raise SystemExit(start())

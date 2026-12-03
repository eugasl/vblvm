"""VirtualBox Linux Virtual Machine management utility."""

try:
    from importlib.metadata import version

    __version__ = version("vblvm")
except Exception:
    __version__ = "dev"

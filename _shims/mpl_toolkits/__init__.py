"""Namespace shim so Matplotlib extensions resolve from one installation."""

from pkgutil import extend_path

__path__ = extend_path(__path__, __name__)

"""OpenPort — application porting and compatibility platform.

Headless CLI product: no GUI, one command does everything.

    python -m openport build <folder-or-exe>   # port -> full Android project
    python -m openport port   <folder-or-exe>  # direct command, same result
    python -m openport doctor                 # environment self-diagnosis

Generated projects carry a bundled Gradle wrapper plus self-healing
build.sh / build.bat, so users only ever type "build".

Build Once. Play Anywhere.
Created by Saket Gangulakunti.
"""
from __future__ import annotations

__version__ = "2.5.0"
__slogan__ = "Build Once. Play Anywhere."
__author__ = "Saket Gangulakunti"
__app_name__ = "OpenPort"
APP_NAME = "OpenPort"

PLATFORM_ANDROID = "android"
PLATFORM_LINUX = "linux"
PLATFORM_MACOS = "macos"
PLATFORM_WINDOWS_ARM = "winarm"

SUPPORTED_PLATFORMS = [PLATFORM_ANDROID]

__all__ = ["__version__", "__slogan__", "__author__", "APP_NAME",
           "PLATFORM_ANDROID", "PLATFORM_LINUX", "PLATFORM_MACOS",
           "PLATFORM_WINDOWS_ARM", "SUPPORTED_PLATFORMS"]

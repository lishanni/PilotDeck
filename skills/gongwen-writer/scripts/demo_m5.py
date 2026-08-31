#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Backward-compatible wrapper for the gongwen workflow command."""

from __future__ import annotations

import sys

from gongwen import main


if __name__ == "__main__":
    raise SystemExit(main(["run", *sys.argv[1:]]))

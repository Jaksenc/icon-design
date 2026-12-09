#!/usr/bin/env sh
set -eu

python3 -m unittest discover -s tests
python3 -m unittest discover -s evals
python3 -m unittest skills/icon-design/scripts/test_icon_tool.py

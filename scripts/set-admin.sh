#!/bin/bash
set -eu
python3 /opt/travel-gateway/password.py
systemctl restart travel-gateway
echo 'Administrator login ready.'

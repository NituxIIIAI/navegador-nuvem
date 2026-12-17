#!/bin/bash
apt-get update && apt-get install -y python3-pip python3-venv
python3 -m venv /workspace/venv
source /workspace/venv/bin/activate
pip install browser-use langchain-core requests

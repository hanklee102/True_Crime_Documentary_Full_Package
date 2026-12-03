#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.thumbnail_engine import validate_youtube_title


def test_valid_title():
    title = "Forensic Files 2026 💀 9-Year-Old July 4th Mystery — 2 Tiny Seeds 🆘 True Crime Documentary"
    ok, c_len, u_len, msg = validate_youtube_title(title)
    assert ok is True
    assert c_len <= 96
    assert u_len <= 98


def test_full_episode_rejected():
    title = "Forensic Files FULL EPISODE 2026 💀 Cold Case Mystery 🆘 True Crime Documentary"
    ok, _, _, msg = validate_youtube_title(title)
    assert ok is False
    assert "FULL EPISODE" in msg


def test_overflow_title():
    title = "Forensic Files 2026 💀 This is an extraordinarily long title designed specifically to exceed the YouTube Studio character cap and trigger an error 🆘"
    ok, _, u_len, msg = validate_youtube_title(title)
    assert ok is False
    assert u_len > 100


if __name__ == "__main__":
    test_valid_title()
    test_full_episode_rejected()
    test_overflow_title()
    print("All unit tests passed successfully!")

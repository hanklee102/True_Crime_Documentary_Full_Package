#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GPM YouTube Studio Automation - Core Module
"""
from .gpm_client import GPMClient
from .cdp_helper import (
    get_safe_page,
    attach_large_file_via_cdp,
    fill_textbox,
    dismiss_studio_overlays,
    select_dropdown_option,
)
from .channel_manager import (
    switch_to_channel,
    create_brand_channel,
    upload_branding,
)
from .seo_manager import configure_channel_seo
from .thumbnail_engine import (
    validate_youtube_title,
    strip_bottom_right_corner_wm,
    apply_chiaroscuro_lighting,
    render_crimson_hook_banner,
    composite_3badge_thumbnail,
)
from .video_uploader import upload_and_publish_video
from .video_editor import update_video_details

__all__ = [
    "GPMClient",
    "get_safe_page",
    "attach_large_file_via_cdp",
    "fill_textbox",
    "dismiss_studio_overlays",
    "select_dropdown_option",
    "switch_to_channel",
    "create_brand_channel",
    "upload_branding",
    "configure_channel_seo",
    "validate_youtube_title",
    "strip_bottom_right_corner_wm",
    "apply_chiaroscuro_lighting",
    "render_crimson_hook_banner",
    "composite_3badge_thumbnail",
    "upload_and_publish_video",
    "update_video_details",
]
